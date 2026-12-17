/* SPDX-License-Identifier: GPL-2.0-only */
/* Userspace model: ideal tick-boundary dispatch, not elapsed-time telemetry. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define HZ 1000
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define msecs_to_jiffies(ms) (ms)
static unsigned long schedule_timeout_uninterruptible(unsigned long timeout);

struct device;
struct pwrseq_device { void *data; };
static const struct pwrseq_target_data *pwrseq_qcom_wcn_targets[1];
#define pwrseq_device_get_drvdata(p) ((p)->data)
struct qcom_pcie { unsigned long post_ticks; };
static void __qcom_pcie_perst_assert(struct qcom_pcie *pcie, bool asserted);

typedef uint32_t u32;
struct dw_pcie { struct device *dev; int max_link_speed; unsigned polls, misses; };
static bool dw_pcie_link_up(struct dw_pcie *pci)
{
	return pci->polls++ >= pci->misses;
}
#define DW_PCIE_LTSSM_DETECT_QUIET 0
#define DW_PCIE_LTSSM_DETECT_ACT 1
#define DW_PCIE_LTSSM_POLL_ACTIVE 2
#define DW_PCIE_LTSSM_POLL_COMPLIANCE 3
#define dw_pcie_get_ltssm(pci) 4
#define dw_pcie_ltssm_status_string(val) "other"
#define dw_pcie_find_capability(pci, id) 0
#define PCI_EXP_LNKSTA 0
#define dw_pcie_readw_dbi(pci, offset) ((void)(pci), (offset))
#define FIELD_GET(mask, val) (val)
static bool announced;
static void message(struct device *dev, const char *fmt, ...)
{
	(void)dev;
	if (strstr(fmt, "link up"))
		announced = true;
}
#define dev_info message
#define dev_err message
#include "timer-under-test.h"

static unsigned long now, due[16], request[16], n;
static unsigned long schedule_timeout_uninterruptible(unsigned long timeout)
{
	unsigned long expiry;
	unsigned idx = calc_wheel_index(now + timeout, now, &expiry);

	assert(n < ARRAY_SIZE(due));
	assert(idx >= LVL_OFFS(1) && idx < LVL_OFFS(2));
	assert(expiry > now + timeout && expiry <= now + timeout + 8);
	request[n] = timeout;
	due[n++] = now = expiry;
	return 0;
}

static void __qcom_pcie_perst_assert(struct qcom_pcie *pcie, bool asserted)
{
	/* Vary the tick crossing after the 100 ms wait, not a measured GPIO. */
	assert(!asserted && PERST_DELAY_US == 1000);
	now += pcie->post_ticks;
}

static unsigned long run(unsigned pre, unsigned post, bool power, unsigned misses, int speed)
{
	struct pwrseq_qcom_wcn_ctx ctx = { .pdata = &pwrseq_wcn7850_of_data };
	struct pwrseq_device seq = { .data = &ctx };
	struct qcom_pcie host = { .post_ticks = post };
	struct dw_pcie pci = { .max_link_speed = speed, .misses = misses };
	int ret;

	/* Zero is an assumed aligned prior bucket. All other controller,
	 * regulator, PHY and scheduling work before the first wait is "pre".
	 * No extra delay between consecutive sleeps except "post". */
	now = pre;
	n = 0;
	announced = false;
	if (power)
		assert(!pwrseq_qcom_wcn_pwup_delay(&seq));
	qcom_pcie_perst_deassert(&host);
	ret = dw_pcie_wait_for_link(&pci);
	if (misses == 10) {
		assert(!announced && ret == -ETIMEDOUT && n == 11u + power);
	} else {
		assert(announced && !ret && pci.polls == misses + 1);
		assert(n == 1u + power + misses + (speed > 2));
	}
	return now;
}

int main(void)
{
	assert(LVL_START(1) == 63 && LVL_START(2) == 504 && LVL_GRAN(1) == 8);
	assert(pwrseq_wcn7850_of_data.pwup_delay_ms == 100);
	assert(!pwrseq_wcn7850_of_data.gpio_enable_delay_ms);
	for (unsigned pre = 0; pre < 24; pre++) {
		unsigned first = ((pre + 100) / 8 + 1) * 8;

		for (unsigned post = 1; post <= 2; post++) {
			assert(run(pre, post, true, 1, 3) == first + 304);
			assert(request[0] == 100 && request[1] == 100 && request[2] == 90 && request[3] == 100);
			assert(due[0] == first && due[1] == first + 104 && due[2] == first + 200);
			assert((now == 416) == (pre >= 4 && pre <= 11));
			assert(run(pre, post, false, 1, 4) == first + 200);
			assert(run(pre, post, true, 0, 3) == first + 208);
			assert(run(pre, post, true, 1, 2) == first + 200);
			assert(run(pre, post, false, 2, 3) == first + 296);
			assert((now == 416) == (pre >= 12 && pre <= 19));
			(void)run(pre, post, true, 10, 3);
		}
	}
	puts("HZ=1000; 8-tick buckets; two different paths can yield 416 ticks; not a trace");
	return 0;
}
