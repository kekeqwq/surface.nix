/* Sequential bridge fixture, not a DP sink, kernel, clock or regulator model. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

typedef uint32_t u32;
typedef uint8_t u8;
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define drm_dbg_dp(...) ((void)0)
#define DRM_DEBUG_DP(...) ((void)0)
#define DRM_ERROR(...) ((void)0)
#define WARN(condition, ...) (!!(condition))
static void mutex_lock(int *lock) { assert(!*lock); *lock = 1; }
static void mutex_unlock(int *lock) { assert(*lock); *lock = 0; }
static void release(int **lock) { mutex_unlock(*lock); }
#define guard(type) int *held __attribute__((cleanup(release))) = acquire
static int *acquire(int *lock) { mutex_lock(lock); return lock; }

struct device {
	struct {
		int usage_count, child_count;
		bool needs_force_resume, smart_suspend, ignore_children;
	} power;
	bool suspended, disabled;
};
struct platform_device { struct device dev; };
static struct platform_device pdev;
#define refs pdev.dev.power.usage_count
static int get_count, fail_get, underflows, resumes, suspends;
static int msm_dp_pm_runtime_suspend(struct device *);
static int msm_dp_pm_runtime_resume(struct device *);
#define atomic_inc(p) (++*(p))
#define atomic_read(p) (*(p))
#define atomic_sub_return(n, p) (*(p) -= (n))
#define atomic_add_unless(p, n, v) do { if (*(p) != (v)) *(p) += (n); } while (0)
#define dev_warn(...) (++underflows)
#define spin_lock_irqsave(lock, flags) ((flags) = 0)
#define spin_unlock_irqrestore(lock, flags) ((void)(flags))
#define trace_rpm_usage(...) ((void)0)
#define might_sleep_if(...) ((void)0)
#define RPM_GET_PUT 1
#define RPM_ASYNC 2
#define GET_CALLBACK(d, cb) msm_dp_pm_##cb
#define pm_runtime_disable(d) ((d)->disabled = true)
#define pm_runtime_enable(d) ((d)->disabled = false)
#define pm_runtime_status_suspended(d) ((d)->suspended)
#define pm_runtime_set_suspended(d) ((d)->suspended = true)
#define dev_pm_smart_suspend(d) ((d)->power.smart_suspend)
#define dev_pm_enable_wake_irq_check(...) ((void)0)
#define dev_pm_enable_wake_irq_complete(...) ((void)0)
#define dev_pm_disable_wake_irq_check(...) ((void)0)
#define pm_runtime_mark_last_busy(...) ((void)0)
#define disable_irq(...) (++suspends)
#define enable_irq(...) (++resumes)

/* Inject failures beneath the real get/put helpers. Model eligible last
 * puts as immediate idle, without genpd, supplier links or workqueues. */
static int rpm_resume(struct device *d, int flags)
{
	assert(d == &pdev.dev && !d->disabled && refs > 0);
	if (++get_count == fail_get)
		return -EIO;
	if (!d->suspended)
		return 1;
	d->suspended = false;
	return msm_dp_pm_runtime_resume(d);
}
static int rpm_idle(struct device *d, int flags)
{
	assert(d == &pdev.dev && !d->disabled && !refs);
	if (d->suspended || (d->power.child_count && !d->power.ignore_children))
		return 0;
	d->suspended = true;
	return msm_dp_pm_runtime_suspend(d);
}

enum drm_connector_status { connector_status_connected, connector_status_disconnected, connector_status_unknown };
enum { DRM_MODE_CONNECTOR_DPI, DRM_MODE_CONNECTOR_LVDS, DRM_MODE_CONNECTOR_DSI, DRM_MODE_CONNECTOR_eDP,
       DRM_MODE_CONNECTOR_DisplayPort };
