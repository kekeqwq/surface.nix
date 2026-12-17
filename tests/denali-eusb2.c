/* Single USB2 root. Real rc4 helpers; synthetic PM dispatch, bus, clock,
 * regulator, status and error results. No device access, including on ARM.
 */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BIT(n) (1u << (n))
#define ARRAY_SIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))
#define __iomem
#define THIS_MODULE NULL
#define ENOTSUPP 524
#ifndef ESHUTDOWN
#define ESHUTDOWN 108
#endif
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef int32_t s32;
struct device {
	struct device_node *of_node;
	void *data;
	bool wake;
	struct { int usage_count, disable_depth; } power;
};
struct platform_device { void *data; };
struct regulator { int votes; bool fail_disable; };
struct regulator_bulk_data { struct regulator *consumer; int ret; };
#include "types.inc"

struct phy_ops {
	int (*init)(struct phy *), (*exit)(struct phy *);
	int (*power_on)(struct phy *), (*power_off)(struct phy *);
	int (*set_mode)(struct phy *, enum phy_mode, int);
	void *owner;
};
struct phy {
	const struct phy_ops *ops;
	void *data;
	struct regulator *pwr;
	int init_count, power_count, mutex;
	struct { enum phy_mode mode; } attrs;
};
static struct phy hs, repeater;
static struct regulator vdd18, vdd3, vdd, vdda12;
static struct {
	int en_writes, clear_writes, force_writes, underflows, polls;
	int bus_suspends, bus_resumes, autoresumes, event_reads, refs_at_read, warnings;
	int hs_clks, glue_clks, irq, lpm_delays;
	u32 event;
	bool last_enable, fail_clear, timeout, fail_autoresume, removing;
} logbook;

/* Keep the last accepted EN_CTL1 value across vote changes by construction.
 * This is NOT a model of the PMIC retention or a readback. */
static int regmap_write(struct regmap *map, unsigned reg, unsigned val)
{
	if (reg == EUSB2_EN_CTL1) {
		assert(logbook.removing || (vdd18.votes && vdd3.votes));
		if (val) {
			assert(val == EUSB2_RPTR_EN);
			logbook.en_writes++;
		} else {
			logbook.clear_writes++;
			if (logbook.fail_clear)
				return -EIO;
		}
		logbook.last_enable = val != 0;
	} else if (reg == EUSB2_FORCE_EN_5 || reg == EUSB2_FORCE_VAL_5) {
		assert(val == BIT(6));
		logbook.force_writes++;
	}
	return 0;
}
#define regmap_read_poll_timeout(m, reg, v, cond, us, timeout_us) \
	(logbook.polls++, (v) = logbook.timeout ? 0 : RPTR_OK, (cond) ? 0 : -ETIMEDOUT)
#define of_property_read_u8(node, key, out) ((void)(node), *(out) = 0, -ENOENT)
#define of_property_read_s32 of_property_read_u8
static int regulator_enable(struct regulator *r) { r->votes++; return 0; }
static int regulator_disable(struct regulator *r)
{
	if (!r->votes) {
		logbook.underflows++;
		return -EIO;
	}
	if (r->fail_disable)
		return -EIO;
	r->votes--;
	return 0;
}
typedef int async_cookie_t;
#define ASYNC_DOMAIN_EXCLUSIVE(d)
#define async_schedule_domain(fn, arg, domain) fn(arg, 0)
#define async_synchronize_full_domain(d) ((void)0)
#define pr_err(...) ((void)0)
#define dev_warn(...) ((void)0)
#define dev_dbg(...) ((void)0)
#define dev_vdbg(...) ((void)0)
#define dev_err(dev, msg, ...) do { if (strstr(msg, "HS-PHY not in L2")) logbook.warnings++; } while (0)
#define mutex_lock(m) assert(!(*(m))++)
#define mutex_unlock(m) assert(--(*(m)) == 0)
#define phy_get_drvdata(p) ((p)->data)
#define platform_get_drvdata(p) ((p)->data)
static int phy_pm_runtime_get_sync(struct phy *p) { return -ENOTSUPP; }
#define phy_pm_runtime_put(p) ((void)(p))
#define phy_pm_runtime_put_sync(p) ((void)(p))
#define phy_set_mode(p, mode) phy_set_mode_ext(p, mode, 0)
static int reset_control_assert(struct reset_control *p) { return 0; }
static int reset_control_deassert(struct reset_control *p) { return 0; }
static int clocks(int n, int delta)
{
	int *count = n == 1 ? &logbook.hs_clks : &logbook.glue_clks;
	*count += delta;
	assert(*count == (delta > 0));
	return 0;
}
#define clk_bulk_prepare_enable(n, list) clocks(n, 1)
#define clk_bulk_disable_unprepare(n, list) clocks(n, -1)
static void usleep_range(int a, int b) { logbook.lpm_delays += a == 5000 && b == 6000; }
#include "phy.inc"

