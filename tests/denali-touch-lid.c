/* SPDX-License-Identifier: GPL-2.0-only */
/* Clock, timer delivery, RCU, hardware and PM ordering are synthetic. Run
 * the extracted input-core functions and finger driver, never a device. */
#define TEST_LID 1
#include "input-shim.h"

enum g6ts_pm_mode { G6TS_PM_OFF, G6TS_PM_SLEEP, G6TS_PM_LEGACY };
struct timer_list {
	void (*run)(struct timer_list *);
	bool pending;
	unsigned long expires;
	unsigned arms, drains;
};
static unsigned long jiffies;
#define timer_container_of(var, timer, field) container_of(timer, typeof(*var), field)
#define timer_setup(timer, fn, flags) ((timer)->run = (fn))

static void mod_timer(struct timer_list *t, unsigned long expires)
{
	assert(t->run && !t->pending && irq_disabled && expires == jiffies + 60000);
	t->arms++;
	t->pending = true;
	t->expires = expires;
}

static void timer_delete(struct timer_list *t)
{
	assert(t->run && irq_disabled);
	t->pending = false;
}

static void timer_delete_sync(struct timer_list *t)
{
	assert(t->run && !irq_disabled);
	t->drains++;
	t->pending = false;
}

static void timer_shutdown_sync(struct timer_list *t)
{
	timer_delete_sync(t);
	t->run = NULL;
}

#include "replay.c"

/* PM, teardown and pre-HEAT IRQ paths use the same worker. */
#undef dev_warn
#define dev_warn(...) ((void)0)
typedef uint64_t u64;
typedef int irqreturn_t;
struct spi_device { struct g6ts *ts; };
static struct device controller;
static bool masked;
static int power_error, read_error;
#define g6ts_pm_sleep_mode "off"
#define spi_get_drvdata(spi) ((spi)->ts)
#define dev_get_drvdata(dev) ((dev)->ts)
#define ktime_get_ns() 0ULL
#define div_u64(n, d) ((n) / (d))
#define atomic64_read(p) (*(p))
#define WRITE_ONCE(x, v) ((x) = (v))
#define disable_irq(n) do { assert(!masked); masked = true; } while (0)
#define enable_irq(n) do { assert(masked); masked = false; } while (0)
#define g6ts_hidspi_set_power_locked(ts, mode) (assert((ts)->io_lock), 0)
#define g6ts_power_on(ts) (assert(false), -1)
#define g6ts_power_off(ts) power_error
#define g6ts_has_unread_response(ts) true
#define g6ts_dma_read_response(ts) (assert((ts)->io_lock), read_error)
#define RESET_RESPONSE 1
#define IRQ_HANDLED 1

static void cancel_delayed_work_sync(struct delayed_work *work)
{
	struct g6ts *ts = container_of(work, struct g6ts, recovery_work);
	assert(masked && !ts->io_lock && !ts->panel_lock && ts->panel.paused);
	assert(!ts->lid_timer.pending && (!ts->lid_registered || ts->lid_timer.drains));
	if (queued(ts))
		dequeue(ts);
}

static void input_unregister_handler(struct input_handler *h)
{
	struct g6ts *ts = h->private;
	assert(!ts->lid_timer.run && ts->stopping && masked && !ts->io_lock && !queued(ts));
	if (!list_empty(&h->h_list))
		h->disconnect(h->h_list.first);
	assert(list_empty(&h->h_list) && !queued(ts));
}
#include "lifecycle.h"

static struct device_node node = { .full_name = "gpio-keys", .compatible = "gpio-keys" };
static struct device_node nested = { .full_name = "gpio-keys", .compatible = "gpio-keys" };
static struct device platform = { .of_node = &node, .platform = true };
static struct input_dev keys;
static struct input_handle consumer;
static bool closed;
static unsigned opens, reports;

static void report(bool down)
{
	closed = down;
	input_event(&keys, EV_SW, SW_LID, down);
	input_event(&keys, EV_SYN, SYN_REPORT, 0);
	assert(!irq_disabled && !keys.event_lock);
}

/* Model gpio_keys_open() reporting the switch on a real user's open. */
static int hardware_open(struct input_dev *dev)
{
	opens++;
	report(closed);
	return 0;
}