enum { DRM_BRIDGE_OP_DP_AUDIO = 1, DRM_BRIDGE_OP_HPD = 2, DRM_BRIDGE_OP_DETECT = 4,
       DRM_BRIDGE_OP_MODES = 8, DRM_BRIDGE_OP_EDID = 16 };
struct drm_modeset_acquire_ctx;
struct drm_atomic_commit;
struct drm_device { struct { int mutex; } mode_config; };
struct drm_display_info { bool has_audio; };
struct drm_edid { int modes; };
struct drm_connector_helper_funcs;
struct drm_connector {
	struct drm_device *dev;
	struct drm_display_info display_info;
	int connector_type;
	bool interlace_allowed, ycbcr_420_allowed;
	enum drm_connector_status status;
	const struct drm_connector_helper_funcs *helper_private;
	struct { int (*detect)(struct drm_connector *, bool); } *funcs;
	struct { int data, length; } *edid_blob_ptr;
};
struct drm_connector_helper_funcs {
	int (*detect_ctx)(struct drm_connector *, struct drm_modeset_acquire_ctx *, bool);
};
struct drm_bridge;
struct drm_bridge_funcs {
	int (*get_modes)(struct drm_bridge *, struct drm_connector *);
	enum drm_connector_status (*detect)(struct drm_bridge *, struct drm_connector *);
	void (*hpd_enable)(struct drm_bridge *), (*hpd_disable)(struct drm_bridge *);
	void (*hpd_notify)(struct drm_bridge *, struct drm_connector *, enum drm_connector_status);
};
struct drm_bridge {
	struct drm_bridge *next;
	const struct drm_bridge_funcs *funcs;
	int ops, hpd_state_mutex, hpd_mutex;
	void (*hpd_cb)(void *, enum drm_connector_status);
	void *hpd_data;
	bool interlace_allowed, ycbcr_420_allowed;
	struct device *hdmi_audio_dev;
	int hdmi_audio_max_i2s_playback_channels, hdmi_audio_dai_port;
};
struct drm_encoder { struct drm_bridge *first; };
struct drm_bridge_connector {
	struct drm_connector base;
	struct drm_encoder *encoder;
	struct drm_bridge *bridge_hpd, *bridge_detect, *bridge_edid, *bridge_modes, *bridge_hdmi;
};
struct drm_aux_hpd_bridge_data { struct drm_bridge bridge; };
struct auxiliary_device { struct device dev; struct drm_aux_hpd_bridge_data *data; };
#define to_auxiliary_dev(d) container_of(d, struct auxiliary_device, dev)
#define auxiliary_get_drvdata(a) ((a)->data)
#define to_drm_bridge_connector(c) container_of(c, struct drm_bridge_connector, base)
#define drm_for_each_bridge_in_chain(e, b) for (struct drm_bridge *b = (e)->first; b; b = b->next)
#define drm_bridge_put(...) ((void)0)
#define drm_bridge_get(b) (b)
#define drm_atomic_helper_connector_hdmi_hotplug(...) (assert(false), 0)
#define drm_bridge_connector_get_modes_edid(...) (assert(false), 0)
static int hotplugs;
#define drm_kms_helper_connector_hotplug_event(...) (++hotplugs)

