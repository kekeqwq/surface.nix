/* SPDX-License-Identifier: GPL-2.0-only */
/* A direct root port and endpoint. Configuration space, D0 requests, link
 * training outcomes and PM sequencing are simulated, never read from PCI. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint16_t u16;
typedef uint32_t u32;
typedef int pci_power_t;
struct device;
struct dev_pm_ops { int (*resume_noirq)(struct device *); };
struct driver { const struct dev_pm_ops *pm; };
struct device { struct driver *driver; bool skip, wake; };
struct pci_cap_saved_state { struct { u32 data[4]; } cap; };
struct pci_bus { struct pci_dev *self, *devices; };
struct pci_dev {
	struct device dev;
	struct pci_bus *bus, *subordinate;
	pci_power_t current_state;
	bool skip_bus_pm, missing, enabled, pm_cap;
	unsigned pme_support;
	struct pci_cap_saved_state exp, saved;
	u16 words[64];
	u32 l1ss, ctl[4];
};
struct pci_host_bridge { struct pci_bus *bus; bool broken_l1ss_resume; };
struct dw_pcie_rp;
struct dw_pcie_host_ops {
	int (*init)(struct dw_pcie_rp *);
	void (*deinit)(struct dw_pcie_rp *);
	void (*post_init)(struct dw_pcie_rp *);
	void (*pme_turn_off)(struct dw_pcie_rp *);
};
struct dw_pcie_rp {
	struct pci_host_bridge *bridge;
	struct dw_pcie_host_ops *ops;
	bool suspend_poweroff, skip_l23_ready, skip_pwrctrl_off;
};
struct dw_pcie { struct dw_pcie_rp pp; bool suspended; };
struct qcom_pcie;
struct ops {
	void (*host_post_init)(struct qcom_pcie *);
	void (*deinit)(struct qcom_pcie *);
};
struct config { struct ops *ops; };
struct qcom_pcie { struct dw_pcie *pci; struct config *cfg; };

static struct qcom_pcie host;
static int init_error, start_error, link_error, stopped, deinit, walks, requests, enables, premature;
static int powered, pme, writes, fixing, parent_actions;
static bool no_platform, inject, link_up, timeout;
static int sent, warnings, reset, off, phy_off;
#define BIT(n) (1U << (n))
#define device_may_wakeup(device) ((device)->wake)
#define pci_is_enabled(pdev) ((pdev)->enabled)
#define pm_suspend_via_firmware() false
#define pci_find_host_bridge(bus) (host.pci->pp.bridge)
#define dw_pcie_link_up(pci) link_up
#define dw_pcie_pme_turn_off(pci) (-EIO)
#define read_poll_timeout(fn, val, cond, delay, limit, first, pci) \
	(assert(sent == 1 && (limit) == 10000), \
	 (val) = timeout ? DW_PCIE_LTSSM_L0 : DW_PCIE_LTSSM_L2_IDLE, (cond) ? 0 : -ETIMEDOUT)
#define dev_warn(dev, fmt, val) (assert((val) == 0x11), warnings++)
#define udelay(us) assert((us) == 1)
#define mdelay(ms) assert(false)
#define qcom_pcie_perst_assert(pcie) (assert(stopped == 1), reset++)
#define pci_pwrctrl_power_off_devices(dev) (assert(reset == 1 && !phy_off), off++)
#define qcom_pcie_phy_power_off(pcie) (assert(reset == 1), phy_off++)
static void send_pme(struct dw_pcie_rp *pp) { sent++; }
static void shutdown_host(struct qcom_pcie *pcie) { assert(phy_off == 1); deinit++; }
#define to_qcom_pcie(controller) (assert(host.pci == (controller)), &host)
#define to_dw_pcie_from_pp(pp) ((struct dw_pcie *)(pp))
#define dev_err(...) ((void)0)
#define pci_err(...) ((void)0)
#define dw_pcie_setup_rc(pp) ((void)(pp))
#define dw_pcie_start_link(pci) start_error
#define dw_pcie_wait_for_link(pci) link_error
#define dw_pcie_stop_link(pci) (stopped++)
static int init(struct dw_pcie_rp *pp) { return init_error; }
static void release(struct dw_pcie_rp *pp) { deinit++; }
#define list_for_each_entry(dev, head, member) for (dev = *(head); dev; dev = NULL)
#define down_read(sem) (walks++)
#define up_read(sem) ((void)0)
#define PCI_D0 0
#define PCI_D3hot 3
#define PCI_D3cold 4
#define PCIE_LINK_STATE_ALL 0xff
static int pci_set_power_state_locked(struct pci_dev *dev, int state)
{
	assert(state == PCI_D0);
	requests++;
	/* Inject an inaccessible endpoint before ordinary PCI resume. The
	 * driver's walk ignores this errno. This is NOT an observed fault. */
	if (host.pci->suspended && dev->bus->self) {
		premature++;
		if (inject) {
			dev->current_state = PCI_D3cold;
			return -EIO;
		}
	}
	dev->current_state = PCI_D0;
	return 0;
}
static int pci_enable_link_state_locked(struct pci_dev *dev, int state)
{
	assert(requests == enables + 1 && state == PCIE_LINK_STATE_ALL);
	enables++;
	return 0;
}

