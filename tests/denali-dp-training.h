/* Replay the order of DP and PHY votes during one old ACWake transition.
 * Use rc4 link training instead of the whole-attempt stub during restore.
 * The DPM schedule, active-device fast path, sink, hardware and delays are
 * modeled: no DPCD bytes or AUX results can be recovered from RPM events. */
#undef phy_pm_runtime_get_sync
#undef phy_pm_runtime_put
#undef drm_dp_dpcd_read_byte
#undef drm_dp_link_rate_to_bw_code
#undef drm_dp_clock_recovery_ok
#undef msm_dp_link_reset_phy_params_vx_px
#undef msm_dp_ctrl_setup_main_link
#undef msm_dp_ctrl_clear_training_pattern
#define pm_runtime_enabled(d) (!(d)->disabled)
#define WARN_ON(c) assert(!(c))
#define READ_ONCE(v) (v)
#define fallthrough __attribute__((fallthrough))
#define USEC_PER_MSEC 1000
#define drm_dp_mst_dpcd_read(...) (assert(false), -EIO)
#define drm_dp_mst_dpcd_write(...) (assert(false), -EIO)
#define drm_dp_dump_access(...) ((void)0)
#define drm_dbg_kms(...) ((void)0)
#undef drm_dbg_dp
#define drm_dbg_dp(d, ...) ((void)(d), debug(__VA_ARGS__))
#define DRM_ERROR_RATELIMITED(...) ((void)0)
#define msm_dp_ctrl_mainlink_enable(c) assert((c)->link_clks_on)
#define msm_dp_ctrl_config_ctrl_link(...) ((void)0)
#define msm_dp_ctrl_config_ctrl_streams(...) ((void)0)
#define msm_dp_ctrl_set_pattern_state_bit(c, bit) (assert((c)->link_clks_on && (bit) >= 1 && (bit) <= 4), 0)
static void fsleep(unsigned long);
#include "training-kernel.h"

static struct {
	char order[192];
	int pos, pass, count, probes, reads, writes, patterns[2], status[2];
	int cr[2], eq[2], result[2], end[2], delay[80];
	bool defer_once;
} train;

/* Preserve order, flags and post-change usage_count, not just the histogram.
 * G/g = DP gets (8/9), p/D/d = synchronous DP puts (8/7) or async put (7).
 * P/x = PHY get (2) and async put (1). Gets in this window return active. */
static void note_vote(struct device *dev, int flags, bool get)
{
	int n = dev->power.usage_count;
	char event;

	assert(!dev->disabled && !dev->suspended);
	if (dev == &dp_phy.dev) {
		assert(n == 1 + get && flags == (get ? 4 : 5));
		event = get ? 'P' : 'x';
	} else {
		assert(dev == &pdev.dev);
		if (get) {
			assert(flags == 4 && (n == 8 || n == 9));
			event = n == 8 ? 'G' : 'g';
		} else {
			assert((flags == 4 && (n == 7 || n == 8)) || (flags == 5 && n == 7));
			event = flags == 5 ? 'd' : n == 7 ? 'D' : 'p';
		}
	}
	assert(train.pos + 1 < (int)sizeof(train.order));
	train.order[train.pos++] = event;
}

static void track_phy_vote(struct phy *phy, bool get)
{
	if (!ordered || phy != &dp_phy)
		return;
	if (get)
		assert(phy_pm_runtime_get_sync(phy) == 1);
	else
		phy_pm_runtime_put(phy);
	assert(phy->dev.power.usage_count == phy->votes + 1); /* DPM prepare */
}

static int setup_link(struct msm_dp_ctrl_private *c, struct msm_dp_panel *p, int *step)
{
	++trains;
	if (!ordered) {
		if (!train_error && !(fault == RETRAIN && trains == 2))
			return 0;
		*step = DP_TRAINING_1;
		return -EIO;
	}
	int i = train.pass++;
	assert(i < 2);
	train.result[i] = msm_dp_ctrl_setup_main_link(c, p, step);
	train.end[i] = train.count;
	return train.result[i];
}

static void clear_pattern(struct msm_dp_ctrl_private *c, struct msm_dp_panel *p, enum drm_dp_phy target)
{
	if (ordered)
		msm_dp_ctrl_clear_training_pattern(c, p, target);
}

static void fsleep(unsigned long us)
{
	assert(ordered && us && !hw.votes[PIXEL] && !train.delay[train.count]);
	train.delay[train.count] = us;
}

