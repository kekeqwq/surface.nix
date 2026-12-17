/* SPDX-License-Identifier: GPL-2.0-only */
/* Check-only companion to the panel gate. A notification is a hint to
 * recheck an existing retry, never a reason to create one. */
#define G6TS_LID_GRACE_MS	60000U

static void g6ts_lid_retry_locked(struct g6ts *ts)
{
	lockdep_assert_held(&ts->panel_lock);
	if (denali_panel_claim(&ts->panel))
		schedule_delayed_work(&ts->recovery_work,
				      msecs_to_jiffies(G6TS_RECOVERY_RETRY_MS));
}

static void g6ts_lid_recheck(struct input_handle *handle)
{
	struct g6ts *ts = handle->handler->private;
	unsigned long flags;

	spin_lock_irqsave(&ts->panel_lock, flags);
	g6ts_lid_retry_locked(ts);
	spin_unlock_irqrestore(&ts->panel_lock, flags);
}

/* A filtered open, a lost GPIO report or a grab can outlive the hold.
 * Allow one grace interval. Expiry cannot override a blank display. */
static void g6ts_lid_expire(struct timer_list *timer)
{
	struct g6ts *ts = timer_container_of(ts, timer, lid_timer);
	unsigned long flags;

	spin_lock_irqsave(&ts->panel_lock, flags);
	if (ts->lid_wait == G6TS_LID_HELD) {
		ts->lid_wait = G6TS_LID_EXPIRED;
		g6ts_lid_retry_locked(ts);
	}
	spin_unlock_irqrestore(&ts->panel_lock, flags);
}

static void g6ts_lid_event(struct input_handle *handle, unsigned int type,
			   unsigned int code, int value)
{
	/* Called under event_lock with IRQs disabled. Do not take io_lock. */
	if (type == EV_SW && code == SW_LID && !value)
		g6ts_lid_recheck(handle);
}

/* Called under RCU by the worker with io_lock held. Check the live input
 * core bitmap, not a shadow of possibly suppressed events. Publish the
 * unclaimed retry before releasing event_lock to order it against opens
 * delivered through this handle. Grabs/inhibition can delay delivery. */
static int g6ts_lid_hold(struct input_handle *handle, void *data)
{
	struct g6ts *ts = data;
	struct input_dev *dev = handle->dev;
	unsigned long flags;
	bool hold = false;

	spin_lock_irqsave(&dev->event_lock, flags);
	if (READ_ONCE(handle->open) > 0 && dev->ready &&
	    !rcu_access_pointer(dev->grab) && test_bit(SW_LID, dev->sw)) {
		spin_lock(&ts->panel_lock);
		if (ts->panel.pending && !ts->panel.paused &&
		    ts->lid_wait != G6TS_LID_EXPIRED) {
			if (ts->panel.enabled && ts->lid_wait == G6TS_LID_IDLE) {
				ts->lid_wait = G6TS_LID_HELD;
				mod_timer(&ts->lid_timer,
					  jiffies + msecs_to_jiffies(G6TS_LID_GRACE_MS));
			}
			ts->panel.claimed = false;
			hold = true;
		}
		spin_unlock(&ts->panel_lock);
	}
	spin_unlock_irqrestore(&dev->event_lock, flags);
	return hold;
}

static const struct input_device_id g6ts_lid_ids[] = {
	{
		.flags = INPUT_DEVICE_ID_MATCH_BUS | INPUT_DEVICE_ID_MATCH_EVBIT |
			 INPUT_DEVICE_ID_MATCH_SWBIT,
		.bustype = BUS_HOST,
		.evbit = { BIT_MASK(EV_SW) },
		.swbit = { BIT_MASK(SW_LID) },
	},
	{ }
};

static bool g6ts_lid_match(struct input_handler *handler, struct input_dev *dev)
{
	struct device *parent = dev->dev.parent;
	struct device_node *keys;
	bool match;

	if (!parent || !dev_is_platform(parent) || !parent->of_node ||
	    test_bit(SW_TABLET_MODE, dev->swbit))
		return false;

	/* A modern FDT's full_name is a component, not an absolute path. */
	keys = of_find_node_by_path("/gpio-keys");
	match = keys == parent->of_node && of_device_is_compatible(keys, "gpio-keys");
	of_node_put(keys);
	return match;
}

static int g6ts_lid_connect(struct input_handler *handler, struct input_dev *dev,
			    const struct input_device_id *id)
{
	struct g6ts *ts = handler->private;
	struct input_handle *handle = &ts->lid_handle;
	int ret;

	/* Input core serializes connect/disconnect; there is one such node. */
	if (!list_empty(&handler->h_list))
		return -ENODEV;
	*handle = (struct input_handle) {
		.name = handler->name,
		.dev = dev,
		.handler = handler,
	};
	ret = input_register_handle(handle);
	if (ret)
		return ret;
	ret = input_open_device(handle);
	if (ret)
		input_unregister_handle(handle);
	return ret;
}

static void g6ts_lid_disconnect(struct input_handle *handle)
{
	/* Device unregister can already have zeroed the passive handle. */
	if (READ_ONCE(handle->open) > 0)
		input_close_device(handle);
	input_unregister_handle(handle);
	/* RCU readers are drained; a lost source must not pin a retry. */
	g6ts_lid_recheck(handle);
}

static void g6ts_lid_register(struct g6ts *ts, enum g6ts_pm_mode mode)
{
	if (mode != G6TS_PM_OFF || !of_machine_is_compatible("microsoft,denali-oled") ||
	    !of_machine_is_compatible("qcom,x1e80100"))
		return;

	timer_setup(&ts->lid_timer, g6ts_lid_expire, 0);
	ts->lid = (struct input_handler) {
		.private = ts,
		.name = "denali-a1-recheck",
		.id_table = g6ts_lid_ids,
		.match = g6ts_lid_match,
		.connect = g6ts_lid_connect,
		.disconnect = g6ts_lid_disconnect,
		.passive_observer = true,
		.event = g6ts_lid_event,
		.start = g6ts_lid_recheck,
	};
	ts->lid_registered = !input_register_handler(&ts->lid);
}
