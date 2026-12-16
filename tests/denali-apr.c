// SPDX-License-Identifier: GPL-2.0
// Userspace only. The dispatch, probe, wait condition, OOB and close paths
// below come from the same patched sources Kbuild compiles, not a live DSP.
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef NDEBUG
#error assertions required
#endif
#define __packed __attribute__((packed))
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((UINT32_MAX >> (31 - (h))) & (UINT32_MAX << (l)))
#define U64_MAX UINT64_MAX
#define ALIGN(x, a) (((x) + (a) - 1) & ~((size_t)(a) - 1))
#define EPROBE_DEFER 517
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define to_apr_driver(d) container_of(d, struct apr_driver, driver)
#define dev_get_drvdata(dev) ((dev)->driver_data)
#define dev_set_drvdata(dev, value) ((dev)->driver_data = (value))
#define dev_err(dev, ...) do { (void)(dev); if (false) fprintf(stderr, __VA_ARGS__); } while (0)
#define dev_err_ratelimited dev_err
#define dev_warn_ratelimited dev_err
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x) >= (uintptr_t)-4095)
#define PTR_ERR(x) ((intptr_t)(x))
#define kzalloc(n, flags) calloc(1, n)
#define devm_kzalloc_obj(dev, obj) new_client(dev, sizeof(obj))
#define __free(fn) __attribute__((cleanup(free_cmd)))
#define HZ 250
#define wait_event_timeout(q, condition, ticks) wait_result(&(q), (condition), ticks)
#define smp_store_release(p, v) (publications++, __atomic_store_n(p, v, __ATOMIC_RELEASE))
#define smp_load_acquire(p) (acquisitions++, __atomic_load_n(p, __ATOMIC_ACQUIRE))
#define spin_lock_init(l) (*(l) = 1)
#define spin_lock_irqsave(l, f) do { (f) = 1; spin_lock(l); } while (0)
#define spin_unlock_irqrestore(l, f) do { assert((f) == 1); spin_unlock(l); } while (0)
#define mutex_init(l) spin_lock_init(&(l)->state)
#define mutex_lock(l) spin_lock(&(l)->state)
#define mutex_unlock(l) spin_unlock(&(l)->state)
#define init_waitqueue_head(q) ((q)->ready = true)
#define init_completion(c) init_waitqueue_head(c)
#define complete(c) wake_up(c)
#define INIT_LIST_HEAD(h) ((h)->ready = true)
#define idr_init(i) ((i)->ready = true)

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef int spinlock_t;
typedef struct { bool ready; int wakes; } wait_queue_head_t;
struct mutex { int state; };
struct list_head { bool ready; };
struct device_driver { int unused; };
struct device { struct device *parent; struct device_driver *driver; void *driver_data, *of_node; };
#include "apr-api.h"

struct idr { bool ready; void *slots[5]; };
struct packet_router { struct device *dev; spinlock_t svcs_lock; struct idr svcs_idr; void *rxwq, *ch; };
struct apr_rx_buf { void *buf; int len; };
struct audioreach_graph_info { u32 pos_buf_mem_map_handle, mem_map_handle; };
struct audioreach_graph { bool released; };
struct q6apm {
	struct mutex lock, graph_lock;
	struct device *dev;
	gpr_device_t *gdev;
	struct idr graph_idr, graph_info_idr, sub_graphs_idr, containers_idr, modules_idr;
	struct list_head widget_list;
	wait_queue_head_t wait, fullio_oob_done;
	struct gpr_ibasic_rsp_result_t result;
	struct q6apm_fullio_get *fullio_get;
	spinlock_t fullio_oob_lock;
	u32 state, fullio_oob_token, fullio_oob_op, fullio_oob_handle;
	int fullio_oob_status;
};
struct q6apm_graph {
	struct q6apm *apm;
	struct audioreach_graph *ar_graph;
	gpr_port_t *port;
	bool fullio_mute_verified;
	uint64_t fullio_mute_epoch;
};

static struct packet_router router;
static struct q6apm *g_apm, apm;
static struct q6prm prm;
static struct apr_device a, b;
static struct device parent;
static struct q6apm_graph graph;
static int publications, acquisitions, sends, waits, timeouts, drains, freed, legacy_replies;
static int tx_rc, registration_rc, populate_rc, q6apm_audio_component;
static bool drop_reply;