struct drm_dp_desc { bool quirk; };
struct drm_dp_aux { int ddc; };
struct msm_dp_aux_private { struct drm_dp_aux msm_dp_aux; bool enable_xfers; };
struct msm_dp_link { int sink_count, lttpr_count; u32 sink_request; };
struct msm_dp_link_private {
	struct msm_dp_link msm_dp_link;
	struct drm_dp_aux *aux;
	int prev_sink_count;
	struct { int test_requested; } request;
};
struct msm_dp_panel {
	struct drm_connector *connector;
	struct { int version; } psr_cap;
	struct { int rate, num_lanes; } link_info;
	int max_bw_code;
	u8 dpcd[DP_RECEIVER_CAP_SIZE];
	bool video_test;
};
struct msm_dp_panel_private {
	struct msm_dp_panel msm_dp_panel;
	struct drm_dp_aux *aux;
	struct msm_dp_link *link;
};
struct msm_dp {
	struct platform_device *pdev;
	struct drm_connector *connector;
	bool power_on, is_edp, psr_supported;
};
struct msm_dp_ctrl { int id; };
static struct msm_dp_ctrl controller;
struct msm_dp_display_private {
	struct msm_dp msm_dp_display;
	struct msm_dp_ctrl *ctrl;
	struct drm_dp_aux *aux;
	struct msm_dp_link *link;
	struct msm_dp_panel *panel;
	bool core_initialized, phy_initialized, plugged, audio_supported;
	int plugged_lock;
};
struct msm_dp_bridge { struct drm_bridge bridge; struct msm_dp *msm_dp_display; };
static struct msm_dp_display_private dp;
static struct msm_dp_aux_private aux_data;
static struct msm_dp_link_private link_data;
static struct msm_dp_panel_private panel_data;
static struct msm_dp_bridge msm;
static struct drm_bridge_connector bc;
static struct drm_aux_hpd_bridge_data hpd;
static struct auxiliary_device source;
static int raw, sinks, edid_reads, inits, exits, trains, idles, off, reinit;
static bool branch, no_count, caps_error, desc_error, edid_error, train_error, psr_enabled;
static const struct drm_edid good_edid = { .modes = 2 };
static typeof(*bc.base.edid_blob_ptr) blob;
#define to_dp_bridge(b) container_of(b, struct msm_dp_bridge, bridge)
static struct msm_dp_display_private *dev_get_dp_display_private(struct device *d)
{
	assert(d == &pdev.dev);
	return &dp;
}
#define drm_dp_has_quirk(d, q) ((d)->quirk)
#define drm_dp_is_branch(c) ((c)[DP_DOWNSTREAMPORT_PRESENT] & DP_DWN_STRM_PORT_PRESENT)
#define drm_dp_link_rate_to_bw_code(r) (r)
#define is_link_rate_valid(r) ((r) > 0)
#define is_lane_count_valid(l) ((l) == 4)
#define drm_dp_read_downstream_info(...) 0
#define drm_dp_set_subconnector_property(...) ((void)0)
#define drm_connector_hdmi_audio_plugged_notify(...) assert(false)
#define drm_edid_alloc(...) (&good_edid)
#define drm_edid_free(...) ((void)0)
#define _drm_edid_connector_add_modes(c, e) ((e) ? (e)->modes : 0)
#define drm_edid_connector_update(c, e) ((c)->edid_blob_ptr = (e) ? &blob : NULL)
#define drm_edid_read_ddc(...) (++edid_reads, edid_error ? NULL : &good_edid)
static u32 msm_dp_read_aux(struct msm_dp_aux_private *a, int reg)
{
	assert(a == &aux_data && dp.core_initialized && reg == REG_DP_DP_HPD_INT_STATUS);
	return ((u32)raw << 29) | 0xf;
}
static int drm_dp_read_dpcd_caps(struct drm_dp_aux *a, u8 *caps)
{
	assert(dp.plugged_lock && dp.core_initialized && dp.phy_initialized && aux_data.enable_xfers);
	caps[DP_DPCD_REV] = DP_DPCD_REV_11;
	caps[DP_DOWNSTREAMPORT_PRESENT] = branch;
	return caps_error ? -EIO : 0;
}
static int drm_dp_read_desc(struct drm_dp_aux *a, struct drm_dp_desc *d, bool is_branch)
{
	assert(is_branch == branch);
	d->quirk = no_count;
	return desc_error ? -EIO : 0;
}
static int drm_dp_dpcd_read_byte(struct drm_dp_aux *a, int reg, u8 *value)
{
	assert(reg == DP_SINK_COUNT && dp.plugged_lock && a == dp.aux);
	*value = sinks;
	return sinks < 0 ? -EIO : 1;
}
#define msm_dp_panel_read_dpcd(p) drm_dp_read_dpcd_caps(panel_data.aux, (p)->dpcd)
#define drm_dp_dpcd_read_link_status(...) 0
#define msm_dp_link_parse_request(...) 0
#define msm_dp_link_reset_data(l) ((l)->msm_dp_link.sink_request = 0)
#define get_link_status(...) 0
#define msm_dp_link_process_link_training_request(...) (-EINVAL)
#define msm_dp_link_process_phy_test_pattern_request(...) (-EINVAL)
#define msm_dp_link_read_psr_error_status(...) false
#define msm_dp_link_psr_capability_changed(...) false
#define msm_dp_link_process_link_status_update(...) 0
#define msm_dp_link_is_video_pattern_requested(...) false
#define msm_dp_link_is_audio_pattern_requested(...) false
#define msm_dp_display_lttpr_init(...) 0
#define msm_dp_panel_handle_sink_request(...) ((void)0)
#define msm_dp_link_psm_config(...) ((void)0)
#define msm_dp_link_reset_phy_params_vx_px(...) ((void)0)
#define msm_dp_display_handle_irq_hpd(...) 0
#define msm_dp_ctrl_phy_init(...) (++inits)
#define msm_dp_ctrl_phy_exit(...) (++exits)
#define msm_dp_ctrl_core_clk_enable(...) ((void)0)
#define msm_dp_ctrl_core_clk_disable(...) ((void)0)
#define msm_dp_ctrl_reset(...) ((void)0)
#define msm_dp_ctrl_enable_irq(...) ((void)0)
#define msm_dp_ctrl_disable_irq(...) ((void)0)
#define msm_dp_aux_init(...) ((void)0)
#define msm_dp_aux_deinit(...) ((void)0)
#define msm_dp_aux_hpd_enable(...) ((void)0)
#define msm_dp_aux_hpd_disable(...) ((void)0)
#define msm_dp_aux_hpd_intr_enable(a) assert((a) == &aux_data.msm_dp_aux)
#define msm_dp_aux_hpd_intr_disable(a) assert((a) == &aux_data.msm_dp_aux)
#define msm_dp_ctrl_on_link(...) (++trains, train_error ? -EIO : 0)
#define msm_dp_ctrl_prepare_stream_on(c, p, train) (assert(train), 0)
#define msm_dp_display_update_edp_bpp(...) ((void)0)
#define msm_dp_ctrl_on_stream(...) 0
#define msm_dp_display_post_enable(...) 0
#define msm_dp_ctrl_push_idle(ctrl) (assert((ctrl) == &controller), ++idles)
#define msm_dp_display_audio_notify_disable(...) ((void)0)
#define msm_dp_panel_disable_vsc_sdp(...) ((void)0)
#define msm_dp_ctrl_off_pixel_clk(...) ((void)0)
#define msm_dp_ctrl_reinit_phy(...) (++reinit)
#define msm_dp_ctrl_off_link(...) (++off)