static void ordinary_event(struct input_handle *h, unsigned type, unsigned code, int value)
{
	lockdep_assert_held(&keys.event_lock);
	if (type == EV_SW && code == SW_LID) {
		assert(value == closed);
		reports++;
	}
}

static void reset(struct g6ts *ts)
{
	static struct input_handler ordinary = { .event = ordinary_event };
	*ts = (struct g6ts){ 0 };
	controller.ts = ts;
	root.child = &node;
	oled = x1 = closed = true;
	masked = fail_register = fail_handle = false;
	power_error = read_error = 0;
	starts = syncs = opens = reports = jiffies = 0;
	consumer = (struct input_handle){ .dev = &keys, .handler = &ordinary };
	input_handle_setup_event_handler(&consumer);
	keys = (struct input_dev){
		.dev.parent = &platform, .id.bustype = BUS_HOST, .h_list.first = &consumer,
		.evbit = { BIT_MASK(EV_SW) | BIT_MASK(EV_KEY) }, .swbit = { BIT_MASK(SW_LID) },
		.keybit = { [WORD(KEY_VOLUMEDOWN)] = BIT_MASK(KEY_VOLUMEDOWN) },
		.max_vals = 8, .open = hardware_open,
	};
	assert(!input_open_device(&consumer));
	assert(opens == 1 && reports == 1 && keys.users == 1 && keys.ready);
}

static int connect_keys(struct g6ts *ts)
{
	const struct input_device_id *id = input_match_device(&ts->lid, &keys);
	assert(id && ts->lid_registered);
	int ret = ts->lid.connect(&ts->lid, &keys, id);
	assert(keys.users == 1 && opens == 1 && list_empty(&ts->lid.h_list) == !!ret);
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
		platform.of_node = mask & 64 ? NULL : (mask & 128 ? &nested : &node);
		node.compatible = mask & 256 ? "other" : "gpio-keys";
		assert(!!input_match_device(&ts.lid, &keys) == !mask);
		assert(!root.refs && !node.refs && !nested.refs);
	}
	node.compatible = "gpio-keys";
	platform = (struct device){ .of_node = &node, .platform = true };
	reset(&ts);
	g6ts_lid_register(&ts, G6TS_PM_OFF);
	root.child = NULL;
	assert(!input_match_device(&ts.lid, &keys) && !root.refs);
	for (unsigned mask = 0; mask < 4; mask++)
		for (int mode = G6TS_PM_OFF; mode <= G6TS_PM_LEGACY; mode++) {
			reset(&ts);
			oled = mask & 1;
			x1 = mask & 2;
			g6ts_lid_register(&ts, mode);
			assert(ts.lid_registered == (mask == 3 && mode == G6TS_PM_OFF));
		}
}

static void resume(struct g6ts *ts)
{
	assert(!g6ts_panel_enabled(&ts->follower));
	assert(!g6ts_suspend(&controller) && !queued(ts) && masked);
	assert(!g6ts_resume(&controller) && queued(ts) && !masked);
	assert(ts->resume_before_heat && ts->lid_recovery == ts->lid_registered);
	assert(ts->recovery_work.delay == 0 && !ts->recovery_fail_streak);
}

static void two_misses(struct g6ts *ts, enum result first, enum result second)
{
	unsigned prior = starts;
	dispatch(ts, NONE, first);
	assert(starts == prior + 1 && queued(ts));
	dispatch(ts, NONE, second);
	assert(starts == prior + 2 && queued(ts));
	assert(ts->recovery_work.delay == 500 && !ts->lid_timer.pending);
}

enum bypass { NO_HANDLER, NO_HANDLE, GOING_AWAY, NO_SOURCE, NO_USERS, GRABBED, OPEN,
	      COLD_BOOT, OTHER_FIRST, OTHER_SECOND, INHIBITED, RESET, HOST_FAULT, ABORT, BYPASSES };