// Run one RX dispatch through lookup, then pause it at the unlocked
// boundary. A simulated workqueue flush lets it finish and joins it. The
// condition variable serializes the two sides; no timing or sleeps needed.
static pthread_t worker;
static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static bool pending, paused, resume_rx;
static _Thread_local bool pause_on_unlock;
static int rx_port;

static void spin_lock(spinlock_t *l)
{
	assert(*l == 1);
	*l = 2;
}

static void spin_unlock(spinlock_t *l)
{
	assert(*l == 2);
	*l = 1;
	if (l != &router.svcs_lock || !pause_on_unlock)
		return;
	pause_on_unlock = false;
	assert(!pthread_mutex_lock(&gate));
	paused = true;
	assert(!pthread_cond_signal(&cv));
	while (!resume_rx)
		assert(!pthread_cond_wait(&cv, &gate));
	assert(!pthread_mutex_unlock(&gate));
}

static void *idr_find(struct idr *id, int key)
{
	assert(id->ready && key >= 0 && key < 5);
	assert(id != &router.svcs_idr || router.svcs_lock == 2);
	return id->slots[key];
}

static void idr_remove(struct idr *id, int key)
{
	assert(idr_find(id, key));
	id->slots[key] = NULL;
}

void flush_workqueue(void *queue)
{
	assert(queue == &router && router.svcs_lock == 1);
	drains++;
	if (!pending)
		return;
	struct pkt_router_svc *svc = router.svcs_idr.slots[rx_port];
	assert(!svc || !svc->callback);
	assert(!pthread_mutex_lock(&gate));
	resume_rx = true;
	assert(!pthread_cond_signal(&cv));
	assert(!pthread_mutex_unlock(&gate));
	assert(!pthread_join(worker, NULL));
	pending = false;
}

static void wake_up(wait_queue_head_t *q)
{
	assert(q->ready && router.svcs_lock == 1);
	q->wakes++;
}

static int wait_result(wait_queue_head_t *q, bool matched, int ticks)
{
	assert(q->ready && ticks == 5 * HZ);
	waits++;
	timeouts += !matched;
	return matched;
}

static u32 get_unaligned_le32(const u8 *p)
{
	u32 value;
	memcpy(&value, p, sizeof(value));
	return value;
}

static void free_cmd(struct gpr_pkt **pkt) { if (!IS_ERR(*pkt)) free(*pkt); }
static void kfree(void *p)
{
	assert(!pending && !router.svcs_idr.slots[4]);
	if (p == graph.port)
		assert(!freed && graph.ar_graph && !graph.fullio_mute_verified);
	else
		assert(p == &graph && freed == 1 && !graph.ar_graph);
	freed++;
}

static int q6apm_release_audioreach_graph(struct audioreach_graph *ar)
{
	assert(!pending && freed == 1 && !ar->released);
	ar->released = true;
	return -EIO; // close errors must propagate
}

static int rpmsg_trysend(void *ch, const struct gpr_pkt *pkt, int size);
static void *new_client(struct device *dev, size_t size);
static int devm_of_platform_populate(struct device *dev);
#define snd_soc_register_component(dev, c, d, n) ((void)(c), registration_rc)
#define snd_soc_unregister_component(dev) ((void)(dev))
#define of_platform_populate(node, m, p, dev) (populate_rc)
#include "apr-code.h"

static int reply(int port, u32 opcode, u32 token, u32 word, u32 status)
{
	struct { struct gpr_hdr hdr; struct gpr_ibasic_rsp_result_t payload; } packet = {
		.hdr = { .hdr_size = GPR_PKT_HEADER_WORD_SIZE, .pkt_size = sizeof(packet),
			 .dest_port = port, .opcode = opcode, .token = token },
		.payload = { word, status },
	};
	struct apr_rx_buf buf = { &packet, sizeof(packet) };
	return gpr_do_rx_callback(&router, &buf);
}

static int rpmsg_trysend(void *ch, const struct gpr_pkt *pkt, int size)
{
	assert(ch == &parent && size == sizeof(pkt->hdr) + sizeof(struct apm_cmd_header));
	assert(pkt->hdr.src_port == 1 && pkt->hdr.dest_port == 1 && !pkt->hdr.token);
	assert(pkt->hdr.opcode == 0x01001021 && pkt->hdr.dest_domain == GPR_DOMAIN_ID_ADSP);
	assert(g_apm == &apm && apm.lock.state == 2 && apm.graph_lock.state == 1);
	assert(apm.fullio_oob_lock == 1 && apm.fullio_oob_done.ready && apm.wait.ready);
	assert(apm.widget_list.ready && apm.graph_idr.ready && apm.graph_info_idr.ready);
	assert(apm.sub_graphs_idr.ready && apm.containers_idr.ready && apm.modules_idr.ready);
	sends++;
	if (!tx_rc && !drop_reply)
		assert(!reply(1, 0x02001007, 0, 1, 0)); // before probe and before wait
	return tx_rc;
}

