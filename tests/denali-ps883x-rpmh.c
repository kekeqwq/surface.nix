// SPDX-License-Identifier: GPL-2.0-only
/* One synthetic VRM resource per run. No hardware, firmware or TCS reads. */
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;
struct device { int unused; };
struct list_head { int unused; };
struct clk_parent_data { const char *fw_name, *name; };
struct clk_init_data {
	const void *ops;
	const char *name;
	const struct clk_parent_data *parent_data;
	int num_parents;
};
struct clk_hw { struct clk_init_data *init; };
static int clk_rpmh_ops;
#define BIT(n) (1U << (n))
#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
#define mutex_lock(p) ((void)0)
#define mutex_unlock(p) ((void)0)
#define dev_err(...) ((void)0)
#define WARN(...) (warnings++)
#define pr_debug(...) ((void)0)
#define lockdep_assert_irqs_disabled() ((void)0)
#define spin_trylock(lock) (!busy)
#define spin_unlock(lock) ((void)0)
#define spin_lock_irqsave(lock, f) ((f) = 0)
#define spin_unlock_irqrestore(lock, f) ((void)(f))
#define ERR_PTR(rc) NULL
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-ENOMEM)

#include "types.inc"

struct rpmh_ctrlr { bool dirty; } ctrl;
struct rpmh_request { struct tcs_request msg; };
static struct cache_req cache;
static bool populated, busy, fail_active, fail_flush;
static unsigned int programmed, warnings, invalidations, active_writes, last_active, sends[3];
static u32 address;
#define list_for_each_entry(p, head, member) for (p = populated ? &cache : NULL; p; p = NULL)
#define list_add_tail(node, head) (populated = true)
#define kzalloc_obj(obj, flags) (&cache)
#define get_rpmh_ctrlr(dev) (&ctrl)
#define ctrlr_to_drv(c) (c)
#define rpmh_tx_done(msg) ((void)0)
#define rpmh_rsc_invalidate(d) (invalidations++)
#define rpmh_rsc_write_next_wakeup(d) ((void)0)
#define flush_batch(c) 0

static int rpmh_rsc_send_data(struct rpmh_ctrlr *d, struct tcs_request *msg)
{
	assert(d == &ctrl && msg->state == RPMH_ACTIVE_ONLY_STATE);
	assert(msg->cmds[0].addr == address && msg->num_cmds == 1);
	if (fail_active)
		return -EIO;
	active_writes++;
	last_active = msg->cmds[0].data;
	return 0;
}

static int send_single(struct rpmh_ctrlr *c, enum rpmh_state state, u32 addr, u32 data)
{
	assert(c == &ctrl && address == addr);
	assert(state == (programmed % 2 ? RPMH_WAKE_ONLY_STATE : RPMH_SLEEP_STATE));
	assert(data == programmed % 2); /* Only expected pair: sleep off, wake on. */
	if (fail_flush)
		return -ENOSPC;
	programmed++;
	return 0;
}

