// SPDX-License-Identifier: GPL-2.0-only
/*
 * Denali USB-C VBUS suspend cutoff.
 *
 * Drives the per-port USB-C receptacle VBUS switch enable lines to the
 * off level during system suspend and restores their pre-suspend level
 * on resume. Suspend-failure rollback is provided by the pm notifier
 * framework: suspend_prepare() uses pm_notifier_call_chain_robust(), so
 * returning NOTIFY_BAD from PM_SUSPEND_PREPARE makes the kernel run
 * PM_POST_SUSPEND for rollback (kernel/power/suspend.c).
 *
 * The GPIO numbers and off level are module parameters and MUST be
 * established first by board-level continuity evidence on the owner's
 * board (surface.nix docs/denali-vbus-board-probe-plan.md and
 * docs/denali-vbus-cutoff-implementation.md). Never guess a GPIO.
 *
 * The xHCI wake mask covers a600000.usb (port0) and a800000.usb (port1):
 * the pre-suspend sysfs state is read at probe time and restored exactly.
 * gpio-keys (power key) wake is never touched.
 */

#include <linux/module.h>
#include <linux/notifier.h>
#include <linux/suspend.h>
#include <linux/delay.h>
#include <linux/gpio/legacy.h>
#include <linux/pm_wakeup.h>
#include <linux/device.h>
#include <linux/platform_device.h>
#include <linux/fs.h>

#define VB_MAX_PORTS 2

static int port0_gpio = -1;
static int port1_gpio = -1;
static int off_level;
static int mask_usb_wake = 1;

module_param(port0_gpio, int, 0444);
MODULE_PARM_DESC(port0_gpio,
		 "TLMM GPIO for port0 VBUS switch EN (evidence-based only)");
module_param(port1_gpio, int, 0444);
MODULE_PARM_DESC(port1_gpio,
		 "TLMM GPIO for port1 VBUS switch EN (evidence-based only)");
module_param(off_level, int, 0444);
MODULE_PARM_DESC(off_level, "GPIO level that turns the VBUS switch off");
module_param(mask_usb_wake, int, 0444);
MODULE_PARM_DESC(mask_usb_wake,
		 "mask xHCI wake while cutoff is active (default 1)");

static const char *const port_names[VB_MAX_PORTS] = { "port0", "port1" };
static const char *const wake_names[VB_MAX_PORTS] = { "a600000.usb", "a800000.usb" };
static const char *const wake_paths[VB_MAX_PORTS] = {
	"/sys/devices/platform/soc@0/a600000.usb/power/wakeup",
	"/sys/devices/platform/soc@0/a800000.usb/power/wakeup",
};

static int gpios[VB_MAX_PORTS];
static int initial_level[VB_MAX_PORTS];
static bool gpio_active[VB_MAX_PORTS];
static int wake_saved[VB_MAX_PORTS];
static bool wake_masked[VB_MAX_PORTS];
static struct device *wake_dev[VB_MAX_PORTS];
static bool cutoff_armed;

static int read_wakeup_state(const char *path)
{
	char buf[16];
	struct file *f;
	loff_t pos = 0;
	ssize_t n;

	f = filp_open(path, O_RDONLY, 0);
	if (IS_ERR(f))
		return (int)PTR_ERR(f);
	n = kernel_read(f, buf, sizeof(buf) - 1, &pos);
	filp_close(f, NULL);
	if (n <= 0)
		return -EIO;
	buf[n] = '\0';
	if (!strncmp(buf, "enabled", 7))
		return 1;
	if (!strncmp(buf, "disabled", 8))
		return 0;
	return -1;
}

static int set_level_checked(int i, int level)
{
	int j;

	gpio_set_value(gpios[i], level);
	for (j = 0; j < 5; j++) {
		if (gpio_get_value(gpios[i]) == level)
			return 0;
		msleep(2);
	}
	pr_err("vbus-cutoff: %s readback %d want %d\n", port_names[i],
	       gpio_get_value(gpios[i]), level);
	return -EIO;
}

static void restore_all(void)
{
	int i;

	for (i = 0; i < VB_MAX_PORTS; i++) {
		if (gpio_active[i]) {
			gpio_set_value(gpios[i], initial_level[i]);
			if (gpio_get_value(gpios[i]) != initial_level[i])
				pr_err("vbus-cutoff: %s restore mismatch\n",
				       port_names[i]);
			gpio_active[i] = false;
		}
		if (wake_masked[i] && wake_dev[i] && wake_saved[i] == 1) {
			device_set_wakeup_enable(wake_dev[i], true);
			wake_masked[i] = false;
		}
	}
	cutoff_armed = false;
}