static void *new_client(struct device *dev, size_t size)
{
	bool is_apm = dev == &a.dev;
	assert(is_apm || dev == &b.dev);
	assert(!dev->driver_data && router.svcs_lock == 1);
	assert(size == (is_apm ? sizeof(apm) : sizeof(prm)));
	int n = acquisitions;
	assert(!reply(is_apm ? 1 : 2, is_apm ? APM_CMD_RSP_GET_SPF_STATE : PRM_CMD_RSP_REQUEST_HW_RSC, 0, 1, 0));
	assert(acquisitions == n + CANDIDATE); // early NULL drvdata guard
	return memset(is_apm ? (void *)&apm : (void *)&prm, 0, size);
}

static void *rx(void *arg)
{
	pause_on_unlock = true;
	assert(!reply(rx_port, rx_port == 2 ? PRM_CMD_RSP_RELEASE_HW_RSC : APM_CMD_RSP_GET_SPF_STATE, 0, 1, 0));
	assert(!pause_on_unlock);
	return NULL;
}

static void pause_rx(int port)
{
	assert(CANDIDATE && !pending);
	rx_port = port;
	pending = true;
	paused = resume_rx = false;
	assert(!pthread_mutex_lock(&gate));
	assert(!pthread_create(&worker, NULL, rx, NULL));
	while (!paused)
		assert(!pthread_cond_wait(&cv, &gate));
	assert(!pthread_mutex_unlock(&gate));
}

static int devm_of_platform_populate(struct device *dev)
{
	assert(dev == &b.dev);
	if (populate_rc && CANDIDATE)
		pause_rx(2);
	return populate_rc;
}

static void setup(struct apr_device *dev, int port, struct apr_driver *driver)
{
	*dev = (struct apr_device){ .dev = { .parent = &parent, .driver = &driver->driver },
		.svc = { .dev = &parent, .id = port, .pr = &router, .priv = dev, .lock = 1 }, .domain_id = 2 };
	router.svcs_idr.slots[port] = &dev->svc;
}

static int pcm_reply(const struct gpr_resp_pkt *pkt, void *priv, int op)
{
	assert(priv == &graph && graph.ar_graph && !graph.ar_graph->released && !freed);
	assert(!graph.fullio_mute_verified && graph.fullio_mute_epoch == 1);
	assert(!router.svcs_idr.slots[4] && router.svcs_lock == 1);
	graph.fullio_mute_epoch++;
	return 0;
}

static void test_graph_close(void)
{
	struct audioreach_graph ar = { 0 };
	gpr_port_t port = { .pr = &router, .id = 4, .priv = &graph, .callback = pcm_reply };
	router.svcs_idr.slots[4] = &port;
	graph = (struct q6apm_graph){ .apm = &apm, .ar_graph = &ar, .port = &port, .fullio_mute_verified = true };
	int n = drains;
	freed = 0;
	if (CANDIDATE)
		pause_rx(4);
	assert(q6apm_graph_close(&graph) == -EIO);
	assert(ar.released && freed == 2 && drains == n + CANDIDATE);
	assert(graph.fullio_mute_epoch == 1 + CANDIDATE);
	assert(reply(4, 0, 0, 0, 0) == -EINVAL);
}

static int legacy_probe(struct apr_device *dev) { assert(!dev->svc.callback); return 0; }
static int legacy_cb(struct apr_device *dev, const struct apr_resp_pkt *pkt)
{
	assert(dev == &a && router.svcs_lock == 1 && pkt->payload_size == 4);
	legacy_replies++;
	return 0;
}

static void test_legacy(void)
{
	struct apr_driver legacy = { .probe = legacy_probe, .callback = legacy_cb };
	struct { struct apr_hdr hdr; u32 value; } pkt = {
		.hdr = { .hdr_field = APR_SEQ_CMD_HDR_FIELD, .pkt_size = sizeof(pkt), .dest_svc = 1 },
	};
	struct apr_rx_buf buf = { &pkt, sizeof(pkt) };
	setup(&a, 1, &legacy);
	assert(!apr_device_probe(&a.dev));
	assert(!apr_do_rx_callback(&router, &buf) && legacy_replies == 1);
	apr_device_remove(&a.dev);
	assert(apr_do_rx_callback(&router, &buf) == -EINVAL && legacy_replies == 1);
}

