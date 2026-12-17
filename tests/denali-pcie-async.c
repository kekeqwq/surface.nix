/* SPDX-License-Identifier: GPL-2.0-only */
/* A reduced graph, not a PM transition. Log waits and enqueues; no scheduling,
 * locking, firmware, hardware or timing is emulated. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef void (*async_func_t)(void);
struct node { struct device *next; };
struct device {
	const char *of_node;
	struct device *parent, *children[3];
	struct device_link *suppliers, *consumers;
	struct { struct node suppliers; } links;
	struct {
		struct node entry;
		bool is_prepared, async_suspend, no_pm, in_dpm_list, work_in_progress;
		unsigned int completion;
	} power;
	int refs;
};
struct device_link {
	struct device *supplier, *consumer;
	int status;
	u32 flags;
};
struct pci_bus {
	int domain;
	struct pci_host_bridge *bridge;
};
struct pci_host_bridge { struct pci_bus *bus; };
struct pci_dev {
	struct device dev;
	struct pci_bus *bus;
	int vendor, device, class;
};

static struct pci_dev *enumerated;
static const char *machine;
static int lookups, puts_done, dpm_list_mtx, async_wip_mtx;
static bool pm_async_enabled, tracing, capacity;
static unsigned int queued, waited;

#define PCI_DEVFN(s, f) (((s) << 3) | (f))
#define pci_domain_nr(bus) ((bus)->domain)
#define pci_find_host_bridge(bus) ((bus)->bridge)
#define of_machine_is_compatible(s) (!strcmp(machine, s))
#define of_device_is_compatible(node, s) ((node) && !strcmp(node, s))
static struct pci_dev *pci_get_domain_bus_and_slot(int domain, int bus, int devfn)
{
	assert(domain == 4 && bus == 1 && devfn == 0);
	lookups++;
	if (enumerated)
		enumerated->dev.refs++;
	return enumerated;
}
static void pci_dev_put(struct pci_dev *ep)
{
	assert(ep == enumerated && --ep->dev.refs == 0);
	puts_done++;
}

#define BIT(n) (1U << (n))
#define READ_ONCE(x) (x)
#define DL_STATE_DORMANT 1
#define pm_trace_is_enabled() tracing
/* guard(mutex)(&lock); is just an unused lock address in the fixture. */
#define guard(name) (void)
#define mutex_lock(m) ((void)(m))
#define mutex_unlock(m) ((void)(m))
#define device_links_read_lock() 0
#define device_links_read_unlock(idx) ((void)(idx))
#define dev_for_each_link_to_supplier(l, d) for (l = (d)->suppliers; l && l->supplier; ++l)
#define dev_for_each_link_to_consumer(l, d) for (l = (d)->consumers; l && l->consumer; ++l)
static void device_for_each_child(struct device *dev, void *arg, int (*fn)(struct device *, void *))
{
	for (int i = 0; dev->children[i]; ++i)
		assert(fn(dev->children[i], arg) == 0);
}
static struct device *get_device(struct device *dev) { if (dev) dev->refs++; return dev; }
static void put_device(struct device *dev) { if (dev) assert(--dev->refs >= 0); }
static void wait_for_completion(unsigned int *done) { waited |= *done; }
static bool async_schedule_dev_nocall(async_func_t fn, struct device *dev)
{
	(void)fn;
	if (capacity)
		queued |= dev->power.completion;
	return capacity;
}

/* Only consumption of the source list matters. No lock or interrupt
 * behavior, tracing or time is simulated. */
typedef struct { int event; } pm_message_t;
typedef int ktime_t;
static int async_error;
static pm_message_t pm_transition;
static struct node dpm_noirq_list;
static unsigned int done;
#define ktime_get() 0
#define trace_suspend_resume(tag, event, start) ((void)(event))
#define dpm_show_time(start, state, err, name) ((void)(start))
#define dpm_save_failed_step(phase) assert(false)
#define lockdep_assert_held(m) ((void)(m))
#define reinit_completion(id) (done &= ~*(id))
#define list_empty(list) (!(list)->next)
#define list_for_each_entry(d, list, member) for (d = (list)->next; d; d = d->member.next)
#define to_device(node) (node)
#define list_move_tail(entry, target) (dpm_noirq_list.next = (entry)->next)
static void async_resume_noirq(void) {}
static void device_resume_noirq(struct device *dev, pm_message_t state, bool async);
static void async_synchronize_full(void);

#include "dpm-under-test.h"

