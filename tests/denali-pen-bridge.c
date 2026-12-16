/* SPDX-License-Identifier: GPL-2.0-only */
/* Run the actual bridge against deterministic workqueue, allocation and HID
 * boundaries. This is not a model of SPI, kernel scheduling or DFT decoding. */
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef unsigned long long u64;
#include <stdbool.h>

#define G6TS_SP11_VENDOR_ID 0x045e
#define G6TS_SP11_PRODUCT_ID 0x0c83
#define G6TS_SP11_VERSION_ID 4
#define G6TS_SP11_REPORT_DESCRIPTOR_LEN 1484U
#define G6TS_FEATURE06_LEN 119U
#define HIDSPI_INPUT_BODY_HEADER_SIZE 4U
#define G6TS_MAX_BODY 8192U
#define BUS_SPI 0x1c
#define HID_INPUT_REPORT 0
#define HID_OUTPUT_REPORT 1
#define HID_FEATURE_REPORT 2
#define HID_REQ_GET_REPORT 1
#define HID_REQ_SET_REPORT 9
#define HID_CONNECT_HIDRAW 4
#define HID_CLAIMED_HIDRAW 4
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
#define to_delayed_work(p) container_of(p, struct delayed_work, work)
#define dev_info(dev, ...) ((void)0)
#define dev_warn(dev, ...) ((void)0)
#define dev_warn_ratelimited(dev, ...) ((void)0)
#define dev_name(d) "spi0.0"
#define strscpy(a, s) snprintf(a, sizeof(a), "%s", s)
#define IS_ERR(p) ((intptr_t)(p) == -ENOMEM)
#define IS_ERR_OR_NULL(p) (!(p) || IS_ERR(p))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define GFP_KERNEL 0
#define kmalloc(n, flags) alloc(n)
#define kzalloc(n, flags) alloc(n)

static unsigned int live, allocs, fail_at, adds, destroys, reports;
static void *alloc(size_t n)
{
	if (++allocs == fail_at)
		return NULL;
	void *p = calloc(1, n);
	assert(p);
	live++;
	return p;
}
static void kfree(void *p)
{
	if (p) {
		assert(live);
		live--;
		free(p);
	}
}
static u32 get_unaligned_le32(const u8 *p)
{
	return p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24;
}
struct mutex { bool held; };
static struct mutex io;
#define lockdep_assert_held(m) assert((m)->held)
static void mutex_lock(struct mutex *m) { assert(!m->held); m->held = true; }
static void mutex_unlock(struct mutex *m) { assert(m->held); m->held = false; }
struct work_struct { void (*fn)(struct work_struct *); };
struct delayed_work { struct work_struct work; bool pending; unsigned int delay; };
#define INIT_DELAYED_WORK(w, f) ((w)->work.fn = (f))
#define msecs_to_jiffies(ms) (ms)
#define system_freezable_wq 1
static void mod_delayed_work(int queue, struct delayed_work *w, unsigned int delay)
{
	assert(queue == 1 && io.held && w->work.fn);
	w->pending = true;
	w->delay = delay;
}
static void cancel_delayed_work_sync(struct delayed_work *w)
{
	assert(!io.held);
	w->pending = false;
}
struct hid_device;
struct device { struct device *parent; };
struct hid_device_id { int bus, group, vendor, product; };
#define HID_DEVICE(b, g, v, p) b, g, v, p
struct hid_driver {
	const char *name;
	const struct hid_device_id *id_table;
	int (*probe)(struct hid_device *, const struct hid_device_id *);
	void (*remove)(struct hid_device *);
};
struct hid_ll_driver {
	int (*parse)(struct hid_device *);
	int (*start)(struct hid_device *);
	void (*stop)(struct hid_device *);
	int (*open)(struct hid_device *);
	void (*close)(struct hid_device *);
	int (*raw_request)(struct hid_device *, unsigned char, u8 *, size_t, unsigned char, int);
	unsigned int max_buffer_size;
};
struct hid_report { unsigned int size; };
struct hid_device {
	struct device dev;
	void *driver_data;
	const struct hid_ll_driver *ll_driver;
	struct hid_driver *driver;
	struct { struct hid_report *report_id_hash[256]; } report_enum[3];
	int bus, group, vendor, product, version, claimed;
	char name[100], phys[100];
};
static int hid_parse_report(struct hid_device *, const u8 *, size_t);
static int hid_parse(struct hid_device *);
static int hid_hw_start(struct hid_device *, unsigned int);
static void hid_hw_stop(struct hid_device *);
static struct hid_device *hid_allocate_device(void);
static int hid_add_device(struct hid_device *);
static void hid_destroy_device(struct hid_device *);
static int hid_safe_input_report(struct hid_device *, int, u8 *, size_t, u32, int);

#include "denali-pen.h"

static struct denali_pen pen;
static struct device parent;
static struct hid_report mode = { 8 }, meta = { 119 * 8 }, dft = { 4349 * 8 };
static u8 data[G6TS_MAX_BODY];
static enum { OK, ALLOC_RESET, ADD_RESET, ADD_NEW, BAD_DESC, MISSING_REPORT,
	      GENERIC, CLAIM_INPUT, START_FAIL, ADD_FAIL } fault;