/* Insert pinned helpers here. */

static void setup(bool external_hpd, bool edp)
{
	static struct drm_device drm;
	static struct drm_encoder enc;
	static const struct drm_connector_helper_funcs helpers = { .detect_ctx = drm_bridge_connector_detect_ctx };
	static const struct drm_bridge_funcs passthrough = {};
	static struct drm_bridge qmp, retimer;

	pdev = (struct platform_device){ .dev.suspended = true };
	aux_data = (struct msm_dp_aux_private){};
	link_data = (struct msm_dp_link_private){ .aux = &aux_data.msm_dp_aux };
	panel_data = (struct msm_dp_panel_private){ .aux = link_data.aux, .link = &link_data.msm_dp_link,
		.msm_dp_panel = { .connector = &bc.base, .link_info = { 30, 4 }, .max_bw_code = 30 } };
	dp = (struct msm_dp_display_private){ .msm_dp_display = { .pdev = &pdev, .connector = &bc.base, .is_edp = edp },
		.aux = link_data.aux, .ctrl = &controller, .link = panel_data.link, .panel = &panel_data.msm_dp_panel };
	bc = (struct drm_bridge_connector){ .encoder = &enc, .base = { .dev = &drm, .helper_private = &helpers,
		.connector_type = edp ? DRM_MODE_CONNECTOR_eDP : DRM_MODE_CONNECTOR_DisplayPort } };
	hpd.bridge = (struct drm_bridge){ .ops = DRM_BRIDGE_OP_HPD, .funcs = &passthrough };
	source.data = &hpd;
	retimer = (struct drm_bridge){ .next = &hpd.bridge, .funcs = &passthrough };
	qmp = (struct drm_bridge){ .next = &retimer, .funcs = &passthrough };
	msm = (struct msm_dp_bridge){ .msm_dp_display = &dp.msm_dp_display,
		.bridge = { .funcs = edp ? &passthrough : &msm_ops_table, .next = external_hpd ? &qmp : NULL } };
	enc.first = &msm.bridge;
	msm_ops(&dp.msm_dp_display, &msm.bridge);
	select_bridges(&bc, &enc, &bc.base);
	assert(bc.bridge_hpd == (edp ? NULL : external_hpd ? &hpd.bridge : &msm.bridge));
	assert(bc.bridge_detect == (edp ? NULL : &msm.bridge) && bc.bridge_detect == bc.bridge_modes);
	assert(!bc.bridge_edid && !bc.bridge_hdmi);
	branch = no_count = caps_error = desc_error = edid_error = train_error = false;
	hotplugs = get_count = fail_get = underflows = resumes = suspends = 0;
	edid_reads = inits = exits = trains = idles = off = reinit = 0;
	raw = ISR_CONNECTED;
	sinks = 1;
	drm_bridge_connector_enable_hpd(&bc.base);
	assert(refs == (!edp && !external_hpd));
}