/* One already resolved usb2-phy, or no HCD PHY for the skip control. */
struct list_head { struct usb_phy_roothub *only; };
struct usb_phy_roothub { struct phy *phy; struct list_head list; };
static struct usb_phy_roothub entry = { .phy = &hs }, root_phys = { .list.only = &entry };
#define list_for_each_entry(e, head, link) for ((e) = (head)->only; (e); (e) = NULL)
#define list_for_each_entry_reverse list_for_each_entry
#define list_for_each_entry_continue_reverse(e, head, link) if (false)
#define usb_phy_roothub_alloc(dev) (&root_phys)
#define usb_phy_roothub_alloc_usb3_phy(dev) NULL
#define usb_phy_roothub_calibrate(p) 0
#define usb_hcd_is_primary_hcd(h) (!(h)->primary_hcd)
#define IS_ERR(p) false
#define PTR_ERR(p) (-EIO)

typedef struct { unsigned event; } pm_message_t;
enum { PM_EVENT_SUSPEND = 1, PM_EVENT_RESUME = 2, PM_EVENT_AUTO = 4,
       PM_EVENT_FREEZE = 8, PM_EVENT_QUIESCE = 16, PM_EVENT_PRETHAW = 32 };
#define PMSG_SUSPEND ((pm_message_t){PM_EVENT_SUSPEND})
#define PMSG_RESUME ((pm_message_t){PM_EVENT_RESUME})
#define PMSG_AUTO_SUSPEND ((pm_message_t){PM_EVENT_AUTO | PM_EVENT_SUSPEND})
#define PMSG_AUTO_RESUME ((pm_message_t){PM_EVENT_AUTO | PM_EVENT_RESUME})
#define PMSG_IS_AUTO(m) ((m).event & PM_EVENT_AUTO)
enum { USB_STATE_NOTATTACHED, USB_STATE_CONFIGURED, USB_STATE_ADDRESS, USB_STATE_SUSPENDED };
enum { HC_STATE_RUNNING, HC_STATE_RESUMING, HC_STATE_QUIESCING, HC_STATE_SUSPENDED };
enum { USB_QUIRK_RESET_RESUME = 1, USB_QUIRK_DISCONNECT_SUSPEND = 2, USB_SPEED_SUPER = 4 };
struct usb_driver { bool reset_resume; };
struct usb_interface { struct device dev; bool needs_remote_wakeup; };
struct usb_host_config {
	struct { int bNumInterfaces; } desc;
	struct usb_interface *interface[1];
};
struct usb_bus { struct device *sysdev; struct usb_device *root_hub; };
struct usb_device {
	struct device dev;
	struct usb_device *parent;
	struct usb_bus *bus;
	struct usb_host_config *actconfig;
	int state, quirks, speed;
	bool do_remote_wakeup, can_submit, reset_resume, port_is_suspended;
};
struct usb_hcd;
struct hc_driver {
	int (*bus_suspend)(struct usb_hcd *), (*bus_resume)(struct usb_hcd *);
	int (*hub_status_data)(struct usb_hcd *, char *);
};
struct usb_hcd {
	struct usb_bus self;
	struct usb_hcd *primary_hcd;
	struct usb_phy_roothub *phy_roothub;
	struct hc_driver *driver;
	bool skip_phy_initialization, cant_recv_wakeups;
	int state;
};
static struct usb_hcd hc;
static struct usb_device root;
static int bus_suspend(struct usb_hcd *h) { logbook.bus_suspends++; return 0; }
static int bus_resume(struct usb_hcd *h) { logbook.bus_resumes++; return 0; }
static int status_data(struct usb_hcd *h, char *buf) { return 0; }
static struct hc_driver bus_ops = { bus_suspend, bus_resume, status_data };
static struct usb_driver hub_driver = { .reset_resume = true };
#define device_may_wakeup(d) ((d)->wake)
#define device_can_wakeup(d) true
#define atomic_read(p) (*(p))
#define to_usb_driver(d) (&hub_driver)
#define to_usb_device(d) ((struct usb_device *)(d))
#define bus_to_hcd(b) ((struct usb_hcd *)(b))
#define HCD_DEAD(h) false
#define HCD_RH_RUNNING(h) ((h)->state == HC_STATE_RUNNING)
#define spin_lock_irq(l) ((void)0)
#define spin_unlock_irq(l) ((void)0)
#define clear_bit(...) ((void)0)
#define set_bit(...) ((void)0)
#define usb_set_device_state(d, s) ((d)->state = (s))
#define usb_hub_for_each_child(r, i, u) for ((i) = 0, (u) = NULL; (i) < 1 && (u); (i)++)
#define usb_hc_died(h) abort()
#define usb_port_suspend(d, m) (abort(), -EINVAL)
#define usb_port_resume(d, m) (abort(), -EINVAL)
#define usbfs_notify_suspend(d) ((void)0)
#define usbfs_notify_resume(d) ((void)0)
#define usb_offload_check(d) false
#define usb_offload_set_pm_locked(...) ((void)0)
#define usb_hcd_flush_endpoint(...) ((void)0)
#define usb_suspend_interface(...) 0
#define usb_resume_interface(...) ((void)0)
#define usb_get_std_status(d, t, i, out) (*(out) = 0, 0)
#define usb_mark_last_busy(d) ((void)0)
#define usb_suspend_device usb_generic_driver_suspend
#define usb_resume_device usb_generic_driver_resume
#define usb_port_disable(d) abort()
#define unbind_marked_interfaces(d) ((void)0)
#define unbind_no_pm_drivers_interfaces(d) ((void)0)
#define pm_runtime_disable(d) ((void)(d))
#define pm_runtime_enable(d) ((void)(d))
static int pm_runtime_set_active(struct device *d) { return 0; }
#define pm_runtime_set_suspended(d) ((void)(d))
int hcd_bus_resume(struct usb_device *, pm_message_t);
static int pm_runtime_resume(struct device *dev);
#include "hub.inc"
static int pm_runtime_resume(struct device *dev)
{
	logbook.autoresumes++;
	return logbook.fail_autoresume ? -EIO : usb_runtime_resume(dev);
}