#define to_pci_dev(dev) ((struct pci_dev *)(dev))
#define pci_is_pcie(dev) true
#define pcie_downstream_port(dev) ((dev)->subordinate != NULL)
#define pci_find_saved_ext_cap(dev, capid) ((dev)->missing ? NULL : &(dev)->saved)
#define pci_find_saved_cap(dev, capid) (&(dev)->exp)
#define pcie_capability_read_word(dev, reg, ptr) (*(ptr) = (dev)->words[reg])
#define pcie_capability_write_word(dev, reg, val) ((dev)->words[reg] = (val))
#define FIELD_GET(mask, value) ((value) & (mask)) /* ASPMC starts at bit zero */
#define ctl_at(dev, reg) ((dev)->ctl[((reg) - (dev)->l1ss) / 4])
#define pci_read_config_dword(dev, reg, ptr) (*(ptr) = ctl_at(dev, reg))
#define pci_write_config_dword(dev, reg, val) (writes++, ctl_at(dev, reg) = (val))
#define pci_clear_and_set_config_dword(dev, reg, clear, set) \
	pci_write_config_dword(dev, reg, (ctl_at(dev, reg) & ~(clear)) | (set))
#define pci_save_ltr_state(dev) ((void)0)
#define pci_restore_ltr_state(dev) ((void)0)
#define pci_bridge_reconfigure_ltr(dev) ((void)0)
#define pci_pm_power_up_and_verify_state(dev) (powered++, (dev)->current_state = PCI_D0)
#define pci_restore_state(dev) pci_restore_pcie_state(dev)
#define pci_pme_restore(dev) (pme++)
#define dev_pm_skip_resume(dev) ((dev)->skip)
#define pm_suspend_no_platform() no_platform
#define pci_fixup_device(stage, dev) (fixing++)
#define pcie_pme_root_status_cleanup(dev) ((void)0)
#define pci_pm_bridge_power_up_actions(dev) (parent_actions++)
#define pci_has_legacy_pm_support(dev) false
#include "aspm-under-test.h"

/* Enumerate inputs at the *host's* noirq callback, not physical rail
 * levels. A bound driver OR positive enable count makes a device relevant. */
static bool prepare(struct pci_dev *dev, unsigned state, bool *preserve)
{
	static struct driver driver;
	static const pci_power_t levels[] = { PCI_D0, PCI_D3hot, PCI_D3cold };
	dev->dev.driver = state & 1 ? &driver : NULL;
	dev->enabled = state & 2;
	dev->dev.wake = state & 4;
	dev->pm_cap = state & 8;
	dev->pme_support = state & 16 ? BIT(PCI_D3cold) : BIT(PCI_D3hot);
	dev->current_state = levels[state >> 5];
	if (!(state & 3))
		return true;
	if (state & 4)
		*preserve = true;
	return (state >> 5) == 1 && (!(state & 4) || (state & 24) == 24);
}

