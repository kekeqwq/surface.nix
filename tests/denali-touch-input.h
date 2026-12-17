/* SPDX-License-Identifier: GPL-2.0-only */
/* Single-thread input-core boundary for the offline G6 replay. No evdev. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#define BITS_PER_LONG 64
#define BUS_HOST 0x19
#define BIT_MASK(bit) (1UL << ((bit) % BITS_PER_LONG))
#define WORD(bit) ((bit) / BITS_PER_LONG)
typedef uint16_t __u16;
typedef int32_t __s32;
typedef unsigned long kernel_ulong_t;
struct input_handle;
struct input_dev;
struct list_head { struct input_handle *first; };
#include "input-types.h"

struct g6ts;
struct device_node {
	const char *full_name, *compatible;
	struct device_node *child, *sibling;
	unsigned refs;
};
static struct device_node root;

static struct device_node *of_node_get(struct device_node *n)
{
	if (n) n->refs++;
	return n;
}

static void of_node_put(struct device_node *n)
{
	if (n) {
		assert(n->refs);
		n->refs--;
	}
}

static struct device_node *__of_find_node_by_full_path(struct device_node *, const char *);

/* Exercise only the absolute, option-free path, no aliases or OF locking. */
static struct device_node *of_find_node_opts_by_path(const char *path, const char **opts)
{
	assert(!opts && path[0] == '/' && !strchr(path, ':'));
	return __of_find_node_by_full_path(of_node_get(&root), path);
}
#define kbasename(s) (strrchr(s, '/') ? strrchr(s, '/') + 1 : (s))
#define strchrnul(s, c) (strchr(s, c) ? strchr(s, c) : (s) + strlen(s))
struct device {
	struct device *parent;
	struct device_node *of_node;
	bool platform;
	struct g6ts *ts;
};
struct input_dev {
	struct device dev;
	struct input_device_id id;
	struct list_head h_list;
	struct input_handle *grab;
	unsigned long evbit[1], swbit[1], sw[1], keybit[WORD(KEY_MAX) + 1], key[WORD(KEY_MAX) + 1];
	unsigned long relbit[1], absbit[1], mscbit[1], ledbit[1], led[1], sndbit[1], snd[1];
	unsigned long ffbit[WORD(INPUT_DEVICE_ID_FF_MAX) + 1], propbit[1];
	bool going_away, event_lock, ready, inhibited, poller, mutex;
	int users, rep[REP_CNT], timestamp[1];
	int (*open)(struct input_dev *);
	void (*close)(struct input_dev *);
	int (*event)(struct input_dev *, unsigned, unsigned, int);
	struct { int value; } *absinfo;
	struct { int slot; } *mt;
	struct input_value vals[8];
	unsigned num_vals, max_vals;
};
static bool oled, x1, fail_register, fail_handle, irq_disabled;
static unsigned syncs;
#define dev_is_platform(p) ((p)->platform)
#define of_device_is_compatible(node, compat) (!strcmp((node)->compatible, compat))
#define of_node_full_name(node) ((node)->full_name)
#define of_machine_is_compatible(s) (!strcmp(s, "microsoft,denali-oled") ? oled : !strcmp(s, "qcom,x1e80100") && x1)
#define READ_ONCE(x) (x)
#define rcu_access_pointer(x) (x)
#define rcu_dereference(x) (x)
#define rcu_dereference_protected(x, cond) (x)
#define rcu_assign_pointer(x, val) ((x) = (val))
#define test_bit(n, bits) ((bits)[WORD(n)] & BIT_MASK(n))
#define __change_bit(n, bits) ((bits)[WORD(n)] ^= BIT_MASK(n))
/* Only word zero of each synthetic ID mask can be nonzero. */
#define bitmap_subset(a, b, n) (!((a)[0] & ~(b)[0]))
#define list_empty(h) (!(h)->first)
#define list_for_each_entry_rcu(it, h, node) for ((it) = (h)->first; it; (it) = (it)->node.first)
#define list_for_each_entry list_for_each_entry_rcu
#define synchronize_rcu() (syncs++)
#define spin_lock_irqsave(lock, flags) do { local_irq_save(flags); spin_lock(lock); } while (0)
#define spin_unlock_irqrestore(lock, flags) do { spin_unlock(lock); local_irq_restore(flags); } while (0)
#define lockdep_assert_held(lock) assert(*(lock))

static bool *enter_mutex(bool *lock)
{
	assert(!*lock && !irq_disabled);
	*lock = true;
	return lock;
}

static void leave_mutex(bool **lock)
{
	lockdep_assert_held(*lock);
	assert(!irq_disabled);
	**lock = false;
}

static bool *enter_event(bool *lock)
{
	assert(!*lock && !irq_disabled);
	*lock = irq_disabled = true;
	return lock;
}

static void leave_event(bool **lock)
{
	lockdep_assert_held(*lock);
	assert(irq_disabled);
	**lock = irq_disabled = false;
}
#define guard(kind) guard_##kind
#define guard_mutex(lock) bool *guarded __attribute__((cleanup(leave_mutex))) = enter_mutex(lock)
#define guard_rcu(...) ((void)0)
#define guard_spinlock_irq(lock) bool *held __attribute__((cleanup(leave_event))) = enter_event(lock)
#define guard_spinlock_irqsave guard_spinlock_irq
#define scoped_cond_guard(kind, on_fail, lock) scope_mutex(lock)
#define scoped_guard(kind, ...) scope_##kind(__VA_ARGS__)
#define scope_rcu() for (bool once = true; once; once = false)
#define scope_mutex(lock) for (bool *l __attribute__((cleanup(leave_mutex))) = enter_mutex(lock), \
			       once = true; once; once = false)
#define scope_spinlock_irq(lock) for (bool *l = enter_event(lock); l; leave_event(&l), l = NULL)
#define input_dev_toggle(dev, on) lockdep_assert_held(&(dev)->event_lock)
#define input_dev_poller_start(p) assert(false)
#define input_dev_poller_stop(p) assert(false)
#define input_mt_release_slots(dev) ((void)0)
static inline bool input_dev_release_keys(struct input_dev *dev)
{
	assert(!test_bit(KEY_VOLUMEDOWN, dev->key));
	return false;
}
#define input_start_autorepeat(...) assert(false)
#define input_stop_autorepeat(...) assert(false)
#define input_handle_abs_event(...) (assert(false), 0)
#define add_input_randomness(...) ((void)0)
#define INPUT_CLK_MONO 0
#define ktime_set(...) 0

static int input_register_handler(struct input_handler *handler)
{
	assert(handler->event && !handler->events && !handler->filter && handler->passive_observer);
	return fail_register ? -1 : 0;
}

static void input_handle_setup_event_handler(struct input_handle *handle);

static int input_register_handle(struct input_handle *handle)
{
	assert(!handle->open && list_empty(&handle->handler->h_list));
	if (fail_handle)
		return -1;
	input_handle_setup_event_handler(handle);
	handle->handler->h_list.first = handle;
	/* Put the passive observer before the ordinary consumer in this test. */
	handle->d_node.first = handle->dev->h_list.first;
	handle->dev->h_list.first = handle;
	return 0;
}

static void input_unregister_handle(struct input_handle *handle)
{
	assert(handle->handler->h_list.first == handle && !handle->open);
	assert(handle->dev->h_list.first == handle);
	handle->handler->h_list.first = NULL;
	handle->dev->h_list.first = handle->d_node.first;
	synchronize_rcu();
}