/* No peripheral, OTG, secondary PHY, sideband or cable activity. */
enum { DWC3_GCTL_PRTCAP_HOST, DWC3_GCTL_PRTCAP_DEVICE, DWC3_GCTL_PRTCAP_OTG,
       DWC3_OTG_ROLE_DEVICE, DWC3_OTG_ROLE_HOST };
struct dwc3 {
	struct device *dev;
	int current_dr_role, current_otg_role, num_usb2_ports, num_usb3_ports;
	bool xhci, needs_full_reinit, susphy_state;
	bool dis_u2_susphy_quirk, dis_u3_susphy_quirk, dis_enblslpm_quirk;
	struct phy *usb2_generic_phy[1], *usb3_generic_phy[1];
	struct reset_control *reset;
	u32 usb2_cfg;
};
struct dwc3_qcom {
	struct dwc3 dwc;
	struct device *dev;
	int num_ports, num_clocks;
	struct { int usb2_speed; } ports[1];
	bool is_suspended, pm_suspended;
};
static struct dwc3_qcom glue;
static struct device controller;
#define to_dwc3_qcom(d) ((struct dwc3_qcom *)(d))
#define dev_get_drvdata(d) ((d)->data)
#define pm_runtime_suspended(d) false
#define usb_phy_init(...) ((void)0)
#define usb_phy_shutdown(...) ((void)0)
#define usb_phy_set_suspend(...) ((void)0)
#define DWC3_VER_IS_WITHIN(...) false
#define DWC3_GUSB2PHYCFG(i) 0
#define DWC3_GUSB3PIPECTL(i) 1
#define dwc3_readl(d, n) ((n) ? 0u : (d)->usb2_cfg)
#define dwc3_writel(d, n, v) do { assert(!(n)); (d)->usb2_cfg = (v); } while (0)
#define dwc3_event_buffers_cleanup(d) ((void)0)
#define dwc3_clk_disable(d) ((void)0)
#define dwc3_clk_enable(d) 0
#define dwc3_gadget_suspend(d) (abort(), -EINVAL)
#define dwc3_gadget_resume(d) abort()
#define synchronize_irq(n) abort()
#define dwc3_otg_init(d) abort()
#define dwc3_otg_exit(d) abort()
#define dwc3_otg_host_init(d) abort()
#define dwc3_set_prtcap(d, mode, ignore) assert((mode) == DWC3_GCTL_PRTCAP_HOST && (ignore))
#define pinctrl_pm_select_sleep_state(d) ((void)(d))
#define pinctrl_pm_select_default_state(d) ((void)(d))
#define dwc3_qcom_read_usb2_speed(q, i) 0
#define dwc3_qcom_enable_interrupts(q) (logbook.irq++)
#define dwc3_qcom_disable_interrupts(q) (logbook.irq--)
#define dwc3_qcom_interconnect_disable(q) 0
#define dwc3_qcom_interconnect_enable(q) 0
#define dwc3_qcom_setbits(q, reg, val) (logbook.event &= ~(val))
#define readl(reg) read_event()
static u32 read_event(void)
{
	assert(logbook.glue_clks);
	logbook.event_reads++;
	logbook.refs_at_read = hs.init_count;
	return logbook.event;
}
static int dwc3_core_init(struct dwc3 *dwc);
#include "host.inc"
static int dwc3_core_init(struct dwc3 *dwc)
{
	int ret = dwc3_phy_init(dwc);
	return ret ? ret : dwc3_phy_power_on(dwc);
}

