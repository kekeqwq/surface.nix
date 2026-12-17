/* SPDX-License-Identifier: GPL-2.0-only */
/* Extend the worker replay with one synthetic gpio-keys source. RCU, lists,
 * locks and registration are single-threaded boundaries, not a kernel. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#define TEST_LID 1
#define BITS_PER_LONG 64
#define BUS_HOST 0x19
#define BIT_MASK(bit) (1UL << (bit))
typedef uint16_t __u16;
typedef int32_t __s32;
typedef unsigned long kernel_ulong_t;
struct input_handle;
struct input_dev;
struct list_head { struct input_handle *only; };
#include "input-types.h"

struct device_node { const char *path, *compatible; };
struct device { struct device *parent; struct device_node *of_node; bool platform; };
struct input_dev {
	struct device dev;
	struct input_device_id id;
	unsigned long evbit[1], swbit[1], sw[1];
	unsigned long keybit[1], relbit[1], absbit[1], mscbit[1], ledbit[1];
	unsigned long sndbit[1], ffbit[1], propbit[1];
	bool going_away, event_lock, ready, inhibited, grab, poller;
	int users;
	void (*close)(struct input_dev *);
};
enum g6ts_pm_mode { G6TS_PM_OFF, G6TS_PM_SLEEP, G6TS_PM_LEGACY };
static bool oled, x1, fail_register, fail_handle;
static unsigned syncs;
#define dev_is_platform(p) ((p)->platform)
#define of_device_is_compatible(node, compat) (!strcmp((node)->compatible, compat))
#define of_node_full_name(node) ((node)->path)
#define of_machine_is_compatible(s) (!strcmp(s, "microsoft,denali-oled") ? oled : !strcmp(s, "qcom,x1e80100") && x1)
#define READ_ONCE(x) (x)
#define rcu_access_pointer(x) (x)
#define test_bit(n, bits) ((bits)[0] & BIT_MASK(n))
/* Only word zero of each synthetic bitmap can be nonzero. */
#define bitmap_subset(a, b, n) (!((a)[0] & ~(b)[0]))
#define list_empty(h) (!(h)->only)
#define list_for_each_entry_rcu(it, h, node) for ((it) = (h)->only; it; (it) = NULL)
#define guard(kind) mock_guard
#define mock_guard(...) ((void)0)
#define scoped_cond_guard(...) if (true)
#define scoped_guard(...) if (true)
#define synchronize_rcu() (syncs++)
#define input_start_device(dev) (assert(false), -1)
#define input_dev_toggle(dev, on) assert(false)
#define input_dev_poller_stop(p) assert(false)
#define __input_release_device(h) ((void)0)
#define spin_lock_irqsave(lock, flags) do { local_irq_save(flags); spin_lock(lock); } while (0)
#define spin_unlock_irqrestore(lock, flags) do { spin_unlock(lock); local_irq_restore(flags); } while (0)

static int input_register_handler(struct input_handler *handler)
{
	assert(handler->event && !handler->events && !handler->filter && handler->passive_observer);
	return fail_register ? -1 : 0;
}

static int input_register_handle(struct input_handle *handle)
{
	assert(!handle->open && list_empty(&handle->handler->h_list));
	if (fail_handle)
		return -1;
	handle->handler->h_list.only = handle;
	return 0;
}

static void input_unregister_handle(struct input_handle *handle)
{
	assert(handle->handler->h_list.only == handle && !handle->open);
	handle->handler->h_list.only = NULL;
	synchronize_rcu();
}

#include "replay.c"

static struct device_node node = { "/gpio-keys", "gpio-keys" };
static struct device platform = { .of_node = &node, .platform = true };
static struct input_dev keys;

static void reset(struct g6ts *ts)
{
	*ts = (struct g6ts){ .resume_before_heat = true };
	keys = (struct input_dev){
		.dev.parent = &platform, .id.bustype = BUS_HOST, .evbit = { BIT_MASK(EV_SW) },
		.swbit = { BIT_MASK(SW_LID) }, .sw = { BIT_MASK(SW_LID) }, .users = 1, .ready = true,
	};
	oled = x1 = true;
	fail_register = fail_handle = false;
	starts = syncs = 0;
}

static int connect_keys(struct g6ts *ts)
{
	const struct input_device_id *id = input_match_device(&ts->lid, &keys);
	assert(id && ts->lid_registered);
	int ret = ts->lid.connect(&ts->lid, &keys, id);
	assert(keys.users == 1 && list_empty(&ts->lid.h_list) == !!ret);
	return ret;
}

static void check_matching(void)
{
	struct g6ts ts;
	for (unsigned mask = 0; mask < 512; mask++) {
		reset(&ts);
		g6ts_lid_register(&ts, G6TS_PM_OFF);
		if (mask & 1) keys.id.bustype = 0;
		if (mask & 2) keys.evbit[0] = 0;
		if (mask & 4) keys.swbit[0] = 0;
		if (mask & 8) keys.swbit[0] |= BIT_MASK(SW_TABLET_MODE);
		if (mask & 16) keys.dev.parent = NULL;
		platform.platform = !(mask & 32);
		platform.of_node = mask & 64 ? NULL : &node;
		node.path = mask & 128 ? "/other/gpio-keys" : "/gpio-keys";
		node.compatible = mask & 256 ? "other" : "gpio-keys";
		assert(!!input_match_device(&ts.lid, &keys) == !mask);
	}
	node = (struct device_node){ "/gpio-keys", "gpio-keys" };
	platform = (struct device){ .of_node = &node, .platform = true };
	for (unsigned mask = 0; mask < 4; mask++)
		for (int mode = G6TS_PM_OFF; mode <= G6TS_PM_LEGACY; mode++) {
			reset(&ts);
			oled = mask & 1;
			x1 = mask & 2;
			g6ts_lid_register(&ts, mode);
			assert(ts.lid_registered == (mask == 3 && mode == G6TS_PM_OFF));
		}
}