static void suspend_case(unsigned root_state, unsigned ep_state, bool up)
{
	struct pci_dev port = {}, ep = {};
	struct pci_bus root = { .devices = &port }, bus = { .self = &port, .devices = &ep };
	struct pci_host_bridge bridge = { .bus = &root };
	struct dw_pcie_host_ops ops = { .deinit = qcom_pcie_host_deinit, .pme_turn_off = send_pme };
	struct dw_pcie dw = { .pp = { .bridge = &bridge, .ops = &ops } };
	struct ops chip = { .deinit = shutdown_host };
	struct config cfg = { &chip };
	bool preserve = false;

	port.bus = &root;
	port.subordinate = ep.bus = &bus;
	bool root_ok = prepare(&port, root_state, &preserve);
	bool ep_ok = prepare(&ep, ep_state, &preserve);
	bool allowed = root_ok && ep_ok;
	host = (struct qcom_pcie){ &dw, &cfg };
	link_up = up;
	walks = sent = warnings = stopped = reset = off = phy_off = deinit = 0;
	assert(!dw_pcie_suspend_noirq(&dw));
	assert(walks == up && sent == (up && allowed));
	assert(warnings == (up && allowed && timeout));
	assert(dw.suspended == (!up || allowed) && stopped == dw.suspended);
	assert(reset == stopped && phy_off == stopped && deinit == stopped);
	assert(dw.pp.skip_pwrctrl_off == (up && allowed && preserve));
	assert(off == (!up || (allowed && !preserve)));
	host = (struct qcom_pcie){0};
}