/* __rpmh_write() compares its int loop variable with the kernel u32 count. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsign-compare"
#include "cache.inc"
#pragma GCC diagnostic pop

static int request(const struct device *dev, enum rpmh_state s, struct tcs_cmd *cmd,
		   int n, bool wait)
{
	assert(s <= RPMH_ACTIVE_ONLY_STATE && n == 1 && cmd->addr == address && cmd->data <= 1);
	assert(wait == (s == RPMH_ACTIVE_ONLY_STATE && cmd->data));
	sends[s]++;
	struct rpmh_request req = { .msg = { .state = s, .cmds = cmd, .num_cmds = 1 } };
	return __rpmh_write(dev, s, &req);
}
#define rpmh_write(d, s, cmd, n) request(d, s, cmd, n, true)
#define rpmh_write_async(d, s, cmd, n) request(d, s, cmd, n, false)
#include "clock.inc"

static void flush(unsigned int sleep, unsigned int wake, unsigned int count)
{
	assert(populated && cache.addr == address);
	assert(cache.sleep_val == sleep && cache.wake_val == wake);
	unsigned int old = programmed;
	assert(!rpmh_flush(&ctrl));
	assert(!ctrl.dirty && programmed == old + count);
	unsigned int rebuilt = invalidations;
	assert(!rpmh_flush(&ctrl) && invalidations == rebuilt && programmed == old + count);
}

static void check(struct clk_rpmh *c, const char *name, const char *resource, u32 base)
{
	struct clk_rpmh *peer = c->peer;
	assert(peer->peer == c && c->div == 2 && peer->div == 2);
	assert(!strcmp(c->hw.init->name, name));
	assert(!strcmp(c->res_name, resource) && !strcmp(peer->res_name, resource));
	assert(c->res_addr == 4 && peer->res_addr == 4);
	c->res_addr += base;
	peer->res_addr += base;
	address = base + 4;
	populated = false;
	memset(sends, 0, sizeof(sends));
	active_writes = programmed = warnings = invalidations = 0;
	assert(!clk_rpmh_prepare(&c->hw));
	assert(active_writes == 1 && last_active == 1 && ctrl.dirty);
	busy = true;
	assert(rpmh_flush(&ctrl) == -EBUSY && ctrl.dirty && !invalidations);
	busy = false;
	flush(1, 1, 0); /* Enabled with no sleep/wake TCS entry. */
	assert(invalidations == 1);
	assert(!clk_rpmh_prepare(&peer->hw));
	assert(sends[0] == 1 && sends[1] == 1 && sends[2] == 1);
	clk_rpmh_unprepare(&c->hw);
	assert(sends[0] == 2 && sends[1] == 1 && sends[2] == 1);
	fail_flush = true;
	assert(rpmh_flush(&ctrl) == -ENOSPC && ctrl.dirty && !programmed);
	fail_flush = false;
	flush(0, 1, 2); /* AO peer retains the active and wake requests. */
	assert(!clk_rpmh_prepare(&c->hw));
	flush(1, 1, 0);
	clk_rpmh_unprepare(&peer->hw);
	clk_rpmh_unprepare(&c->hw);
	assert(active_writes == 2 && !last_active);
	flush(0, 0, 0); /* Identical absence, opposite cached values. */
	assert(!warnings && !c->last_sent_aggr_state);

	/* A failed async submission can leave the cache and last sent state
	 * inconsistent. Neither a void unprepare nor CCF counts give an ACK. */
	assert(!clk_rpmh_prepare(&c->hw));
	fail_active = true;
	clk_rpmh_unprepare(&c->hw);
	fail_active = false;
	assert(warnings == 1 && c->last_sent_aggr_state == 7 && c->state == 7);
	assert(active_writes == 3 && last_active == 1);
	flush(0, 0, 0);
	assert(!clk_rpmh_prepare(&c->hw) && active_writes == 3);
	assert(!cache.sleep_val && !cache.wake_val);
	clk_rpmh_unprepare(&c->hw);
	assert(active_writes == 4 && !last_active);
	/* Enabling has an error return, but the cache can already say on. */
	fail_active = true;
	assert(clk_rpmh_prepare(&c->hw) == -EIO && warnings == 2);
	assert(!c->state && !c->last_sent_aggr_state && active_writes == 4 && !last_active);
	flush(1, 1, 0);
	fail_active = false;
	assert(!clk_rpmh_prepare(&c->hw) && active_writes == 5 && last_active);
	clk_rpmh_unprepare(&c->hw);
	assert(active_writes == 6 && !last_active);
	flush(0, 0, 0);
	printf("%s: %s + 4, peer OR, flush/reuse, equal pairs omitted, request failures OK\n", name, resource);
}

int main(void)
{
	check(&clk_rpmh_clk3_a2, "clk3", "clka3", 0x45000);
	check(&clk_rpmh_clk4_a2, "clk4", "clka4", 0x45100);
	return 0;
}