static void fallback(enum bypass why)
{
	struct g6ts ts;
	reset(&ts);
	fail_register = why == NO_HANDLER;
	fail_handle = why == NO_HANDLE;
	keys.going_away = why == GOING_AWAY;
	g6ts_lid_register(&ts, G6TS_PM_OFF);
	if (ts.lid_registered && why != NO_SOURCE)
		assert(!!connect_keys(&ts) == (fail_handle || keys.going_away));
	if (why == NO_USERS) {
		input_close_device(&consumer);
		assert(!keys.users && !keys.ready);
	}
	if (why == GRABBED) assert(!input_grab_device(&consumer));
	if (why == INHIBITED) assert(!input_inhibit_device(&keys) && !keys.ready);
	if (why == OPEN) report(false);
	if (why == COLD_BOOT) {
		assert(!g6ts_panel_enabled(&ts.follower));
		assert(schedule_delayed_work(&ts.recovery_work, G6TS_RECOVERY_DELAY_MS));
	} else {
		resume(&ts);
	}
	if (why == RESET || why == HOST_FAULT) {
		dispatch(&ts, NONE, OK);
		assert(ts.resume_before_heat && !ts.lid_recovery && !queued(&ts));
		ts.last_class = RESET_RESPONSE;
		read_error = why == RESET ? 0 : -EPROTO;
		assert(g6ts_interrupt_thread(0, &ts) == IRQ_HANDLED);
		assert(ts.reset_notifications == (why == RESET));
		assert(ts.host_fault_recoveries == (why == HOST_FAULT));
		assert(queued(&ts) && ts.recovery_work.delay == 100);
	}
	if (why == ABORT) {
		power_error = -EIO;
		assert(g6ts_suspend(&controller) == -EIO && !masked && !ts.lid_recovery);
		assert(queued(&ts) && ts.recovery_work.delay == 100);
	}
	two_misses(&ts, why == OTHER_FIRST ? OTHER : A1, why == OTHER_SECOND ? OTHER : A1);
	dispatch(&ts, NONE, OK);
	assert(ts.mode_enabled && !ts.lid_timer.arms && !queued(&ts));
}

static void park(struct g6ts *ts)
{
	reset(ts);
	g6ts_lid_register(ts, G6TS_PM_OFF);
	assert(!connect_keys(ts));
	assert(ts->lid.connect(&ts->lid, &keys, ts->lid.id_table) == -ENODEV);
	resume(ts);
	two_misses(ts, A1, A1);
	dispatch(ts, BEFORE_BEGIN, OK);
	assert(starts == 2 && ts->panel.pending && !ts->panel.claimed && !queued(ts));
	assert(ts->lid_timer.pending && ts->lid_timer.arms == 1);
	input_event(&keys, EV_KEY, KEY_VOLUMEDOWN, 1);
	input_event(&keys, EV_KEY, KEY_VOLUMEDOWN, 0);
	input_event(&keys, EV_SYN, SYN_REPORT, 0);
	/* Inject a foreign switch code directly into the handler as well. */
	ts->lid.event(&ts->lid_handle, EV_SW, SW_TABLET_MODE, 0);
	report(true); /* duplicate state: no EV_SW batch */
	assert(!queued(ts) && reports == 1);
}

static void expire(struct g6ts *ts)
{
	assert(ts->lid_timer.pending && !irq_disabled);
	ts->lid_timer.pending = false;
	jiffies = ts->lid_timer.expires;
	ts->lid_timer.run(&ts->lid_timer);
	assert(ts->lid_wait == G6TS_LID_EXPIRED && !irq_disabled);
}

static bool filter_switch(struct input_handle *h, unsigned type, unsigned code, int value)
{
	return type == EV_SW;
}

enum wake { RECLOSE, BLANK, GRAB, INHIBIT, LOST, RECONNECT, TIMEOUT, BLANK_TIMEOUT,
	    FILTER, LONG_GRAB, LONG_INHIBIT, LAST_CLOSE, DURING_DISPATCH, WAKES };