static int hw_init(struct phy *p) { return 0; }
static const struct snps_eusb2_phy_drvdata snps_cfg = { .phy_init = hw_init, .num_clks = 1 };
static struct regulator_bulk_data supplies[] = { { &vdd18, 0 }, { &vdd3, 0 } };
static struct eusb2_repeater smb = {
	.dev = &controller, .phy = &repeater, .vregs = supplies, .cfg = &smb2360_eusb2_cfg,
};
static struct snps_eusb2_hsphy snps = {
	.data = &snps_cfg, .repeater = &repeater, .vregs = { { &vdd, 0 }, { &vdda12, 0 } },
};
static struct usb_interface hub = { .needs_remote_wakeup = true };
static struct usb_host_config config = { .desc.bNumInterfaces = 1, .interface = { &hub } };

static void setup(bool skip)
{
	logbook = (typeof(logbook)){ .glue_clks = 1 };
	vdd18 = vdd3 = vdd = vdda12 = (struct regulator){};
	repeater = (struct phy){ .ops = &eusb2_repeater_ops, .data = &smb };
	hs = (struct phy){ .ops = &snps_eusb2_hsphy_ops, .data = &snps };
	controller = (struct device){ .data = &glue.dwc };
	glue = (struct dwc3_qcom){ .dev = &controller, .num_ports = 1, .num_clocks = 2,
		.dwc = { .dev = &controller, .xhci = true, .num_usb2_ports = 1, .usb2_generic_phy = { &hs },
			 .dis_u2_susphy_quirk = true, .dis_enblslpm_quirk = true } };
	hc = (struct usb_hcd){ .self = { &controller, &root }, .driver = &bus_ops, .skip_phy_initialization = skip };
	root = (struct usb_device){ .state = USB_STATE_CONFIGURED, .actconfig = &config, .bus = &hc.self };
	assert(!dwc3_core_init(&glue.dwc));
	assert(!phy_set_mode(&hs, PHY_MODE_USB_HOST)); /* cold dwc3_core_init_mode */
	assert(!add_phy(&hc));
	assert(hs.init_count == 2 - skip && hs.power_count == hs.init_count);
	assert(repeater.init_count == 1 && logbook.en_writes == 1);
	assert(logbook.force_writes == 2 * (2 - skip));
}