/* Two synthetic lanes. A repeater always passes its first status check.
 * The receiver independently reaches CR and EQ on the requested attempts.
 * Keep the discarded one-byte pre-read distinct from a real status read. */
static ssize_t msm_dp_aux_cmd_fifo_tx(struct msm_dp_aux_private *a, struct drm_dp_aux_msg *msg)
{
	assert(a->mutex && a->cmd_busy);
	if (!ordered)
		return msg->size;
	assert(a->native && a->msm_dp_aux.hw_mutex && refs == 9 && dp_phy.power_count == 1);
	train.count++;
	assert(hw.votes[LINK] && !hw.votes[PIXEL] && train.count < (int)(sizeof(train.delay) / sizeof(int)));
	unsigned reg = msg->address;
	u8 *bytes = msg->buffer;
	bool rpt = reg >= DP_TRAINING_PATTERN_SET_PHY_REPEATER1;
	int pass = train.pass - 1;
	assert(pass == 0 || pass == 1);
	a->aux_error_num = DP_AUX_ERR_NONE;
	if (train.defer_once && train.count == 1) {
		assert(!a->read && reg == DP_LANE_COUNT_SET);
		a->aux_error_num = DP_AUX_ERR_DEFER;
		return msg->size;
	}
	if (!a->read) {
		train.writes++;
		if (reg == DP_TRAINING_PATTERN_SET || reg == DP_TRAINING_PATTERN_SET_PHY_REPEATER1) {
			assert(msg->size == 1);
			train.patterns[rpt] = *bytes & DP_TRAINING_PATTERN_MASK_1_4;
			train.status[rpt] = 0;
		} else {
			assert(reg == DP_LANE_COUNT_SET || reg == DP_LINK_BW_SET || reg == DP_DOWNSPREAD_CTRL ||
			       reg == DP_TRAINING_LANE0_SET || reg == DP_TRAINING_LANE0_SET_PHY_REPEATER1);
		}
		return msg->size;
	}
	memset(bytes, 0, msg->size);
	if (reg == DP_TRAINING_PATTERN_SET) {
		assert(msg->size == 1);
		train.probes++;
	} else if (reg == DP_TRAINING_AUX_RD_INTERVAL_PHY_REPEATER1) {
		assert(msg->size == 1);
		train.reads++; /* zero selects the 400 us EQ delay */
	} else {
		assert(reg == (rpt ? DP_LANE0_1_STATUS_PHY_REPEATER1 : DP_LANE0_1_STATUS));
		assert(msg->size == (size_t)(DP_LINK_STATUS_SIZE - rpt));
		assert(train.patterns[rpt]);
		train.reads++;
		bool cr = train.patterns[rpt] == DP_TRAINING_PATTERN_1;
		int threshold = rpt ? 1 : cr ? train.cr[pass] : train.eq[pass];
		bool ready = ++train.status[rpt] >= threshold;
		if (!cr || ready)
			bytes[0] = DP_LANE_CR_DONE * 0x11;
		if (!cr && ready) {
			bytes[0] = DP_CHANNEL_EQ_BITS * 0x11;
			bytes[2] = DP_INTERLANE_ALIGN_DONE;
		}
	}
	return msg->size;
}

enum receiver { TIMING, DIRECT, DIRECT_SLOW, REV14, NO_PROBE, DEFER_ONCE, FAIL_SECOND_EQ };