static void deliver(struct g6ts *ts, unsigned type, unsigned code, int value)
{
	struct input_value batch[] = { {type, code, value}, {EV_SYN, SYN_REPORT, 0} };
	struct input_value copy[2];
	unsigned long flags;
	memcpy(copy, batch, sizeof(batch));
	spin_lock_irqsave(&keys.event_lock, flags);
	if (type == EV_SW && code == SW_LID)
		keys.sw[0] = value ? BIT_MASK(SW_LID) : 0;
	if (!keys.grab && !keys.inhibited)
		assert(input_handle_events_default(&ts->lid_handle, batch, 2) == 2);
	assert(irq_disabled && !memcmp(batch, copy, sizeof(batch)));
	spin_unlock_irqrestore(&keys.event_lock, flags);
}

static void two_misses(struct g6ts *ts, enum result first, enum result second)
{
	assert(!g6ts_panel_enabled(&ts->follower));
	assert(schedule_delayed_work(&ts->recovery_work, 0));
	dispatch(ts, NONE, first);
	assert(starts == 1 && queued(ts));
	dispatch(ts, NONE, second);
	assert(starts == 2 && queued(ts));
}

static void fallback(unsigned reason)
{
	struct g6ts ts;
	reset(&ts);
	fail_register = reason == 0;
	fail_handle = reason == 1;
	keys.going_away = reason == 2;
	g6ts_lid_register(&ts, G6TS_PM_OFF);
	if (ts.lid_registered && reason != 3)
		assert(!!connect_keys(&ts) == (fail_handle || keys.going_away));
	if (reason == 4) keys.ready = false;
	if (reason == 5) keys.grab = true;
	if (reason == 6) keys.sw[0] = 0;
	if (reason == 7) ts.resume_before_heat = false;
	two_misses(&ts, reason == 8 ? OTHER : A1, reason == 9 ? OTHER : A1);
	dispatch(&ts, NONE, OK);
	assert(starts == 3 && ts.mode_enabled && !queued(&ts));
}

static void held(unsigned reason)
{
	struct g6ts ts;
	reset(&ts);
	g6ts_lid_register(&ts, G6TS_PM_OFF);
	assert(!connect_keys(&ts));
	assert(ts.lid.connect(&ts.lid, &keys, ts.lid.id_table) == -ENODEV);
	two_misses(&ts, A1, A1);
	dispatch(&ts, BEFORE_BEGIN, OK);
	assert(starts == 2 && ts.panel.pending && !ts.panel.claimed && !queued(&ts));
	deliver(&ts, EV_KEY, KEY_VOLUMEDOWN, 0);
	deliver(&ts, EV_SW, SW_TABLET_MODE, 0);
	deliver(&ts, EV_SW, SW_LID, 1);
	assert(!queued(&ts));
	if (reason == 0) {
		deliver(&ts, EV_SW, SW_LID, 0);
		deliver(&ts, EV_SW, SW_LID, 1);
		dispatch(&ts, NONE, OK); /* closed again before dispatch */
		assert(!queued(&ts) && starts == 2);
		deliver(&ts, EV_SW, SW_LID, 0);
	} else if (reason == 1) {
		assert(!g6ts_panel_disabling(&ts.follower));
		deliver(&ts, EV_SW, SW_LID, 0);
		assert(!queued(&ts));
		assert(!g6ts_panel_enabled(&ts.follower));
	} else if (reason == 2 || reason == 3) {
		/* Suppression after parking: no guaranteed progress until .start. */
		keys.grab = reason == 2;
		keys.inhibited = reason == 3;
		deliver(&ts, EV_SW, SW_LID, 0);
		assert(!queued(&ts));
		keys.grab = keys.inhibited = false;
		ts.lid.start(&ts.lid_handle);
	} else if (reason == 4 || reason == 5) {
		if (reason == 5)
			ts.lid_handle.open = 0; /* input_disconnect_device */
		ts.lid.disconnect(&ts.lid_handle);
		assert(syncs && queued(&ts) && keys.users == 1);
		if (reason == 5) {
			assert(!connect_keys(&ts));
			dispatch(&ts, NONE, OK);
			assert(!queued(&ts) && starts == 2);
			deliver(&ts, EV_SW, SW_LID, 0);
		}
	} else {
		g6ts_panel_pause(&ts, true);
		deliver(&ts, EV_SW, SW_LID, 0);
		ts.lid.disconnect(&ts.lid_handle);
		pulse(&ts);
		assert(!queued(&ts) && !ts.panel.pending && starts == 2);
		return;
	}
	assert(queued(&ts) && ts.recovery_work.delay == 500);
	dequeue(&ts);
	if (!list_empty(&ts.lid.h_list))
		ts.lid.start(&ts.lid_handle); /* cannot claim a dequeued retry */
	edge = NONE;
	result = reason == 1 ? A1 : OK;
	g6ts_recovery_work(&ts.recovery_work.work);
	pulse(&ts);
	assert(starts == 3 && !queued(&ts) && !ts.panel.pending);
	assert(ts.mode_enabled == (result == OK));
}

static void lid_cases(void)
{
	check_matching();
	for (unsigned i = 0; i < 10; i++)
		fallback(i);
	for (unsigned i = 0; i < 7; i++)
		held(i);
	puts("A1 lid: 512 source masks, 12 mode/board gates, 10 fallbacks and 7 held paths");
}