static void gate(void)
{
	/* Cross product of board, controller, domain, enumeration, host identity,
	 * vendor, device, class, endpoint DT and transition-already-prepared. */
	for (int bad = 0; bad < 1024; ++bad) {
		struct device host = { .of_node = bad & 2 ? NULL : "qcom,pcie-x1e80100" };
		struct pci_bus root = { .domain = bad & 4 ? 6 : 4 };
		struct pci_host_bridge bridge = { .bus = &root };
		struct pci_bus bus = { .bridge = bad & 16 ? NULL : &bridge };
		struct pci_dev ep = {
			.bus = &bus, .vendor = bad & 32 ? 0 : 0x17cb,
			.device = bad & 64 ? 0 : 0x1107,
			.class = bad & 128 ? 0x010802 : 0x028000,
			.dev.of_node = bad & 256 ? NULL : "pci17cb,1107",
		};
		machine = bad & 1 ? "microsoft,denali" : "microsoft,denali-oled";
		enumerated = bad & 8 ? NULL : &ep;
		host.power.is_prepared = bad & 512;
		lookups = puts_done = 0;
		qcom_pcie_denali_wlan_async(&host, &bridge);
		assert(host.power.async_suspend == !bad);
		assert(lookups == !(bad & 7) && puts_done == !(bad & 15));
		assert(!ep.dev.refs && !ep.dev.power.async_suspend);
	}
}

enum { SOC = 1, WLAN = 2, NVME = 4, PCI = 8, PWR = 16, PMU = 32, GCC = 64, PHY = 128 };
#define DEV(id) { .power = { .completion = id, .in_dpm_list = true } }

static void ordering(void)
{
	struct device soc = DEV(SOC), wlan = DEV(WLAN), nvme = DEV(NVME);
	struct device pci = DEV(PCI), pwr = DEV(PWR), pmu = DEV(PMU), gcc = DEV(GCC), phy = DEV(PHY);
	/* Keep these synthetic links separate from the observed active PMU
	 * supplier of the pwrctrl platform child. */
	struct device_link hw[] = {
		{ &gcc, &wlan, 2, DL_FLAG_MANAGED }, { &phy, &wlan, 0, DL_FLAG_STATELESS },
		{ &pmu, &wlan, 2, DL_FLAG_INFERRED | DL_FLAG_SYNC_STATE_ONLY },
		{ &nvme, &wlan, DL_STATE_DORMANT, 0 }, { 0 }
	};
	struct device_link seq[] = { { &pmu, &pwr, 2, DL_FLAG_MANAGED }, { 0 } };

	wlan.parent = nvme.parent = &soc;
	soc.children[0] = &nvme;
	soc.children[1] = &wlan;
	wlan.suppliers = hw;
	pci.parent = pwr.parent = &wlan;
	wlan.children[0] = &pci;
	wlan.children[1] = &pwr;
	pwr.suppliers = pmu.consumers = seq;
	device_enable_async_suspend(&pci); /* existing PCI host bridge flag */
	pm_async_enabled = true;
	capacity = true;
	dpm_async_resume_subordinate(&soc, NULL);
	assert(!queued && !is_async(&wlan));
	dpm_wait_for_subordinate(&wlan, false);
	assert(waited == PCI);

	device_enable_async_suspend(&wlan);
	pm_async_enabled = false;
	assert(!is_async(&wlan));
	pm_async_enabled = tracing = true;
	assert(!is_async(&wlan));
	tracing = capacity = false;
	dpm_async_resume_subordinate(&soc, NULL);
	assert(!queued && !wlan.refs && !wlan.power.work_in_progress);
	/* At list traversal, schedule failure is a synchronous fallback,
	 * not a host completion. The caller runs device_resume_noirq(). */
	assert(!dpm_async_fn(&wlan, NULL) && !wlan.refs);
	assert(wlan.power.work_in_progress);
	wlan.power.work_in_progress = false;

	capacity = true;
	dpm_async_resume_subordinate(&soc, NULL);
	dpm_async_resume_subordinate(&soc, NULL);
	assert(dpm_async_fn(&wlan, NULL));
	assert(queued == WLAN && wlan.refs == 1 && !nvme.refs);
	waited = 0;
	assert(dpm_wait_for_superior(&wlan, true));
	/* Real PMU dependency belongs to the child. No inherited wait, even
	 * if an extra sync-state-only link to the same supplier is modeled. */
	assert(waited == (SOC | GCC | PHY));
	waited = 0;
	/* The synchronous child waits for its async host but doesn't issue
	 * a completion wait for a synchronous supplier (normal list order). */
	assert(dpm_wait_for_superior(&pwr, false));
	assert(waited == WLAN);
	waited = 0;
	assert(dpm_wait_for_superior(&pwr, true)); /* hypothetical async child */
	assert(waited == (WLAN | PMU));
	waited = 0;
	phy.power.no_pm = true;
	assert(dpm_wait_for_superior(&wlan, true));
	assert(waited == (SOC | GCC));
	wlan.power.in_dpm_list = false;
	assert(!dpm_wait_for_superior(&wlan, true));
	wlan.power.in_dpm_list = true;
	put_device(&wlan);
	wlan.power.work_in_progress = false;
	queued = waited = 0;
	dpm_async_suspend_superior(&pci, NULL);
	assert(queued == WLAN && wlan.refs == 1);
	dpm_wait_for_subordinate(&wlan, true);
	assert(waited == (PCI | PWR));
	put_device(&wlan);
	waited = 0;
	dpm_wait_for_subordinate(&pmu, true);
	assert(waited == PWR);
	assert(!nvme.power.async_suspend && !wlan.refs && !soc.refs);
}