static void restore(enum receiver test, int usb, bool independent, int first_cr, int second_cr)
{
	setup(true, false);
	usb_owners(usb);
	notify(true);
	if (independent) {
		for (int i = 0; i < 6; ++i)
			pm_runtime_get_noresume(&pdev.dev);
	} else {
		/* H D D D in daily and SKIP; H followed by six detects in GUARD. */
		assert(!SHARE);
		for (int i = 0; i < (GUARD ? 6 : 3); ++i)
			assert(detect() == connector_status_connected);
	}
	assert(refs == 7 && modes() == 2);
	enable();
	assert(refs == 8 && dp.msm_dp_display.power_on && dp_phy.votes == 1);

	/* Historical order: PHY.prepare, DPU.prepare (stop stream), DP.prepare;
	 * reverse for complete. No DPM vote on DP yet at stream shutdown. */
	train = (typeof(train)){ .cr = { first_cr, second_cr }, .eq = { 4 - first_cr, 4 - second_cr },
				 .defer_once = test == DEFER_ONCE };
	ordered = true;
	dp_phy.dev.power.usage_count = dp_phy.votes;
	pm_runtime_get_noresume(&dp_phy.dev);
	disable();
	assert(!strcmp(train.order, "xPxD") && refs == 7);
	common_state(usb, 0);
	force_cycle();
	assert(!strcmp(train.order, "xPxDd") && refs == 7 && dp.core_initialized);
	common_state(usb, 0);

	dp.aux->transfer = msm_dp_aux_transfer;
	dp.aux->dpcd_probe_disabled = test == NO_PROBE;
	dp.link->lttpr_count = test != DIRECT && test != DIRECT_SLOW;
	dp.panel->dpcd[DP_DPCD_REV] = test == REV14 ? DP_DPCD_REV_14 : DP_DPCD_REV_13;
	dp.panel->dpcd[DP_TRAINING_AUX_RD_INTERVAL] = 4;
	if (test == DIRECT_SLOW)
		train.eq[0] = train.eq[1] = 5;
	if (test == FAIL_SECOND_EQ)
		train.eq[1] = 7; /* six polls, then timeout; rc4 ignores the retrain result */
	enable();
	assert(train.pass == 2 && !train.result[0] && train.result[1] == (test == FAIL_SECOND_EQ ? -ETIMEDOUT : 0));
	assert(dp.msm_dp_display.power_on && refs == 8 && hw.votes[PIXEL] == 1 && dp_phy.votes == 1);
	pm_runtime_put(&dp_phy.dev);
	ordered = false;
	assert(dp_phy.dev.power.usage_count == 1 && !underflows && !phy_warnings);
	assert(!strncmp(train.order, "xPxDdGPxP", 9));
	for (int i = 0; i < train.count; ++i)
		assert(!strncmp(train.order + 9 + 2 * i, "gp", 2));
	assert(!strcmp(train.order + 9 + 2 * train.count, "x"));
	assert(train.count == train.probes + train.reads + train.writes + train.defer_once);
	assert(train.count == train.end[1] + 1 && !train.patterns[0] && !train.patterns[1]);
	assert(train.delay[train.count] == 16000);
	if (test == TIMING) {
		assert(train.end[0] == 28 && train.end[1] == 56);
		assert(train.probes == 16 && train.reads == 16 && train.writes == 25);
		for (int i = 1; i <= 56; ++i) {
			int j = (i - 1) % 28 + 1;
			int us = j == 5 ? 100 : j == 10 || j == 15 ? 400 :
				 j == 17 || j == 20 || j == 23 || j == 26 ? 16000 : 0;
			assert(train.delay[i] == us);
		}
	} else if (test == DIRECT) {
		assert(train.count == 33 && train.delay[5] == 16000);
	} else if (test == DIRECT_SLOW) {
		assert(train.count == 57 && train.delay[5] == 16000);
	} else if (test == REV14) {
		assert(train.count == 57 && train.delay[17] == 100);
	} else if (test == NO_PROBE) {
		assert(train.count == 41 && !train.probes);
	} else if (test == DEFER_ONCE) {
		assert(train.count == 58 && train.delay[6] == 100);
	} else {
		assert(test == FAIL_SECOND_EQ && train.count == 67);
	}
	disable();
	notify(false);
	if (independent)
		for (int i = 0; i < 6; ++i)
			pm_runtime_put(&pdev.dev);
	assert(refs == (independent ? 0 : 6));
	common_state(usb, 0);
	usb_owners(0);
	common_state(0, 0);
}

static void ordered_training(void)
{
	/* With four receiver status checks per pass, three splits between
	 * CR and EQ produce identical transfer counts and delay positions. */
	int count = 0;
	for (int usb = 0; usb <= 2; ++usb)
		for (int holds = SHARE; holds <= 1; ++holds)
			for (int first = 1; first <= 3; ++first)
				for (int second = 1; second <= 3; ++second) {
					restore(TIMING, usb, holds, first, second);
					++count;
				}
	for (int test = DIRECT; test <= FAIL_SECOND_EQ; ++test)
		restore(test, 0, true, test == DIRECT_SLOW ? 3 : 1, test == DIRECT_SLOW ? 3 : 1);
	assert(count == (SHARE ? 27 : 54));
	printf("%d ordered DP/PHY schedules and 6 training controls\n", count);
}
