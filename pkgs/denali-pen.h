/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Optional 045e:0c83 DFT transport for iptsd. The four report IDs and the
 * HIDRAW-only approach follow the SP11 work of ooaklee, Leon Silcott and
 * Justin White (FadyAckad/linux-sp11 b7793e2fa5ff, patch 0043). This bridge
 * has no controller operations: both feature replies and the descriptor
 * come from one successful native G6 attach. Never issue SPI from HID.
 */
#ifndef DENALI_PEN_H
#define DENALI_PEN_H

/* Local to this module. Also check the LL driver, not just the numeric ID. */
#define DENALI_PEN_GROUP 0x0106
#define DENALI_PEN_DELAY_MS 250

struct denali_pen_info {
	u8 descriptor[G6TS_SP11_REPORT_DESCRIPTOR_LEN];
	u8 metadata[G6TS_FEATURE06_LEN];
};

static const u8 denali_pen_ids[] = { 0x0b, 0x0c, 0x0d, 0x1a };

/* One immutable snapshot per child. HID callbacks never dereference G6 state. */
struct denali_pen_child {
	struct hid_device *hid;
	struct denali_pen_info info;
	u64 generation;
	u16 limits[ARRAY_SIZE(denali_pen_ids)];
	bool open;
	u8 *packet;
};

struct denali_pen {
	struct device *parent;
	struct mutex *lock; /* G6 io_lock */
	struct delayed_work work;
	struct denali_pen_info next;
	struct denali_pen_child *child;
	u64 generation;
	bool enabled;
	bool ready;
};

static struct hid_driver denali_pen_driver;
static bool denali_pen_registered;

static int denali_pen_parse(struct hid_device *hid)
{
	struct denali_pen_child *child = hid->driver_data;

	return hid_parse_report(hid, child->info.descriptor,
				sizeof(child->info.descriptor));
}

static int denali_pen_start(struct hid_device *hid)
{
	/* Even hid.ignore_special_drivers must not create a second touchscreen. */
	return hid->driver == &denali_pen_driver ? 0 : -ENODEV;
}

static void denali_pen_stop(struct hid_device *hid)
{
}

static int denali_pen_open(struct hid_device *hid)
{
	struct denali_pen_child *child = hid->driver_data;

	WRITE_ONCE(child->open, true);
	return 0;
}

static void denali_pen_close(struct hid_device *hid)
{
	struct denali_pen_child *child = hid->driver_data;

	WRITE_ONCE(child->open, false);
}

static int denali_pen_feature(struct hid_device *hid, unsigned char id,
			      u8 *buf, size_t len, unsigned char type, int req)
{
	const struct denali_pen_child *child = hid->driver_data;

	if (!buf || len < 2)
		return -EINVAL;
	if (type != HID_FEATURE_REPORT)
		return -EOPNOTSUPP;
	/* Buffer for GET is uninitialized on entry from hidraw_get_report(). */
	if (req == HID_REQ_GET_REPORT && id == 0x06) {
		if (len != sizeof(child->info.metadata) + 1)
			return -EMSGSIZE;
		buf[0] = id;
		memcpy(buf + 1, child->info.metadata, len - 1);
		return len;
	}
	/* SET_FEATURE 05 at iptsd start/exit is a local no-op, including 0. */
	if (req == HID_REQ_SET_REPORT && id == 0x05 && len == 2 &&
	    buf[0] == id && buf[1] <= 1)
		return len;
	return -EOPNOTSUPP;
}

static const struct hid_ll_driver denali_pen_ll = {
	.parse = denali_pen_parse,
	.start = denali_pen_start,
	.stop = denali_pen_stop,
	.open = denali_pen_open,
	.close = denali_pen_close,
	.raw_request = denali_pen_feature,
	.max_buffer_size = G6TS_MAX_BODY,
};

static int denali_pen_probe(struct hid_device *hid, const struct hid_device_id *id)
{
	struct denali_pen_child *child = hid->driver_data;
	struct hid_report **features, *report;
	unsigned int i;
	int ret;

	if (hid->ll_driver != &denali_pen_ll || !child)
		return -ENODEV;
	ret = hid_parse(hid);
	if (ret)
		return ret;

	features = hid->report_enum[HID_FEATURE_REPORT].report_id_hash;
	if (!features[5] || features[5]->size != 8 ||
	    !features[6] || features[6]->size != G6TS_FEATURE06_LEN * 8)
		return -EPROTO;
	for (i = 0; i < ARRAY_SIZE(denali_pen_ids); i++) {
		report = hid->report_enum[HID_INPUT_REPORT].report_id_hash[denali_pen_ids[i]];
		if (!report || report->size % 8 || report->size < 9 * 8 ||
		    report->size / 8 > G6TS_MAX_BODY - HIDSPI_INPUT_BODY_HEADER_SIZE)
			return -EPROTO;
		WRITE_ONCE(child->limits[i], report->size / 8);
	}
	return hid_hw_start(hid, HID_CONNECT_HIDRAW);
}

static const struct hid_device_id denali_pen_devices[] = {
	{ HID_DEVICE(BUS_SPI, DENALI_PEN_GROUP, G6TS_SP11_VENDOR_ID, G6TS_SP11_PRODUCT_ID) },
	{ }
};

static struct hid_driver denali_pen_driver = {
	.name = "denali-g6-pen",
	.id_table = denali_pen_devices,
	.probe = denali_pen_probe,
	.remove = hid_hw_stop,
};

/* The caller has already checked the SPI transfer, class and content length.
 * Keep the native parser's buffer private: HID may pad or modify its input.
 */