/* Use rc4's noirq list walk. At each boundary ask whether a queued
 * WLAN host could pass all direct waits with the completions so far.
 * An ideal worker finishes immediately once eligible. This is not a
 * prediction of the workqueue's actual progress or elapsed latency. */
enum { QMP = 256, ICC = 512, REG = 1024 };
static struct device *radio;
static unsigned int before_nvme, before_radio, pending_at_nvme;

static unsigned int deps(struct device *dev, bool async)
{
	waited = 0;
	assert(dpm_wait_for_superior(dev, async));
	return waited;
}

static void advance(void)
{
	if ((queued & WLAN) && !(done & WLAN) && !(deps(radio, true) & ~done)) {
		before_radio = done;
		done |= WLAN;
		put_device(radio);
	}
}

static void device_resume_noirq(struct device *dev, pm_message_t state, bool async)
{
	unsigned int id = dev->power.completion;

	assert(state.event == 16 && !async);
	assert(!(done & id));
	advance();
	assert(!(deps(dev, false) & ~done));
	if (id == NVME) {
		before_nvme = done;
		pending_at_nvme = (queued & WLAN) ? deps(radio, true) & ~done : 0;
	}
	if (id == WLAN)
		before_radio = done;
	done |= id;
	dpm_async_resume_subordinate(dev, async_resume_noirq);
}

static void async_synchronize_full(void)
{
	advance();
	assert(!(queued & ~done));
}

static void traversal(bool phy_first, bool opt_in, bool space, bool pmu_barrier)
{
	struct device reg = DEV(REG), soc = DEV(SOC), gcc = DEV(GCC), icc = DEV(ICC);
	struct device qmp = DEV(QMP), phy = DEV(PHY), nvme = DEV(NVME);
	struct device wlan = DEV(WLAN), pmu = DEV(PMU), pwr = DEV(PWR);
	struct device_link supplies[] = {
		{ &gcc, &wlan, 2, DL_FLAG_MANAGED }, { &icc, &wlan, 2, DL_FLAG_MANAGED },
		{ &reg, &wlan, 0, DL_FLAG_STATELESS }, { &phy, &wlan, 0, DL_FLAG_STATELESS },
		{ &pmu, &wlan, 2, DL_FLAG_MANAGED }, { 0 }
	};
	struct device_link seq[] = { { &pmu, &pwr, 2, DL_FLAG_MANAGED }, { 0 } };
	/* Collapse the earlier interconnect suppliers into ICC. The QMP
	 * platform device is not the PHY class supplier. Prepare order in
	 * archive A vs B; only B also puts the PMU before the WLAN host. */
	struct device *list[] = {
		&reg, &soc, &gcc, &icc,
		phy_first ? &qmp : &nvme, phy_first ? &phy : &qmp, phy_first ? &nvme : &phy,
		phy_first ? &pmu : &wlan, phy_first ? &wlan : &pmu, &pwr, NULL,
	};

	assert(!pmu_barrier || phy_first);
	if (!pmu_barrier)
		supplies[4].supplier = NULL; /* actual link belongs to pwr */
	wlan.suppliers = supplies;
	wlan.links.suppliers.next = &gcc;
	pwr.suppliers = seq;
	pwr.links.suppliers.next = &pmu;
	radio = &wlan;
	soc.children[0] = &nvme;
	soc.children[1] = &wlan;
	wlan.parent = nvme.parent = gcc.parent = qmp.parent = &soc;
	phy.parent = &qmp;
	pwr.parent = &wlan;
	wlan.children[0] = &pwr;
	if (opt_in)
		device_enable_async_suspend(&wlan);
	pm_async_enabled = true;
	capacity = space;
	queued = done = before_nvme = before_radio = pending_at_nvme = 0;
	dpm_noirq_list.next = list[0];
	for (int i = 0; list[i]; i++) {
		list[i]->power.entry.next = list[i + 1];
		list[i]->power.work_in_progress = true; /* previous phase */
		done |= list[i]->power.completion;
	}
	dpm_noirq_resume_devices((pm_message_t){ .event = 16 });
	bool early = opt_in && space && phy_first && !pmu_barrier;
	assert(queued == (opt_in && space ? WLAN : 0));
	assert(!!(before_nvme & WLAN) == early);
	assert(!!(before_radio & NVME) == !early);
	assert(pending_at_nvme == (opt_in && space ? (phy_first ? (pmu_barrier ? PMU : 0) : PHY) : 0));
	assert((before_radio & (GCC | ICC | REG | SOC | PHY | QMP)) == (GCC | ICC | REG | SOC | PHY | QMP));
	assert(!!(before_radio & PMU) == (phy_first && !early));
	for (int i = 0; list[i]; i++)
		assert((done & list[i]->power.completion) && !list[i]->refs);
	radio = NULL;
}

int main(void)
{
	gate();
	ordering();
	for (int i = 0; i < 8; ++i)
		traversal(i & 1, i & 2, i & 4, false);
	traversal(true, true, true, true); /* hypothetical direct PMU wait */
	puts("1024 probe cases; WLAN-only selection; async queues and direct waits; no inherited PMU wait");
	puts("noirq walk: two PHY placements, queue fallback and a synthetic PMU barrier");
	return 0;
}
