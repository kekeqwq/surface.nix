/* SPDX-License-Identifier: GPL-2.0-only */
/* Only the order of the two panel callbacks relative to worker dispatch
 * varies. Simulate a timer/pool, never a controller, IRQ or real thread. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include "gate.h"

struct workqueue_struct { int id; };
struct work_struct { unsigned long data; };
struct delayed_work { struct work_struct work; unsigned long delay; };
struct drm_panel_follower { int id; };
struct g6ts {
	struct delayed_work recovery_work;
	struct drm_panel_follower follower;
	struct denali_panel_retry panel;
#ifdef TEST_LID
	struct input_handler lid;
	struct input_handle lid_handle;
	bool lid_registered, lid_recovery;
	struct timer_list lid_timer;
	enum { G6TS_LID_IDLE, G6TS_LID_HELD, G6TS_LID_EXPIRED } lid_wait;
	bool suspended_in_sleep, awaiting_ready_heat;
	unsigned pm_warm_wakes, pm_cold_fallbacks, pm_last_wake_us;
	unsigned pm_sleep_acks, pm_sleep_fallbacks, pm_off_acks;
	unsigned handled_interrupt_edges, interrupt_edges, interrupt_irq;
	unsigned irq_protocol_errors, irq_transport_errors, host_fault_recoveries;
	unsigned reset_notifications, cadence_single_response_irqs;
	int last_class, last_host_fault;
#endif
	bool io_lock, panel_lock, stopping, mode_enabled;
	bool fatal_transport_error, resume_before_heat, a1_no_first_reply;
	unsigned recovery_fail_streak, recovery_failures, recovery_successes;
};

static struct workqueue_struct queue;
static bool irq_disabled;
static unsigned int starts;
#define system_percpu_wq (&queue)
#define WORK_CPU_UNBOUND (-1)
#define WORK_STRUCT_PENDING_BIT 0
#define WORK_OFFQ_POOL_SHIFT 1 /* pool id and flags are zero here */
#define work_data_bits(w) (&(w)->data)
#define clear_pending_if_disabled(work) false
#define smp_wmb() ((void)0)
#define smp_mb() ((void)0)
#define set_work_data(work, value) ((work)->data = (value))
#define local_irq_save(flags) do { (flags) = irq_disabled; irq_disabled = true; } while (0)
#define local_irq_restore(flags) (irq_disabled = (flags))
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define to_delayed_work(p) container_of(p, struct delayed_work, work)
#define msecs_to_jiffies(ms) (ms)
#define spin_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define spin_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#define mutex_lock(p) spin_lock(p)
#define mutex_unlock(p) spin_unlock(p)
#define dev_info(...) ((void)0)
#define dev_warn(...) ((void)parked)
#define g6ts_release_contacts(ts) assert((ts)->io_lock && !(ts)->panel_lock)

static bool test_and_set_bit(unsigned bit, unsigned long *bits)
{
	assert(irq_disabled && bit == 0);
	bool old = *bits & 1;
	*bits |= 1;
	return old;
}

static void __queue_delayed_work(int cpu, struct workqueue_struct *wq,
				 struct delayed_work *work, unsigned long delay)
{
	assert(cpu == WORK_CPU_UNBOUND && wq == &queue && irq_disabled);
	assert(work->work.data == 1);
	work->delay = delay;
}

enum result { OK, FATAL, A1, OTHER };
enum timing { NONE, BEFORE_DEQUEUE, BEFORE_BEGIN, DURING_IO, BLANK_DURING_IO };
static enum result result;
static enum timing edge;
static int g6ts_full_reinitialize_locked(struct g6ts *ts);
#include "under-test.h"

static void pulse(struct g6ts *ts)
{
	assert(!g6ts_panel_disabling(&ts->follower));
	assert(!g6ts_panel_enabled(&ts->follower));
}

static int g6ts_full_reinitialize_locked(struct g6ts *ts)
{
	assert(ts->io_lock && !ts->panel_lock && !ts->mode_enabled);
	starts++;
	if (edge == DURING_IO)
		pulse(ts);
	if (edge == BLANK_DURING_IO)
		assert(!g6ts_panel_disabling(&ts->follower));
	ts->mode_enabled = result == OK;
	ts->a1_no_first_reply = result == A1;
	/* Fatal never authorizes another attempt. */
	if (result == FATAL)
		ts->fatal_transport_error = true;
	return result == OK ? 0 : result == FATAL ? -EIO : -ETIMEDOUT;
}

static bool queued(struct g6ts *ts)
{
	assert(!irq_disabled);
	return ts->recovery_work.work.data & 1;
}

static void dequeue(struct g6ts *ts)
{
	assert(queued(ts));
	set_work_pool_and_clear_pending(&ts->recovery_work.work, 0, 0);
	assert(!queued(ts));
}