static int vbus_cutoff_notify(struct notifier_block *nb, unsigned long event,
			      void *data)
{
	int i;
	int configured = 0;

	for (i = 0; i < VB_MAX_PORTS; i++)
		if (gpios[i] >= 0)
			configured++;
	if (!configured)
		return NOTIFY_DONE;

	switch (event) {
	case PM_SUSPEND_PREPARE:
		if (cutoff_armed)
			return NOTIFY_DONE;
		if (mask_usb_wake) {
			for (i = 0; i < VB_MAX_PORTS; i++) {
				if (wake_dev[i] && wake_saved[i] == 1) {
					device_set_wakeup_enable(wake_dev[i], false);
					wake_masked[i] = true;
				}
			}
		}
		for (i = 0; i < VB_MAX_PORTS; i++) {
			if (gpios[i] < 0)
				continue;
			initial_level[i] = gpio_get_value(gpios[i]);
			if (set_level_checked(i, off_level)) {
				pr_err("vbus-cutoff: aborting suspend\n");
				restore_all();
				return NOTIFY_BAD;
			}
			gpio_active[i] = true;
		}
		cutoff_armed = true;
		pr_info("vbus-cutoff: suspend cutoff active (off level %d)\n",
			off_level);
		return NOTIFY_OK;
	case PM_POST_SUSPEND:
	case PM_POST_HIBERNATION:
		if (!cutoff_armed)
			return NOTIFY_DONE;
		restore_all();
		pr_info("vbus-cutoff: resumed, levels restored\n");
		return NOTIFY_OK;
	default:
		return NOTIFY_DONE;
	}
}

static struct notifier_block vbus_cutoff_nb = {
	.notifier_call = vbus_cutoff_notify,
};

static void put_ports(void)
{
	int i;

	for (i = 0; i < VB_MAX_PORTS; i++) {
		if (wake_dev[i]) {
			put_device(wake_dev[i]);
			wake_dev[i] = NULL;
		}
		if (gpios[i] >= 0) {
			gpio_free(gpios[i]);
			gpios[i] = -1;
		}
	}
}

static int __init vbus_cutoff_init(void)
{
	const int cfg[VB_MAX_PORTS] = { port0_gpio, port1_gpio };
	int i;
	int ret;

	if (off_level != 0 && off_level != 1)
		return -EINVAL;
	for (i = 0; i < VB_MAX_PORTS; i++) {
		gpios[i] = cfg[i];
		if (gpios[i] < 0)
			continue;
		ret = gpio_request(gpios[i], "denali-vbus-cutoff");
		if (ret) {
			pr_err("vbus-cutoff: %s gpio %d request failed %pe\n",
			       port_names[i], gpios[i], ERR_PTR(ret));
			put_ports();
			return ret;
		}
		ret = gpio_direction_output(gpios[i], gpio_get_value(gpios[i]));
		if (ret) {
			pr_err("vbus-cutoff: %s gpio %d direction failed %pe\n",
			       port_names[i], gpios[i], ERR_PTR(ret));
			put_ports();
			return ret;
		}
	}
	for (i = 0; i < VB_MAX_PORTS; i++) {
		wake_dev[i] = bus_find_device_by_name(&platform_bus_type, NULL,
						      wake_names[i]);
		if (!wake_dev[i]) {
			pr_warn("vbus-cutoff: %s not found\n", wake_names[i]);
			continue;
		}
		wake_saved[i] = read_wakeup_state(wake_paths[i]);
		if (wake_saved[i] < 0) {
			pr_warn("vbus-cutoff: %s state unreadable %pe\n",
				wake_names[i], ERR_PTR(wake_saved[i]));
			wake_saved[i] = 0;
		}
	}
	ret = register_pm_notifier(&vbus_cutoff_nb);
	if (ret) {
		pr_err("vbus-cutoff: notifier register failed %pe\n",
		       ERR_PTR(ret));
		put_ports();
		return ret;
	}
	pr_info("vbus-cutoff: loaded (port0 gpio %d, port1 gpio %d, off %d)\n",
		port0_gpio, port1_gpio, off_level);
	return 0;
}

static void __exit vbus_cutoff_exit(void)
{
	unregister_pm_notifier(&vbus_cutoff_nb);
	restore_all();
	put_ports();
}

module_init(vbus_cutoff_init);
module_exit(vbus_cutoff_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Surface bring-up");
MODULE_DESCRIPTION("Denali USB-C VBUS suspend cutoff (evidence-gated)");