static void notify(bool connected)
{
	drm_aux_hpd_bridge_notify(&source.dev, connected ? connector_status_connected : connector_status_disconnected);
}

static int detect(void) { return detect_connector_status(&bc.base, NULL, true); }
static int modes(void) { return drm_bridge_connector_get_modes(&bc.base); }
static void enable(void) { msm_dp_display_atomic_enable(&dp.msm_dp_display, NULL); }
static void disable(void)
{
	msm_dp_display_atomic_disable(&dp.msm_dp_display);
	msm_dp_display_atomic_post_disable(&dp.msm_dp_display);
}

/* One DPM prepare vote, then force suspend/resume, then complete. */
static void force_cycle(void)
{
	int prior = refs, up = resumes, down = suspends, phy = inits - exits;
	bool active = !pdev.dev.suspended;
	bool required = prior || (pdev.dev.power.child_count && !pdev.dev.power.ignore_children);

	pm_runtime_get_noresume(&pdev.dev);
	assert(!pm_runtime_force_suspend(&pdev.dev));
	assert(!dp.core_initialized && suspends == down + active && refs == prior + 1);
	assert(pdev.dev.power.needs_force_resume == (active && required));
	assert(!pm_runtime_force_resume(&pdev.dev));
	pm_runtime_put(&pdev.dev);
	assert(refs == prior && resumes == up + (active && required) && !pdev.dev.disabled);
	assert(inits - exits == phy && !underflows);
}