static void dispatch(struct g6ts *ts, enum timing when, enum result outcome)
{
	if (when == BEFORE_DEQUEUE)
		pulse(ts);
	dequeue(ts);
	if (when == BEFORE_BEGIN)
		pulse(ts);
	edge = when;
	result = outcome;
	g6ts_recovery_work(&ts->recovery_work.work);
	assert(!ts->panel_lock && !ts->io_lock);
}

/* Use both paths into a queued A1 retry: panel already enabled at failure,
 * or panel disabled then enabled later. No SPI read or reset is simulated. */
static void prime(struct g6ts *ts, unsigned attempt, bool parked)
{
	*ts = (struct g6ts){ .resume_before_heat = true };
	starts = 0;
	assert(!g6ts_panel_enabled(&ts->follower));
	assert(schedule_delayed_work(&ts->recovery_work, 0));
	for (unsigned i = 1; i < attempt; i++) {
		dispatch(ts, parked && i == attempt - 1 ? BLANK_DURING_IO : NONE, A1);
		assert(ts->panel.pending && starts == i);
		if (parked && i == attempt - 1) {
			assert(!queued(ts));
			assert(!g6ts_panel_enabled(&ts->follower));
		}
		assert(queued(ts) && ts->recovery_work.delay == 500);
	}
}

static unsigned terminal(unsigned attempt, bool parked, enum timing when, enum result outcome)
{
	struct g6ts ts;
	prime(&ts, attempt, parked);
	dispatch(&ts, when, outcome);
	assert(starts == attempt && !ts.panel.pending);
	assert(ts.mode_enabled == (outcome == OK));
	assert(ts.fatal_transport_error == (outcome == FATAL));
	assert(ts.recovery_fail_streak == (outcome == OK ? 0 : attempt));
	/* Workqueue PENDING does not cover dequeue -> driver gate. A second
	 * invocation after a terminal result has no retry authorization. */
	bool stale = !CLAIM && when == BEFORE_BEGIN;
	assert(queued(&ts) == stale);
	if (stale) {
		dispatch(&ts, NONE, FATAL);
		assert(starts == attempt + 1 && !queued(&ts));
	}
	return stale;
}

static void reblank_and_pause(void)
{
	struct g6ts ts;
	prime(&ts, 2, false);
	assert(!g6ts_panel_disabling(&ts.follower));
	dispatch(&ts, NONE, OK);
	assert(starts == 1 && ts.panel.pending && !queued(&ts));
	assert(!g6ts_panel_enabled(&ts.follower));
	assert(queued(&ts));
	dequeue(&ts);
	g6ts_panel_pause(&ts, true);
	pulse(&ts);
	g6ts_recovery_work(&ts.recovery_work.work);
	assert(starts == 1 && !queued(&ts) && !ts.panel.pending);
	g6ts_panel_pause(&ts, false);
	ts.recovery_fail_streak = 0;
	pulse(&ts);
	assert(!queued(&ts));
	assert(!g6ts_panel_disabling(&ts.follower));
	assert(schedule_delayed_work(&ts.recovery_work, 0));
	dispatch(&ts, NONE, A1);
	assert(!queued(&ts) && ts.panel.pending);
	assert(!g6ts_panel_enabled(&ts.follower));
	dispatch(&ts, NONE, OK);
	assert(!queued(&ts) && ts.mode_enabled && starts == 3);
}

#ifdef TEST_LID
static void lid_cases(void);
#endif

int main(void)
{
	unsigned stale = 0, total = 0;
	assert(G6TS_RECOVERY_LIMIT == 3);
	for (unsigned attempt = 2; attempt <= 3; attempt++)
		for (unsigned parked = 0; parked <= 1; parked++)
			for (int when = NONE; when <= DURING_IO; when++)
				for (int outcome = OK; outcome <= (attempt == 2 ? FATAL : A1); outcome++) {
					stale += terminal(attempt, parked, when, outcome);
					total++;
				}
	assert(total == 40 && stale == (CLAIM ? 0 : 10));
	reblank_and_pause();
	for (unsigned resumed = 0; resumed <= 1; resumed++) {
		struct g6ts ts = { .resume_before_heat = resumed };
		assert(schedule_delayed_work(&ts.recovery_work, 0));
		dispatch(&ts, NONE, resumed ? OTHER : A1);
		assert(queued(&ts) && !ts.panel.pending);
		dispatch(&ts, NONE, OK);
		assert(!queued(&ts) && ts.mode_enabled);
	}
	printf("A1 claim=%d: %u/%u orders dispatched stale work; simulated, not a frequency\n",
	       CLAIM, stale, total);
#ifdef TEST_LID
	lid_cases();
#endif
	return 0;
}