static void cycle(bool skip, bool wake, bool root_wake, bool automatic, bool event, bool fail)
{
	setup(skip);
	controller.wake = wake;
	root.dev.wake = root_wake;
	logbook.fail_autoresume = fail;
	logbook.event = event ? PWR_EVNT_LPM_IN_L2_MASK : 0;
	if (automatic) {
		assert(!usb_runtime_suspend(&root.dev) && root.do_remote_wakeup);
		assert(hs.power_count == 2 - skip);
	}
	assert(!usb_suspend(&root.dev, PMSG_SUSPEND));
	bool already = automatic && (root_wake || fail);
	bool retained = !skip && already;
	assert(logbook.autoresumes == (automatic && !root_wake));
	assert(logbook.bus_suspends == automatic + !already);
	assert(!dwc3_qcom_pm_suspend(&controller));
	bool exited = !wake && !retained;
	assert(logbook.event_reads == 1 && logbook.warnings == !event);
	assert(logbook.refs_at_read == hs.init_count && !logbook.glue_clks);
	assert(logbook.irq == wake && logbook.lpm_delays == wake);
	assert(glue.dwc.usb2_cfg == (wake ? DWC3_GUSB2PHYCFG_ENBLSLPM | DWC3_GUSB2PHYCFG_SUSPHY : 0));
	assert(hs.init_count == (wake ? 2 - skip : retained));
	assert(hs.power_count == wake + retained);
	assert(repeater.init_count == !exited && logbook.hs_clks == !exited);
	assert(vdd18.votes == !exited && vdd3.votes == !exited);
	assert(vdd.votes == !exited && vdda12.votes == !exited);
	assert(logbook.clear_writes == (UPSTREAM && exited));
	assert(logbook.last_enable == !(UPSTREAM && exited));
	assert(!dwc3_qcom_pm_resume(&controller));
	assert(!usb_resume(&root.dev, PMSG_RESUME));
	assert(!logbook.irq && logbook.glue_clks && !logbook.event);
	assert(hs.init_count == 2 - skip + (retained && !wake));
	assert(hs.power_count == 2 - skip + retained);
	assert(logbook.bus_resumes == logbook.bus_suspends && root.state == USB_STATE_CONFIGURED);
	assert(repeater.init_count == 1 && logbook.en_writes == 1 + exited);
	assert(logbook.force_writes == 2 * (2 - skip) && logbook.last_enable && !glue.dwc.usb2_cfg);

	/* An unmatched HCD get in this schedule can affect the NEXT full
	 * suspend too. Do not assume that the counters reset between nights. */
	if (!wake) {
		root.dev.wake = false;
		assert(!usb_suspend(&root.dev, PMSG_SUSPEND));
		assert(!dwc3_qcom_pm_suspend(&controller));
		assert(hs.init_count == retained && hs.power_count == retained);
		assert(repeater.init_count == retained && logbook.clear_writes == 2 * (UPSTREAM && !retained));
		assert(!dwc3_qcom_pm_resume(&controller) && !usb_resume(&root.dev, PMSG_RESUME));
		assert(logbook.en_writes == 1 + 2 * !retained);
	}
}

static void failures(void)
{
	/* The provider ignores a failed disable write, even on successful exit. */
	setup(false);
	logbook.fail_clear = true;
	assert(!usb_suspend(&root.dev, PMSG_SUSPEND) && !dwc3_qcom_pm_suspend(&controller));
	assert(!hs.init_count && !repeater.init_count && !vdd3.votes && !vdd18.votes);
	assert(logbook.clear_writes == UPSTREAM && logbook.last_enable);

	/* Bulk disable fails after releasing vdd3; rollback succeeds. The generic
	 * repeater ref survives, the outer SNPS exit reports success anyway. */
	setup(false);
	vdd18.fail_disable = true;
	assert(!usb_suspend(&root.dev, PMSG_SUSPEND) && !dwc3_qcom_pm_suspend(&controller));
	assert(!hs.init_count && repeater.init_count == 1 && vdd3.votes == 1 && vdd18.votes == 1);
	vdd18.fail_disable = false;
	assert(!dwc3_qcom_pm_resume(&controller) && !usb_resume(&root.dev, PMSG_RESUME));
	assert(hs.init_count == 2 && repeater.init_count == 2 && logbook.polls == 1);
	assert(logbook.en_writes == 1 && logbook.last_enable == !UPSTREAM);

	/* No automatic retry: the failed provider init itself leaves two votes. */
	setup(false);
	assert(!usb_suspend(&root.dev, PMSG_SUSPEND) && !dwc3_qcom_pm_suspend(&controller));
	logbook.timeout = true;
	assert(dwc3_qcom_pm_resume(&controller) == -ETIMEDOUT);
	assert(!hs.init_count && !repeater.init_count && !vdd.votes && !vdda12.votes);
	assert(vdd18.votes == 1 && vdd3.votes == 1 && logbook.polls == 2);

	/* Separate removal, not PM: an unused instance never acquired votes. */
	struct regulator unused[2] = {};
	struct regulator_bulk_data idle[] = { { &unused[0], 0 }, { &unused[1], 0 } };
	struct eusb2_repeater unclaimed = { .cfg = smb.cfg, .vregs = idle };
	struct phy provider = { .data = &unclaimed };
	unclaimed.phy = &provider;
	logbook = (typeof(logbook)){ .removing = true };
	eusb2_repeater_remove(&(struct platform_device){ &unclaimed });
	assert(logbook.underflows == 1 && logbook.clear_writes == UPSTREAM);
}

int main(void)
{
	for (int m = 0; m < 32; m++)
		cycle(m & 1, m & 2, m & 4, m & 8, m & 16, false);
	for (int m = 0; m < 4; m++)
		cycle(m & 1, m & 2, false, true, false, true);
	failures();
	printf("%s: 32 PM cases, 4 autoresume failures, clear/disable/timeout/remove controls\n",
	       UPSTREAM ? "a6d71ecf" : "daily");
}