/* All nonempty strings of up to five ordinary HPDs / successful probes. */
static void sequence(unsigned bits, unsigned length)
{
	int votes = 0, refreshes = 0;
	setup(true, false);
	for (unsigned i = 0; i < length; i++) {
		bool probe = bits & (1U << i);
		if (probe)
			assert(detect() == connector_status_connected);
		else
			notify(true);
		bool refresh = !GUARD || (!i && !probe);
		refreshes += refresh;
		votes = SHARE ? 1 : votes + probe + refresh;
		assert(dp.plugged && !dp.plugged_lock && refs == votes);
		assert(edid_reads == refreshes && modes() == (refreshes ? 2 : 0));
		assert(dp.link->sink_count == !!refreshes && !dp.msm_dp_display.power_on);
		assert(aux_data.enable_xfers && inits == 1 && !exits && !underflows);
	}
	assert(!trains);
	/* Connected without a stream: force PM still deinitializes the host,
	 * but this is not the eDP PHY-exit path. */
	force_cycle();
	assert(dp.core_initialized && dp.phy_initialized && inits == 1 && !exits);
	notify(false);
	notify(false);
	assert(refs == votes - 1 && !dp.plugged && !modes() && !aux_data.enable_xfers);
	/* Positive cached sink count and no post-disable: a separate PHY issue. */
	assert(dp.phy_initialized == !!refreshes && inits - exits == !!refreshes);
	force_cycle();
}

static void streams(void)
{
	for (int early = 0; early < 2; ++early) {
		setup(true, false);
		notify(true);
		enable();
		assert(dp.msm_dp_display.power_on && refs == 2 && trains == 1);
		assert(detect() == connector_status_connected);
		int extra = SHARE ? 0 : GUARD ? 1 : 2;
		assert(refs == 2 + extra);
		if (early)
			notify(false);
		disable();
		assert(!dp.phy_initialized && idles == 1 && off == 1 && refs == 1 + extra - early);
		if (!early) {
			force_cycle();
			assert(dp.core_initialized && !dp.phy_initialized && dp.plugged);
			notify(false);
		}
		assert(!dp.plugged && refs == extra && !dp.msm_dp_display.power_on);
		force_cycle();
		assert(dp.core_initialized == !!extra && !dp.phy_initialized);
	}
	setup(true, false);
	assert(detect() == connector_status_connected);
	assert(msm_dp_display_prepare_link(&dp) == (GUARD ? -ENOTCONN : 0));
	assert(trains == !GUARD && refs == (GUARD || SHARE ? 2 : 3));

	setup(false, true);
	assert(detect() == connector_status_connected && !refs && !dp.plugged);
	enable();
	assert(dp.msm_dp_display.power_on && dp.plugged && refs == 2 && edid_reads == 1);
	disable();
	assert(!refs && !underflows && !dp.plugged && !dp.phy_initialized);
}