static int report_error;

static void recover(void)
{
	mutex_lock(&io);
	denali_pen_invalidate(&pen);
	pen.next.metadata[0]++;
	pen.next.descriptor[0] = 42;
	denali_pen_attach(&pen);
	mutex_unlock(&io);
}
static void reset(void)
{
	mutex_lock(&io);
	denali_pen_invalidate(&pen);
	mutex_unlock(&io);
}
static void dispatch(void)
{
	assert(pen.work.pending && !io.held);
	pen.work.pending = false;
	pen.work.work.fn(&pen.work.work);
	assert(!io.held);
}
static int hid_parse_report(struct hid_device *hid, const u8 *desc, size_t n)
{
	assert(n == 1484 && desc[0] == 42);
	return fault == BAD_DESC ? -EINVAL : 0;
}
static int hid_parse(struct hid_device *hid)
{
	hid->report_enum[2].report_id_hash[5] = &mode;
	hid->report_enum[2].report_id_hash[6] = &meta;
	for (unsigned int i = 0; i < ARRAY_SIZE(denali_pen_ids); i++)
		hid->report_enum[0].report_id_hash[denali_pen_ids[i]] = &dft;
	if (fault == MISSING_REPORT)
		hid->report_enum[0].report_id_hash[0x1a] = NULL;
	return 0;
}
static int hid_hw_start(struct hid_device *hid, unsigned int mask)
{
	assert(mask == HID_CONNECT_HIDRAW && !io.held);
	if (fault == START_FAIL || hid->ll_driver->start(hid))
		return -ENODEV;
	hid->claimed = fault == CLAIM_INPUT ? 5 : 4;
	return 0;
}
static void hid_hw_stop(struct hid_device *hid)
{
	hid->ll_driver->close(hid);
	hid->ll_driver->stop(hid);
	hid->claimed = 0;
}
static struct hid_device *hid_allocate_device(void)
{
	assert(!io.held);
	if (fault == ALLOC_RESET)
		reset();
	struct hid_device *hid = alloc(sizeof(*hid));
	return hid ? hid : (struct hid_device *)(intptr_t)-ENOMEM;
}
static int hid_add_device(struct hid_device *hid)
{
	assert(!io.held && !pen.child);
	assert(hid->dev.parent == &parent && hid->bus == 0x1c && hid->group == DENALI_PEN_GROUP);
	assert(hid->vendor == 0x045e && hid->product == 0x0c83 && hid->version == 4);
	assert(hid->ll_driver->max_buffer_size >= 4350);
	assert(!strcmp(hid->phys, "spi0.0/denali-pen"));
	adds++;
	if (fault == ADD_FAIL || hid->ll_driver->parse(hid))
		return -EINVAL;
	if (fault == GENERIC) {
		struct hid_driver generic = { 0 };
		hid->driver = &generic;
		assert(hid->ll_driver->start(hid) == -ENODEV);
		hid->driver = NULL;
	} else {
		hid->driver = &denali_pen_driver;
		if (hid->driver->probe(hid, hid->driver->id_table))
			hid->driver = NULL; /* device_add can succeed without a driver */
	}
	if (fault == ADD_RESET)
		reset();
	if (fault == ADD_NEW)
		recover();
	return 0;
}
static void hid_destroy_device(struct hid_device *hid)
{
	assert(!io.held && !pen.child && !IS_ERR_OR_NULL(hid));
	if (hid->driver)
		hid->driver->remove(hid);
	assert(!hid->claimed);
	destroys++;
	kfree(hid);
}
static int hid_safe_input_report(struct hid_device *hid, int type, u8 *buf,
				 size_t cap, u32 len, int irq)
{
	assert(io.held && pen.ready && pen.child && pen.child->hid == hid);
	assert(type == HID_INPUT_REPORT && irq == 1 && cap >= len && len >= 10);
	assert(buf[0] == 11 || buf[0] == 12 || buf[0] == 13 || buf[0] == 26);
	assert(buf != data && !memcmp(buf + 1, data, len - 1));
	memset(buf, 0xaa, cap); /* even a destructive HID path cannot change native data */
	reports++;
	return report_error;
}
static void features(struct hid_device *hid)
{
	u8 reply[130] = { 0 };
	int (*request)(struct hid_device *, u8, u8 *, size_t, u8, int) = hid->ll_driver->raw_request;
	u8 saved = pen.next.metadata[0];
	pen.next.metadata[0]++;
	for (unsigned int len = 0; len <= sizeof(reply); len++) {
		memset(reply, 0xa5, sizeof(reply));
		int n = request(hid, 6, reply, len, 2, HID_REQ_GET_REPORT);
		if (len == 120) {
			assert(n == 120 && reply[0] == 6 && reply[1] == saved && reply[119] == 0);
			assert(reply[120] == 0xa5);
		} else {
			assert(n < 0 && reply[0] == 0xa5);
		}
	}
	assert(request(hid, 6, NULL, 120, 2, HID_REQ_GET_REPORT) < 0);
	for (unsigned int id = 0; id <= 255; id++) {
		reply[0] = id;
		reply[1] = 0;
		assert((request(hid, id, reply, 2, 2, HID_REQ_SET_REPORT) == 2) == (id == 5));
		assert(request(hid, id, reply, 2, 1, HID_REQ_SET_REPORT) < 0);
		assert(request(hid, id, reply, 2, 0, HID_REQ_GET_REPORT) < 0);
		assert((request(hid, id, reply, 120, 2, HID_REQ_GET_REPORT) == 120) == (id == 6));
	}
	reply[0] = 5;
	reply[1] = 1;
	assert(request(hid, 5, reply, 2, 2, HID_REQ_SET_REPORT) == 2);
	assert(request(hid, 5, reply, 3, 2, HID_REQ_SET_REPORT) < 0);
	reply[1] = 2;
	assert(request(hid, 5, reply, 2, 2, HID_REQ_SET_REPORT) < 0);
	reply[0] = 6;
	reply[1] = 0;
	assert(request(hid, 5, reply, 2, 2, HID_REQ_SET_REPORT) < 0);
}
static void relay(void)
{
	struct hid_device *hid = pen.child->hid;
	data[2] = 7;
	data[4348] = 42;
	mutex_lock(&io);
	denali_pen_report(&pen, 26, data, 4349);
	assert(!reports); /* no reader */
	assert(!hid->ll_driver->open(hid));
	for (unsigned int id = 0; id <= 255; id++)
		denali_pen_report(&pen, id, data, 4349);
	assert(reports == 4 && data[2] == 7 && data[4348] == 42);
	for (unsigned int len = 0; len < 9; len++)
		denali_pen_report(&pen, 11, data, len);
	denali_pen_report(&pen, 11, data, 4350);
	denali_pen_report(&pen, 26, data, UINT16_MAX);
	data[2] = 6;
	denali_pen_report(&pen, 11, data, 9);
	data[2] = 8;
	denali_pen_report(&pen, 11, data, 9);
	data[5] = 255;
	denali_pen_report(&pen, 11, data, 4349);
	assert(reports == 4);
	data[5] = 0;
	data[2] = 7;
	report_error = -EIO;
	denali_pen_report(&pen, 11, data, 9);
	assert(reports == 5 && pen.ready && pen.child && !pen.work.pending);
	hid->ll_driver->close(hid);
	denali_pen_report(&pen, 11, data, 9);
	assert(reports == 5);
	mutex_unlock(&io);
}
int main(void)
{
	denali_pen_init(&pen, &parent, &io, true);
	recover();
	assert(!pen.work.pending); /* HID driver registration failed */
	denali_pen_registered = true;
	denali_pen_init(&pen, &parent, &io, false);
	recover();
	assert(!pen.work.pending); /* warm/legacy policy */
	denali_pen_init(&pen, &parent, &io, true);
	recover();
	assert(pen.work.delay == 250);
	denali_pen_quiesce(&pen);
	assert(!pen.work.pending && !pen.child && !live);
	recover();
	dispatch();
	assert(pen.child && adds == 1 && !destroys);
	features(pen.child->hid);
	relay();
	reset();
	assert(pen.work.pending && !pen.work.delay && !pen.ready);
	recover(); /* fast recovery before queued teardown */
	assert(!pen.child->hid->ll_driver->open(pen.child->hid));
	mutex_lock(&io);
	denali_pen_report(&pen, 11, data, 9);
	mutex_unlock(&io);
	assert(reports == 5);
	dispatch();
	assert(pen.child && adds == 2 && destroys == 1);
	reset();
	dispatch();
	assert(!live && !pen.child && destroys == 2);
	for (int i = 1; i <= 3; i++) {
		fail_at = allocs + i;
		recover();
		dispatch();
		assert(!pen.child && !live && !pen.work.pending);
	}
	for (fault = ALLOC_RESET; fault <= ADD_FAIL; fault++) {
		recover();
		dispatch();
		assert(!pen.child && !live);
		assert(pen.work.pending == (fault == ADD_NEW));
	}
	fault = OK;
	unsigned int *fields[] = { &mode.size, &meta.size, &dft.size, &dft.size, &dft.size };
	unsigned int bad[] = { 0, 120 * 8, 8 * 8, 9 * 8 + 1, (8192 - 3) * 8 };
	for (size_t i = 0; i < ARRAY_SIZE(fields); i++) {
		unsigned int good = *fields[i];
		*fields[i] = bad[i];
		recover();
		dispatch();
		assert(!pen.child && !live && !pen.work.pending);
		*fields[i] = good;
	}
	for (unsigned int i = 0; i < 100; i++) {
		recover();
		dispatch();
		assert(pen.child && !pen.work.pending);
		denali_pen_quiesce(&pen);
		assert(!pen.child && !pen.ready && !live && !pen.work.pending);
	}
	puts("G6 pen: HID isolation, bounds, faults, stale generations and 100 teardown cycles OK");
}