static void denali_pen_report(struct denali_pen *pen, u8 id, const u8 *data, u16 len)
{
	struct denali_pen_child *child = pen->child;
	unsigned int i;
	u32 size;
	int ret;

	lockdep_assert_held(pen->lock);
	if (!pen->ready || !child || child->generation != pen->generation ||
	    !READ_ONCE(child->open))
		return;
	for (i = 0; i < ARRAY_SIZE(denali_pen_ids); i++)
		if (id == denali_pen_ids[i])
			break;
	if (i == ARRAY_SIZE(denali_pen_ids))
		return;
	/* Two-byte scan time, then a seven-byte frame header including size. */
	if (len < 9 || len > READ_ONCE(child->limits[i]))
		goto malformed;
	size = get_unaligned_le32(data + 2);
	if (size < 7 || size > len - 2U)
		goto malformed;
	child->packet[0] = id;
	memcpy(child->packet + 1, data, len);
	ret = hid_safe_input_report(child->hid, HID_INPUT_REPORT, child->packet,
				    G6TS_MAX_BODY, len + 1, 1);
	if (ret && ret != -ENODEV && ret != -EBUSY)
		dev_warn_ratelimited(pen->parent, "pen report dropped: %d\n", ret);
	return;
malformed:
	dev_warn_ratelimited(pen->parent, "invalid pen report %02x length %u\n", id, len);
}

static void denali_pen_destroy(struct denali_pen_child *child)
{
	if (!child)
		return;
	if (!IS_ERR_OR_NULL(child->hid))
		hid_destroy_device(child->hid);
	kfree(child->packet);
	kfree(child);
}

/* Only the worker and (after draining it) PM/remove may own a detached child.
 * Never call into HID registration or destruction while holding io_lock.
 */
static void denali_pen_work(struct work_struct *work)
{
	struct denali_pen *pen = container_of(to_delayed_work(work), struct denali_pen, work);
	struct denali_pen_child *child;
	struct hid_device *hid;
	u64 generation;
	bool ready;
	int ret = -ENOMEM;

	mutex_lock(pen->lock);
	child = pen->child;
	generation = pen->generation;
	ready = pen->ready;
	if (ready && child && child->generation == generation) {
		mutex_unlock(pen->lock);
		return;
	}
	pen->child = NULL;
	mutex_unlock(pen->lock);
	denali_pen_destroy(child);
	if (!ready)
		return;

	child = kzalloc(sizeof(*child), GFP_KERNEL);
	if (!child)
		goto failed;
	child->packet = kmalloc(G6TS_MAX_BODY, GFP_KERNEL);
	if (!child->packet)
		goto failed;
	child->hid = hid = hid_allocate_device();
	if (IS_ERR(hid)) {
		ret = PTR_ERR(hid);
		goto failed;
	}
	mutex_lock(pen->lock);
	if (generation != pen->generation || !pen->ready) {
		mutex_unlock(pen->lock);
		goto stale;
	}
	child->info = pen->next;
	child->generation = generation;
	mutex_unlock(pen->lock);

	hid->driver_data = child;
	hid->ll_driver = &denali_pen_ll;
	hid->dev.parent = pen->parent;
	hid->bus = BUS_SPI;
	hid->group = DENALI_PEN_GROUP;
	hid->vendor = G6TS_SP11_VENDOR_ID;
	hid->product = G6TS_SP11_PRODUCT_ID;
	hid->version = G6TS_SP11_VERSION_ID;
	strscpy(hid->name, "Microsoft Surface G6 Pen DFT");
	snprintf(hid->phys, sizeof(hid->phys), "%s/denali-pen", dev_name(pen->parent));
	ret = hid_add_device(hid);
	if (ret)
		goto failed;
	if (READ_ONCE(hid->claimed) != HID_CLAIMED_HIDRAW) {
		ret = -ENODEV;
		goto failed;
	}
	mutex_lock(pen->lock);
	if (generation != pen->generation || !pen->ready) {
		mutex_unlock(pen->lock);
		goto stale;
	}
	pen->child = child;
	mutex_unlock(pen->lock);
	dev_info(pen->parent, "pen HIDRAW bridge ready generation=%llu\n", generation);
	return;
failed:
	/* One attempt per successful native attach, no touch reset or timer loop. */
	dev_warn(pen->parent, "pen HIDRAW bridge unavailable: %d\n", ret);
stale:
	denali_pen_destroy(child);
}

static void denali_pen_init(struct denali_pen *pen, struct device *parent,
			    struct mutex *lock, bool cold)
{
	pen->parent = parent;
	pen->lock = lock;
	pen->enabled = cold && denali_pen_registered;
	INIT_DELAYED_WORK(&pen->work, denali_pen_work);
}

static void denali_pen_invalidate(struct denali_pen *pen)
{
	lockdep_assert_held(pen->lock);
	pen->ready = false;
	pen->generation++;
	if (pen->child)
		mod_delayed_work(system_freezable_wq, &pen->work, 0);
}

static void denali_pen_attach(struct denali_pen *pen)
{
	lockdep_assert_held(pen->lock);
	if (!pen->enabled)
		return;
	pen->ready = true;
	mod_delayed_work(system_freezable_wq, &pen->work,
			 msecs_to_jiffies(DENALI_PEN_DELAY_MS));
}

/* All producers (threaded IRQ and recovery) must already have been drained. */
static void denali_pen_quiesce(struct denali_pen *pen)
{
	struct denali_pen_child *child;

	cancel_delayed_work_sync(&pen->work);
	mutex_lock(pen->lock);
	child = pen->child;
	pen->child = NULL;
	denali_pen_invalidate(pen);
	mutex_unlock(pen->lock);
	denali_pen_destroy(child);
}
#endif