static void failures(void)
{
	for (int old = 0; old < 2; ++old) {
		for (int fault = 0; fault < 4; ++fault) {
			setup(true, false);
			if (old)
				notify(true);
			caps_error = fault == 0;
			desc_error = fault == 1;
			branch = fault >= 2;
			sinks = fault == 3 ? -1 : 0;
			assert(detect() == connector_status_disconnected);
			assert(!dp.plugged && refs == (old && !SHARE) && !underflows);
			assert(modes() == (old && !branch && !SHARE ? 2 : 0));
			assert(!aux_data.enable_xfers && !dp.plugged_lock);
			if (!old)
				assert(!dp.phy_initialized && !dp.core_initialized);
		}
	}
	setup(true, false);
	branch = no_count = true;
	sinks = 0;
	assert(detect() == connector_status_connected && dp.plugged && !modes());
	notify(false);
	assert(!dp.phy_initialized && refs == (!GUARD && !SHARE));
	setup(true, false);
	raw = ISR_DISCONNECTED;
	assert(detect() == connector_status_disconnected && !refs && !dp.phy_initialized);
	setup(true, false);
	edid_error = true;
	notify(true);
	assert(dp.plugged && refs == 1 && dp.link->sink_count == 1 && !modes());
	edid_error = false;
	notify(true);
	assert(modes() == (GUARD ? 0 : 2));
	setup(true, false);
	caps_error = true;
	notify(true);
	assert(dp.plugged && refs == 1 && !edid_reads && !dp.link->sink_count);
	caps_error = false;
	notify(true);
	assert(refs == (SHARE || GUARD ? 1 : 2) && modes() == (GUARD ? 0 : 2));
	assert(dp.link->sink_count == !GUARD);
	for (int n = 1; n <= 3; ++n) {
		setup(true, false);
		fail_get = n;
		assert(detect() == (n == 1 ? connector_status_disconnected : connector_status_connected));
		assert(!underflows && refs == (n != 1) && !modes());
		/* Guard skips the inner get. Do not accidentally inject its
		 * failure into the following disconnect instead. */
		assert(get_count == (n == 3 && !GUARD ? 3 : 2));
		fail_get = 0;
		notify(false);
		assert(!refs && !underflows);
	}
	setup(true, false);
	notify(true);
	fail_get = get_count + 1;
	notify(false);
	assert(dp.plugged && refs == 1 && modes() == 2);
	notify(false);
	assert(!dp.plugged && !refs && !modes() && !underflows);
	/* Training failure and a failed stream get are independent hazards:
	 * the daily post-disable is unconditional in all three variants. */
	for (int fail_pm = 0; fail_pm < 2; ++fail_pm) {
		setup(true, false);
		notify(true);
		train_error = !fail_pm;
		fail_get = fail_pm ? get_count + 1 : 0;
		enable();
		assert(!dp.msm_dp_display.power_on && refs == 2 - fail_pm);
		disable();
		assert(!idles && off == 1 && refs == 1 - fail_pm);
		notify(false);
		assert(underflows == fail_pm && !refs);
	}
}

static void routing(void)
{
	setup(true, false);
	drm_bridge_hpd_notify(&msm.bridge, connector_status_connected);
	assert(!refs && !hotplugs);
	notify(true);
	raw = ISR_IRQ_HPD_PULSE_COUNT;
	notify(true);
	assert(refs == 1 && edid_reads == 1);
	sinks = 2;
	notify(true);
	assert(dp.link->sink_count == 2 && edid_reads == 2 && refs == 1);
	raw = ISR_HPD_REPLUG_COUNT;
	notify(true);
	assert(refs == 1 && edid_reads == 3 && hotplugs == 4);
	drm_bridge_connector_disable_hpd(&bc.base);
	notify(false);
	assert(dp.plugged && refs == 1 && hotplugs == 4);
	drm_bridge_connector_enable_hpd(&bc.base);
	notify(false);
	assert(!refs && !dp.plugged && hotplugs == 5);
	setup(false, false);
	notify(true);
	assert(!hotplugs && !dp.plugged && refs == 1);
	drm_bridge_hpd_notify(&msm.bridge, connector_status_connected);
	assert(dp.plugged && refs == 2 && hotplugs == 1);
	drm_bridge_hpd_notify(&msm.bridge, connector_status_disconnected);
	assert(!dp.plugged && refs == 1);
	drm_bridge_connector_disable_hpd(&bc.base);
	assert(!refs && !underflows);
	for (int child = 0; child <= 2; ++child) {
		setup(true, false);
		/* Model a deferred idle at zero votes, with/without a child. */
		assert(!pm_runtime_resume_and_get(&pdev.dev));
		pm_runtime_put_noidle(&pdev.dev);
		pdev.dev.power.child_count = !!child;
		pdev.dev.power.ignore_children = child == 2;
		force_cycle();
		assert(dp.core_initialized == (child == 1));
	}
}

int main(void)
{
	for (unsigned n = 1; n <= 5; ++n)
		for (unsigned bits = 0; bits < (1U << n); ++bits)
			sequence(bits, n);
	streams();
	failures();
	routing();
	printf("%s: 62 detect/HPD schedules, routing, EDID, stream, force PM and failure controls\n",
	       SHARE ? "one-ref" : GUARD ? "c354a5ff" : "daily");
}