static void held(enum wake why)
{
	struct g6ts ts;
	park(&ts);
	switch (why) {
	case RECLOSE:
		report(false);
		report(true);
		jiffies++;
		dispatch(&ts, NONE, OK);
		assert(!queued(&ts) && starts == 2 && ts.lid_timer.expires == 60000);
		report(false);
		assert(reports == 4);
		break;
	case BLANK:
	case BLANK_TIMEOUT:
		assert(!g6ts_panel_disabling(&ts.follower));
		if (why == BLANK) report(false); else expire(&ts);
		assert(!queued(&ts));
		assert(!g6ts_panel_enabled(&ts.follower));
		break;
	case GRAB:
	case LONG_GRAB:
		assert(!input_grab_device(&consumer));
		report(false);
		assert(!queued(&ts) && !test_bit(SW_LID, keys.sw) && reports == 2);
		if (why == GRAB) input_release_device(&consumer); else expire(&ts);
		break;
	case INHIBIT:
	case LONG_INHIBIT:
		assert(!input_inhibit_device(&keys));
		report(false);
		assert(!queued(&ts) && test_bit(SW_LID, keys.sw) && reports == 1);
		if (why == INHIBIT) {
			assert(!input_uninhibit_device(&keys));
			assert(opens == 2 && reports == 2 && !test_bit(SW_LID, keys.sw));
		} else {
			expire(&ts);
		}
		break;
	case LOST:
	case RECONNECT:
		if (why == RECONNECT) input_disconnect_device(&keys);
		ts.lid.disconnect(&ts.lid_handle);
		assert(syncs && queued(&ts) && keys.users == 1);
		if (why == RECONNECT) {
			/* Replace the synthetic source at the same address after RCU drain. */
			keys.going_away = false;
			consumer.open = 1;
			assert(!connect_keys(&ts));
			dispatch(&ts, NONE, OK);
			assert(!queued(&ts) && starts == 2);
			report(false);
		}
		break;
	case FILTER: {
		struct input_handler h = { .filter = filter_switch };
		struct input_handle f = { .handler = &h, .open = 1, .d_node = keys.h_list };
		input_handle_setup_event_handler(&f);
		keys.h_list.first = &f;
		report(false);
		keys.h_list = f.d_node;
		report(false); /* bitmap already changed; no second notification */
		assert(!queued(&ts) && !test_bit(SW_LID, keys.sw) && reports == 1);
		expire(&ts);
		break;
	}
	case LAST_CLOSE:
		input_close_device(&consumer);
		assert(!keys.ready && !keys.users && !queued(&ts));
		expire(&ts);
		break;
	case TIMEOUT:
		expire(&ts); /* source still says closed */
		break;
	case DURING_DISPATCH:
		report(false);
		report(true);
		break;
	default:
		assert(false);
	}
	assert(queued(&ts) && ts.recovery_work.delay == 500);
	dequeue(&ts);
	if (why == DURING_DISPATCH) expire(&ts);
	if (!list_empty(&ts.lid.h_list)) ts.lid.start(&ts.lid_handle);
	edge = NONE;
	result = why == BLANK || why == TIMEOUT ? A1 : OK;
	g6ts_recovery_work(&ts.recovery_work.work);
	pulse(&ts);
	assert(starts == 3 && !queued(&ts) && !ts.panel.pending);
	assert(ts.mode_enabled == (result == OK));
	assert(ts.lid_timer.arms == 1 && !ts.lid_timer.pending && ts.lid_wait == G6TS_LID_IDLE);
}

static void teardown(bool remove, bool open)
{
	struct g6ts ts;
	struct spi_device spi = { .ts = &ts };
	park(&ts);
	if (open) report(false);
	assert(queued(&ts) == open && ts.lid_timer.pending);
	if (remove) {
		g6ts_remove(&spi);
		assert(!ts.lid_timer.run && list_empty(&ts.lid.h_list) && keys.users == 1);
	} else {
		assert(!g6ts_suspend(&controller));
		report(false);
		assert(ts.lid_timer.run && !ts.lid_recovery);
	}
	pulse(&ts);
	assert(masked && ts.lid_timer.drains == 2 && !ts.lid_timer.pending);
	assert(!queued(&ts) && !ts.panel.pending && starts == 2);
	if (!remove) {
		assert(!g6ts_resume(&controller));
		dispatch(&ts, NONE, OK);
		assert(starts == 3 && ts.mode_enabled && !queued(&ts));
	}
}

static void lid_cases(void)
{
	check_matching();
	for (int i = 0; i < BYPASSES; i++) fallback(i);
	for (int i = 0; i < WAKES; i++) held(i);
	for (int i = 0; i < 4; i++) teardown(i & 1, i & 2);
	printf("A1 lid: 512 source masks, 12 board/mode gates, %d bypasses, %d held paths, 4 drains\n",
	       BYPASSES, WAKES);
}