int main(void)
{
	struct apr_driver apm_drv = { .probe = apm_probe, .gpr_callback = apm_callback };
	struct apr_driver prm_drv = { .probe = prm_probe, .gpr_callback = prm_callback };
	parent = (struct device){ .driver = &apm_drv.driver, .driver_data = &router };
	router = (struct packet_router){ .rxwq = &router, .svcs_lock = 1, .ch = &parent, .dev = &parent };
	idr_init(&router.svcs_idr);
	setup(&b, 2, &prm_drv);
	assert(apr_device_probe(&b.dev) == -EPROBE_DEFER);
	assert(!b.svc.callback && !sends && drains == CANDIDATE);
	b.dev.driver_data = NULL; // driver core cleanup after failed probe
	setup(&a, 1, &apm_drv);
	assert(!apr_device_probe(&a.dev));
	assert(sends == 1 && waits == 1 && timeouts == !CANDIDATE);
	assert(apm.wait.wakes == CANDIDATE && apm.state == CANDIDATE);
	assert(publications == 2 * CANDIDATE);
	printf("%s: one synchronous SPF reply during probe: matched=%d timeout=%d\n",
	       CANDIDATE ? "candidate" : "daily", apm.wait.wakes, timeouts);

	// Failure after publication: already-dispatched RX must finish before
	// devres cleanup, while subsequent packets must not reach the client.
	populate_rc = -EPROBE_DEFER;
	assert(apr_device_probe(&b.dev) == -EPROBE_DEFER);
	assert(!pending && !b.svc.callback && prm.wait.wakes == CANDIDATE);
	assert(!reply(2, PRM_CMD_RSP_REQUEST_HW_RSC, 0, 0, 0) && prm.wait.wakes == CANDIDATE);
	b.dev.driver_data = NULL;
	populate_rc = 0;
	assert(!apr_device_probe(&b.dev) && apm.state == 1);
	assert(!reply(2, PRM_CMD_RSP_REQUEST_HW_RSC, 0, 0, 7) && prm.result.status == 7 && prm.wait.wakes == 1);

	// No reply and transport failure remain distinct, with no automatic retry.
	int n = timeouts, w = waits, s = sends;
	drop_reply = true;
	q6apm_get_apm_state(&apm);
	drop_reply = false;
	tx_rc = -EAGAIN;
	q6apm_get_apm_state(&apm);
	tx_rc = 0;
	assert(timeouts == n + 1 && waits == w + 1 && sends == s + 2);

	// A stale FullIO token cannot satisfy the SPF wait or a new OOB request.
	u32 token = Q6APM_FULLIO_OOB_TOKEN | 7;
	apm.fullio_oob_token = token;
	apm.fullio_oob_op = APM_CMD_SET_CFG;
	assert(!reply(1, APM_CMD_RSP_GET_SPF_STATE, token - 1, 0, 0));
	assert(!apm.result.opcode && apm.state == 1 && !apm.fullio_oob_done.wakes);
	assert(!reply(1, GPR_BASIC_RSP_RESULT, token, APM_CMD_SET_CFG, 7));
	assert(apm.fullio_oob_done.wakes == 1 && apm.fullio_oob_status == -EIO && !apm.fullio_oob_token);
	for (int i = 0; i < 100; i++)
		test_graph_close();
	n = apm.wait.wakes;
	if (CANDIDATE)
		pause_rx(1);
	apr_device_remove(&a.dev);
	assert(!pending && apm.wait.wakes == n + CANDIDATE);
	assert(reply(1, APM_CMD_RSP_GET_SPF_STATE, 0, 1, 0) == -EINVAL);
	apr_device_remove(&b.dev);
	g_apm = NULL;
	setup(&a, 1, &apm_drv);
	registration_rc = -EIO;
	assert(apr_device_probe(&a.dev) == -EIO && !a.svc.callback);
	// Upstream's global handle is separate from the bus callback lifetime.
	assert(g_apm == &apm);
	g_apm = NULL;
	test_legacy();
	puts("probe/defer, RX lifetime, 100 graph closes, FullIO token and legacy APR checks passed");
	return 0;
}