static void scenario(int missing, unsigned l1, unsigned l12)
{
	struct pci_dev port = { .l1ss = 0x180, .missing = missing == 1 };
	struct pci_dev ep = { .l1ss = 0x260, .missing = missing == 2 };
	struct pci_bus root = { .devices = &port }, bus = { .self = &port, .devices = &ep };
	struct pci_host_bridge bridge = { .bus = &root };
	struct dw_pcie_host_ops ops = { .init = init, .deinit = release, .post_init = qcom_pcie_host_post_init };
	struct dw_pcie dw = { .pp = { .bridge = &bridge, .ops = &ops } };
	struct ops chip = { .host_post_init = qcom_pcie_host_post_init_2_7_0 };
	struct config cfg = { &chip };

	port.bus = &root;
	port.subordinate = ep.bus = &bus;
	host = (struct qcom_pcie){ &dw, &cfg };
	walks = requests = enables = premature = 0;
	init_error = start_error = link_error = stopped = deinit = 0;
	powered = pme = writes = fixing = parent_actions = 0;
	no_platform = false;
	/* Cold post-init after enumeration still walks both devices and
	 * disallows assuming retained NVMe context in either variant. */
	assert(pci_suspend_retains_context(&ep));
	ops.post_init(&dw.pp);
	assert(!pci_suspend_retains_context(&ep));
	assert(bridge.broken_l1ss_resume && walks == 1 && requests == 2 && enables == 2 && !premature);
	assert(!dw_pcie_resume_noirq(&dw) && walks == 1);
	port.words[PCI_EXP_LNKCTL] = 0x40 | l1;
	ep.words[PCI_EXP_LNKCTL] = 0x100 | l1;
	port.ctl[2] = 0x12340000 | l12;
	ep.ctl[2] = 0x43210000 | l12;
	port.ctl[3] = 8;
	ep.ctl[3] = 12;
	assert(!pci_save_pcie_state(&port) && !pci_save_pcie_state(&ep));
	memset(port.ctl, 0, sizeof(port.ctl));
	memset(ep.ctl, 0, sizeof(ep.ctl));
	port.words[PCI_EXP_LNKCTL] = ep.words[PCI_EXP_LNKCTL] = 0;
	port.current_state = ep.current_state = PCI_D3hot;
	bridge.broken_l1ss_resume = false;
	dw.suspended = true;
	assert(!dw_pcie_resume_noirq(&dw) && !dw.suspended);
	assert(bridge.broken_l1ss_resume && walks == 2 - SKIP_WALK);
	assert(requests == 2 * walks && enables == requests && premature == !SKIP_WALK);
	assert(!powered && !pme && !writes && !fixing);
	assert(!pci_suspend_retains_context(&ep));
	assert(port.current_state == (SKIP_WALK ? PCI_D3hot : PCI_D0));
	assert(ep.current_state == (SKIP_WALK ? PCI_D3hot : (inject ? PCI_D3cold : PCI_D0)));
	/* The subsequent PCI noirq phase restores both halves of L1SS from
	 * the endpoint. If either save buffer is absent, it cannot do so. */
	assert(!pci_pm_resume_noirq(&port.dev));
	assert(!writes && port.words[PCI_EXP_LNKCTL] == (0x40 | l1));
	assert(!pci_pm_resume_noirq(&ep.dev));
	assert(powered == 2 && pme == 2 && fixing == 2 && parent_actions == (!SKIP_WALK && inject));
	assert(port.words[PCI_EXP_LNKCTL] == (0x40 | l1) && ep.words[PCI_EXP_LNKCTL] == (0x100 | l1));
	assert(writes == (missing ? 0 : (l12 ? 8 : 6)));
	assert(port.ctl[2] == (missing ? 0 : (0x12340000 | l12)) && port.ctl[3] == (missing ? 0 : 8));
	assert(ep.ctl[2] == (missing ? 0 : (0x43210000 | l12)) && ep.ctl[3] == (missing ? 0 : 12));
	ep.dev.skip = true;
	assert(!pci_pm_resume_noirq(&ep.dev) && powered == 2 && fixing == 2);
	ep.dev.skip = false;
	ep.skip_bus_pm = no_platform = true;
	assert(!pci_pm_resume_noirq(&ep.dev) && powered == 2 && fixing == 3);

	walks = requests = enables = premature = 0;
	dw.suspended = true;
	init_error = -EINVAL;
	assert(dw_pcie_resume_noirq(&dw) == -EINVAL && dw.suspended && !deinit);
	init_error = 0;
	start_error = -EIO;
	assert(dw_pcie_resume_noirq(&dw) == -EIO && dw.suspended && deinit == 1 && !stopped);
	start_error = 0;
	link_error = -ETIMEDOUT;
	assert(dw_pcie_resume_noirq(&dw) == -ETIMEDOUT && dw.suspended && stopped == 1 && deinit == 2);
	assert(!walks && !requests);
	/* On this rc4 path the other two link errors are not fatal. */
	link_error = -ENODEV;
	assert(!dw_pcie_resume_noirq(&dw) && !dw.suspended);
	dw.suspended = true;
	link_error = -EIO;
	assert(!dw_pcie_resume_noirq(&dw) && !dw.suspended);
	assert(walks == 2 * !SKIP_WALK && enables == 2 * walks && premature == walks);
	link_error = walks = 0;
	dw.suspended = true;
	chip.host_post_init = NULL;
	assert(!dw_pcie_resume_noirq(&dw) && !dw.suspended && !walks);
	dw.suspended = true;
	ops.post_init = NULL;
	assert(!dw_pcie_resume_noirq(&dw) && !dw.suspended && !walks);
	host = (struct qcom_pcie){0};
}

int main(void)
{
	for (unsigned i = 0; i < 2; i++) {
		timeout = i;
		for (unsigned port = 0; port < 96; port++)
			for (unsigned ep = 0; ep < 96; ep++)
				suspend_case(port, ep, true);
		inject = i;
		for (int missing = 0; missing < 3; missing++)
			for (unsigned l1 = 0; l1 <= PCI_EXP_LNKCTL_ASPMC; l1++)
				for (unsigned bits = 0; bits < 4; bits++)
					scenario(missing, l1, (bits & 1) | ((bits & 2) << 1));
	}
	suspend_case(63, 63, false); /* Link down bypasses the D3cold and PME walk. */
	printf("ASPM: skip_walk=%d; 18432 link-up suspend cases + link down; 48 restore patterns x 2 D0 outcomes\n",
	       SKIP_WALK);
	return 0;
}
