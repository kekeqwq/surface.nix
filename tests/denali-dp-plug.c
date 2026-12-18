/* Sequential bridge and resource accounting. Not real sink or hardware operation.
 * Observed bugs are asserted as such, not treated as desirable behavior.
 * SKIP and GUARD are independent one-patch backports; SHARE is check-only. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef uint32_t u32;
typedef uint8_t u8;
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
static void debug(const char *format, ...) {}
#define drm_dbg_dp(d, ...) debug(__VA_ARGS__)
#define str_on_off(b) ((b) ? "on" : "off")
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
static int phy_warnings;
#define dev_warn(devptr, ...) ((devptr) == &pdev.dev ? ++underflows : ++phy_warnings)
#define spin_lock_irqsave(lock, flags) ((flags) = 0)
#define spin_unlock_irqrestore(lock, flags) ((void)(flags))
#define might_sleep_if(...) ((void)0)
/* The core emits rpm_usage for a non-final put, not every count change. */
static struct { int get8, get9, put7, put8, async7, other; bool watch; } rpm;
static bool ordered;
static void note_vote(struct device *, int, bool);
static void trace_rpm_usage(struct device *d, int flags)
{
	if (ordered)
		note_vote(d, flags, false);
	if (!rpm.watch)
		return;
	if (refs == 7 && flags == 5)
		rpm.async7++;
	else if (refs == 7 && flags == 4)
		rpm.put7++;
	else if (refs == 8 && flags == 4)
		rpm.put8++;
	else
		rpm.other++;
}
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
	if (ordered) {
		note_vote(d, flags, true);
		if (d != &pdev.dev)
			return 1;
	}
	assert(d == &pdev.dev && !d->disabled && refs > 0);
	if (++get_count == fail_get)
		return -EIO;
	if (rpm.watch) {
		if (d->suspended || flags != 4 || (refs != 8 && refs != 9))
			rpm.other++;
		else if (refs == 8)
			rpm.get8++;
		else
			rpm.get9++;
	}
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
struct drm_dp_aux_msg { u8 request, reply; u32 address; size_t size; void *buffer; };
struct drm_dp_aux {
	int ddc, hw_mutex;
	bool powered_down, is_remote, dpcd_probe_disabled;
	struct device *dev;
	ssize_t (*transfer)(struct drm_dp_aux *, struct drm_dp_aux_msg *);
};
struct msm_dp_aux_private {
	struct drm_dp_aux msm_dp_aux;
	int mutex;
	enum msm_dp_aux_err aux_error_num;
	u32 retry_cnt;
	bool enable_xfers, is_edp, initted, native, read, cmd_busy, no_send_addr, no_send_stop;
};
struct msm_dp_link_info { u32 rate, num_lanes, rate_set, supported_rates[4], capabilities; bool use_rate_set; };
struct msm_dp_link {
	int sink_count, lttpr_count;
	u32 sink_request;
	struct msm_dp_link_info link_params;
	struct { int p_level, v_level; } phy_params;
};
struct msm_dp_link_private {
	struct drm_device *drm_dev;
	struct msm_dp_link msm_dp_link;
	struct drm_dp_aux *aux;
	int prev_sink_count;
	u8 link_status[DP_LINK_STATUS_SIZE];
	struct { int test_requested; } request;
};
enum msm_dp_stream_id { DP_STREAM_0 };
struct msm_dp_panel {
	struct drm_connector *connector;
	enum msm_dp_stream_id stream_id;
	u32 hw_revision;
	struct { struct { u32 clock; } drm_mode; bool out_fmt_is_yuv_420; } msm_dp_mode;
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
	int connector_type;
	bool power_on, is_edp, psr_supported;
};
struct msm_dp_ctrl;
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
static int raw, sinks, edid_reads, trains, idles;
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
#define drm_dp_link_rate_to_bw_code(r) ((r) / 27000)
#define is_link_rate_valid(r) ((r) > 0)
#define is_lane_count_valid(l) ((l) == 2 || (l) == 4)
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
#define drm_dp_dpcd_read_byte sink_count_byte
static int sink_count_byte(struct drm_dp_aux *a, int reg, u8 *value)
{
	assert(reg == DP_SINK_COUNT && dp.plugged_lock && a == dp.aux);
	*value = sinks;
	return sinks < 0 ? -EIO : 1;
}
#define msm_dp_panel_read_dpcd(p) drm_dp_read_dpcd_caps(panel_data.aux, (p)->dpcd)
static int drm_dp_dpcd_read_link_status(struct drm_dp_aux *a, u8 *status)
{
	for (int i = 0; i < DP_LINK_STATUS_SIZE; ++i)
		status[i] = 0;
	return DP_LINK_STATUS_SIZE;
}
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
#define msm_dp_ctrl_enable_irq(...) ((void)0)
#define msm_dp_ctrl_disable_irq(...) ((void)0)
#define msm_dp_aux_enable(a) assert((a)->mutex)
#define msm_dp_aux_disable(a) assert((a)->mutex && !(a)->cmd_busy)
#define msm_dp_aux_update_offset_and_segment(...) ((void)0)
#define msm_dp_aux_transfer_helper(...) ((void)0)
static ssize_t msm_dp_aux_cmd_fifo_tx(struct msm_dp_aux_private *, struct drm_dp_aux_msg *);
#define msm_dp_aux_cmd_fifo_rx(a, msg) (assert((a)->read), (ssize_t)(msg)->size)
#define msm_dp_aux_reset(...) assert(false)
#define phy_calibrate(...) assert(false)
#define msm_dp_aux_hpd_enable(...) ((void)0)
#define msm_dp_aux_hpd_disable(...) ((void)0)
#define msm_dp_aux_hpd_intr_enable(a) assert((a) == &aux_data.msm_dp_aux)
#define msm_dp_aux_hpd_intr_disable(a) assert((a) == &aux_data.msm_dp_aux)
#define msm_dp_display_update_edp_bpp(...) ((void)0)
#define msm_dp_display_post_enable(...) 0
#define msm_dp_ctrl_push_idle(ctrl) (assert((ctrl) == &ctl.msm_dp_ctrl), ++idles)
#define msm_dp_display_audio_notify_disable(...) ((void)0)
#define msm_dp_panel_disable_vsc_sdp(...) ((void)0)

/* Insert pinned helpers here. */

static int typec_mux_set(struct typec_mux_dev *mux, struct typec_mux_state *state)
{
	return mux ? qmp_combo_typec_mux_set(mux, state) : 0;
}

static int typec_switch_set(struct typec_switch_dev *sw, enum typec_orientation orientation)
{
	return sw->data == &chip ? ps883x_sw_set(sw, orientation)
				 : qmp_combo_typec_switch_set(sw, orientation);
}

static void setup_resources(bool edp)
{
	static const struct phy_ops usb_ops = { .init = qmp_combo_usb_init, .exit = qmp_combo_usb_exit };
	static const struct phy_ops dp_ops = {
		.init = qmp_combo_dp_init, .exit = qmp_combo_dp_exit, .configure = qmp_combo_dp_configure,
		.power_on = qmp_combo_dp_power_on, .power_off = qmp_combo_dp_power_off,
	};
	static const struct phy_ops panel_ops = {}; /* eDP has its own, non-combo PHY */
	static const struct qmp_phy_cfg cfg = {
		.dp_aux_init = aux_start, .configure_dp_tx = tune_tx, .configure_dp_phy = configure_dp,
	};
	hw = (typeof(hw)){ .reset = true };
	rpm = (typeof(rpm)){};
	fault = OK;
	phy_warnings = 0;
	dp_phy = (struct phy){ .ops = edp ? &panel_ops : &dp_ops };
	usb_phy = (struct phy){ .ops = &usb_ops };
	combo = (struct qmp_combo){ .cfg = &cfg, .usb_phy = &usb_phy, .clks = COMMON, .pipe_clk = PIPE_CLK,
				    .orientation = TYPEC_ORIENTATION_NORMAL };
	ctl = (struct msm_dp_ctrl_private){ .link = dp.link, .aux = dp.aux, .phy = &dp_phy,
		.core_clks = CORE, .link_clks = LINK, .pixel_clk = { PIXEL } };
}

static void setup(bool external_hpd, bool edp)
{
	static struct drm_device drm;
	static struct drm_encoder enc;
	static const struct drm_connector_helper_funcs helpers = { .detect_ctx = drm_bridge_connector_detect_ctx };
	static const struct drm_bridge_funcs passthrough = {};
	static struct drm_bridge qmp, retimer;

	pdev = (struct platform_device){ .dev.suspended = true };
	aux_data = (struct msm_dp_aux_private){ .msm_dp_aux.dev = &pdev.dev, .is_edp = edp };
	link_data = (struct msm_dp_link_private){ .aux = &aux_data.msm_dp_aux };
	panel_data = (struct msm_dp_panel_private){ .aux = link_data.aux, .link = &link_data.msm_dp_link,
		.msm_dp_panel = { .connector = &bc.base, .link_info = { 540000, edp ? 4 : 2 }, .max_bw_code = 30,
				.msm_dp_mode.drm_mode.clock = 148500 } };
	dp = (struct msm_dp_display_private){ .msm_dp_display = { .pdev = &pdev, .connector = &bc.base, .is_edp = edp },
		.aux = link_data.aux, .ctrl = &ctl.msm_dp_ctrl, .link = panel_data.link, .panel = &panel_data.msm_dp_panel };
	setup_resources(edp);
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
	edid_reads = trains = idles = 0;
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
	int prior = refs, up = resumes, down = suspends, phy = dp_phy.init_count;
	bool active = !pdev.dev.suspended;
	bool required = prior || (pdev.dev.power.child_count && !pdev.dev.power.ignore_children);

	pm_runtime_get_noresume(&pdev.dev);
	assert(!pm_runtime_force_suspend(&pdev.dev));
	assert(!dp.core_initialized && suspends == down + active && refs == prior + 1);
	assert(pdev.dev.power.needs_force_resume == (active && required));
	assert(!pm_runtime_force_resume(&pdev.dev));
	pm_runtime_put(&pdev.dev);
	assert(refs == prior && resumes == up + (active && required) && !pdev.dev.disabled);
	assert(dp_phy.init_count == phy && !underflows);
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
		assert(aux_data.enable_xfers && hw.aux_starts == 1 && dp_phy.init_count == 1 && !underflows);
	}
	assert(!trains);
	/* Connected without a stream: force PM still deinitializes the host,
	 * but this is not the eDP PHY-exit path. */
	force_cycle();
	assert(dp.core_initialized && dp.phy_initialized && hw.aux_starts == 1 && dp_phy.init_count == 1);
	notify(false);
	notify(false);
	assert(refs == votes - 1 && !dp.plugged && !modes() && !aux_data.enable_xfers);
	/* Positive cached sink count and no post-disable: a separate PHY issue. */
	assert(dp.phy_initialized == !!refreshes && dp_phy.init_count == !!refreshes);
	force_cycle();
}

static void streams(void)
{
	for (int early = 0; early < 2; ++early) {
		setup(true, false);
		notify(true);
		enable();
		assert(dp.msm_dp_display.power_on && refs == 2 && trains == 2);
		assert(detect() == connector_status_connected);
		int extra = SHARE ? 0 : GUARD ? 1 : 2;
		assert(refs == 2 + extra);
		if (early)
			notify(false);
		disable();
		assert(!dp.phy_initialized && idles == 1 && !hw.votes[LINK] && refs == 1 + extra - early);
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
	assert(trains == 2 * !GUARD && refs == (GUARD || SHARE ? 2 : 3));

	setup(false, true);
	assert(detect() == connector_status_connected && !refs && !dp.plugged);
	enable();
	assert(dp.msm_dp_display.power_on && dp.plugged && refs == 2 && edid_reads == 1);
	disable();
	assert(!refs && !underflows && !dp.plugged && !dp.phy_initialized);
	assert(!hw.rail_enables && !dp_phy.power_count && !dp_phy.init_count);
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
	 * 190629f1 guards link teardown but not the runtime PM put. */
	for (int fail_pm = 0; fail_pm < 2; ++fail_pm) {
		setup(true, false);
		notify(true);
		train_error = !fail_pm;
		fail_get = fail_pm ? get_count + 1 : 0;
		enable();
		assert(!dp.msm_dp_display.power_on && refs == 2 - fail_pm);
		disable();
		assert(!idles && refs == 1 - fail_pm);
		assert(hw.off_link_reads == !SKIP && hw.off_link_writes == !SKIP && hw.extra_drops == !SKIP);
		assert(dp_phy.power_count == -!SKIP && dp_phy.votes == -!SKIP);
		assert(dp_phy.init_count == SKIP && !combo.dp_powered_on && hw.rails == SKIP);
		notify(false);
		assert(underflows == fail_pm && !refs);
		assert(!hw.votes[CORE] && !hw.votes[LINK] && hw.rails == SKIP);

		/* Even a later successful training stub does not repair a
		 * negative count. The generic power-on skips the provider. */
		int configured = hw.configures;
		fail_get = 0;
		train_error = false;
		notify(true);
		enable();
		assert(dp.msm_dp_display.power_on && dp_phy.power_count == SKIP);
		assert(hw.configures == configured + SKIP && combo.dp_powered_on == SKIP);
		disable();
		notify(false);
		assert(!refs && !hw.rails && !dp_phy.init_count && dp_phy.power_count == -!SKIP);
	}
}

static void mux_disconnect(void)
{
	struct typec_mux_state usb_mode = {};
	assert(!qmp_combo_typec_mux_set(NULL, &usb_mode));
}

/* Multiple generic USB references share just one provider init with DP.
 * These are possible ownership schedules, not a model of HCD dispatch. */
static void usb_owners(int count)
{
	while (usb_phy.init_count < count) {
		assert(!phy_init(&usb_phy));
		assert(!phy_power_on(&usb_phy));
	}
	while (usb_phy.init_count > count) {
		assert(!phy_power_off(&usb_phy));
		assert(!phy_exit(&usb_phy));
	}
	assert(usb_phy.votes == count && usb_phy.power_count == count);
	assert(combo.usb_init_count == !!count);
}

static void common_state(int usb, int display)
{
	int common = !!usb + display;

	assert(usb_phy.init_count == usb && combo.usb_init_count == !!usb);
	assert(dp_phy.init_count == display && combo.dp_init_count == (unsigned)display);
	assert(dp.phy_initialized == !!display && combo.init_count == common);
	assert(hw.rails == !!common && hw.reset == !common);
	assert(hw.votes[COMMON] == !!common && hw.votes[PIPE_CLK] == !!common);
	assert(!dp_phy.votes && !dp_phy.power_count && !combo.dp_powered_on);
	assert(!hw.votes[LINK] && !hw.votes[PIXEL] && !hw.extra_drops);
	assert(!phy_warnings && !underflows && !hw.off_link_reads && !hw.off_link_writes);
}

static void last_owner(void)
{
	enum schedule { NO_STREAM, NORMAL, HPD_FIRST, PROBE_ON, PROBE_OFF, HIGH_OFF, FAILED_OFF };
	int probe_refs = SHARE ? 0 : GUARD ? 1 : 2;

	for (int usb = 0; usb <= 2; ++usb) {
		for (int left = 0; left <= usb; ++left) {
			for (int step = NO_STREAM; step <= FAILED_OFF; ++step) {
				setup(true, false);
				usb_owners(usb);
				notify(true);
				common_state(usb, 1);
				assert(hw.rail_enables == 1 && hw.aux_starts == 1 && hw.usb_starts == !!usb);
				if (step != NO_STREAM) {
					enable();
					assert(refs == 2 && dp.msm_dp_display.power_on);
					assert(dp_phy.votes == 1 && dp_phy.power_count == 1 && combo.dp_powered_on);
					assert(hw.votes[LINK] == 1 && hw.votes[PIXEL] == 1);
					if (step == PROBE_ON)
						assert(detect() == connector_status_connected);
					if (step == HPD_FIRST)
						notify(false);
					disable();
					common_state(usb, 0);
				}
				if (step == PROBE_OFF)
					assert(detect() == connector_status_connected);
				if (step == HIGH_OFF)
					notify(true);
				if (step == FAILED_OFF) {
					caps_error = true;
					assert(detect() == connector_status_disconnected);
				}
				usb_owners(left);
				raw = ISR_DISCONNECTED;
				notify(false);
				assert(detect() == connector_status_disconnected);
				int held = step == NO_STREAM || step == PROBE_OFF || (step == HIGH_OFF && !GUARD);
				int extra = step == PROBE_ON || step == PROBE_OFF ? probe_refs :
					    step == HIGH_OFF ? (!GUARD && !SHARE) : step == FAILED_OFF && !SHARE;
				assert(!dp.plugged && refs == extra && !aux_data.enable_xfers);
				common_state(left, held);
				pm_runtime_get_noresume(&pdev.dev);
				assert(!pm_runtime_force_suspend(&pdev.dev));
				assert(!dp.core_initialized && !hw.votes[CORE] && refs == extra + 1);
				usb_owners(0);
				common_state(0, held);
				assert(!pm_runtime_force_resume(&pdev.dev));
				pm_runtime_put(&pdev.dev);
				assert(refs == extra && hw.votes[CORE] == !!extra);
				common_state(0, held);
			}
		}
	}
}

/* Branch with no downstream sink: unplug versus post-disable order matters.
 * Losing a sink isn't the same as losing the dongle. */
static void zero_sinks(void)
{
	/* Refused link before any PHY power-on; post-disable is separate
	 * from both the failed prepare and the subsequent unplug. */
	setup(true, false);
	branch = true;
	sinks = 0;
	notify(true);
	assert(msm_dp_display_prepare_link(&dp) == -ENOTCONN && refs == 2 && !trains);
	disable();
	assert(!hw.configures && dp_phy.power_count == -!SKIP && hw.off_link_reads == !SKIP);
	notify(false);
	assert(!refs && !underflows && !dp_phy.init_count && !hw.rails);

	for (int early = 0; early <= 1; ++early) {
		setup(true, false);
		branch = true;
		notify(true);
		enable();
		raw = ISR_IRQ_HPD_PULSE_COUNT;
		sinks = 0;
		notify(true);
		assert(!dp.link->sink_count && dp.plugged && refs == 2);
		if (early) {
			notify(false);
			assert(!dp_phy.init_count && dp_phy.power_count == 1 && combo.dp_powered_on);
			assert(!hw.rails && !dp.phy_initialized && refs == 1);
		}
		disable();
		if (!early) {
			common_state(0, 1);
			notify(false);
		}
		/* Early exit makes the reinit's extra exit go 0 -> -1. The
		 * following phy_init warns, then returns to zero, skipping ops. */
		assert(phy_warnings == early && hw.aux_starts == 2 - early);
		assert(!dp_phy.init_count && !dp_phy.power_count && !dp_phy.votes);
		assert(!refs && !underflows && !combo.init_count && !hw.rails);
	}
}

static void partial_enable(void)
{
	for (enum failure f = LINK_CLOCK; f <= VIDEO_TIMEOUT; ++f) {
		setup(true, false);
		notify(true);
		fault = f;
		train_error = f == RETRY_CLOCK;
		enable();
		assert(!dp.msm_dp_display.power_on && refs == 2);
		assert(hw.votes[LINK] == (f >= PIXEL_RATE) && hw.votes[PIXEL] == (f == VIDEO_TIMEOUT));
		assert(combo.dp_powered_on == (f != RETRY_CLOCK));
		assert(hw.off_link_reads == (f == RETRY_CLOCK));
		disable();
		notify(false);
		assert(!idles && !refs && !underflows && !hw.votes[CORE]);
		int unclocked = (f == RETRY_CLOCK) + (!SKIP && f <= RETRY_CLOCK);
		assert(hw.off_link_reads == unclocked && hw.off_link_writes == unclocked);
		assert(hw.extra_drops == unclocked);
		assert(hw.votes[LINK] == (SKIP && f >= PIXEL_RATE));
		assert(hw.votes[PIXEL] == (f == VIDEO_TIMEOUT));
		assert(combo.dp_powered_on == (SKIP && f != RETRY_CLOCK));
		assert(dp_phy.power_count == SKIP - (f == RETRY_CLOCK));
		assert(dp_phy.votes == dp_phy.power_count && hw.rails == SKIP);
		if (f == VIDEO_TIMEOUT) {
			/* A later attempt finds the pixel clock still marked on.
			 * The real on_pixel_clk() returns -EINVAL on this path. */
			fault = OK;
			notify(true);
			enable();
			assert(!dp.msm_dp_display.power_on && refs == 2 && hw.pixel_rejects == 1);
			disable();
			notify(false);
			assert(!refs && hw.votes[PIXEL] == 1 && dp_phy.power_count == 2 * SKIP);
		}
	}
	setup(true, false);
	notify(true);
	fault = RETRAIN;
	enable();
	/* The second, forced retrain's return isn't propagated on rc4.
	 * Video ready is a separate synthetic success, not a link proof. */
	assert(trains == 2 && dp.msm_dp_display.power_on);
	disable();
	notify(false);
	common_state(0, 0);
}

/* A connector's SAFE indication can arrive before a display disable.
 * Vary the SVID independently: only the DP branch also delivers HPD. */
static void mux_events(void)
{
	struct typec_switch_dev outer = { &chip }, inner = { &combo };
	struct typec_mux_dev mux = {};
	int cases = 0;

	for (int pin = DP_PIN_ASSIGN_C; pin <= DP_PIN_ASSIGN_F; ++pin) {
		bool dp_only = pin == DP_PIN_ASSIGN_C || pin == DP_PIN_ASSIGN_E;
		enum qmpphy_mode mode = dp_only ? QMPPHY_MODE_DP_ONLY : QMPPHY_MODE_USB3DP;
		for (int flags = 0; flags < 16; ++flags) {
			bool live = flags & 1, keep_svid = flags & 2, fail = flags & 4;
			struct pmic_glink_altmode client = {};
			struct pmic_glink_altmode_port port = {
				.altmode = &client, .bridge = &source, .typec_switch = &outer,
				.dp_alt.svid = USB_TYPEC_DP_SID, .svid = USB_TYPEC_DP_SID, .mode = pin,
				.orientation = flags & 8 ? TYPEC_ORIENTATION_REVERSE : TYPEC_ORIENTATION_NORMAL,
				.mux_ctrl = dp_only ? MUX_CTRL_STATE_DP4LN : MUX_CTRL_STATE_USB3_DP,
				.hpd_state = true,
			};
			setup(true, false);
			chip = (struct ps883x_retimer){ .typec_switch = &inner, .typec_mux = &mux, .in_reset = true };
			usb_owners(2);
			mux_disconnect();
			assert(combo.qmpphy_mode == QMPPHY_MODE_USB3_ONLY);
			if (dp_only)
				dp.panel->link_info.num_lanes = 4;
			pmic_glink_altmode_worker(&port.work);
			assert(combo.orientation == port.orientation && combo.qmpphy_mode == mode);
			assert(dp.plugged && refs == 1 && edid_reads == 1 && hotplugs == 1 && client.acks == 1);
			if (live)
				enable();
			int drops = hw.rail_disables;
			/* SAFE with NONE resets without a status write. Keep the
			 * orientation for the separate transient SAFE write fault. */
			assert(!chip.in_reset);
			chip.fail_set = fail;
			if (!fail)
				port.orientation = TYPEC_ORIENTATION_NONE;
			port.mux_ctrl = MUX_CTRL_STATE_NO_CONN;
			port.svid = keep_svid ? USB_TYPEC_DP_SID : 0;
			if (keep_svid)
				port.hpd_state = false;
			raw = ISR_DISCONNECTED;
			pmic_glink_altmode_worker(&port.work);
			assert(chip.in_reset == !fail);
			assert(client.acks == 2 && dp.plugged == !keep_svid && hotplugs == 1 + keep_svid);
			assert(hw.rail_disables == drops + (!live && !fail));
			if (live)
				disable();
			/* A powered DP callback returned success without switching;
			 * stream disable itself does not replay the request. */
			assert(combo.qmpphy_mode == (live || fail ? mode : QMPPHY_MODE_USB3_ONLY));
			assert(refs == !keep_svid);
			if (!keep_svid)
				notify(false);
			usb_owners(0);
			assert(!refs && !dp.core_initialized && !dp.plugged);
			common_state(0, !live);
			cases++;
		}
	}
	assert(cases == 64);
}

static void combo_faults(void)
{
	for (enum failure f = SUPPLY; f <= PIPE; ++f) {
		setup(true, false);
		fault = f;
		caps_error = true;
		notify(true);
		assert(dp.phy_initialized && !dp_phy.init_count && !combo.init_count && !hw.rails);
		assert(!hw.votes[PIPE_CLK] && !hw.votes[COMMON] && !hw.aux_starts);
		notify(false);
		assert(dp_phy.init_count == -1 && !refs && !dp.phy_initialized);
	}
	setup(true, false);
	notify(true);
	fault = QMP_TIMEOUT;
	enable();
	assert(hw.configures == 1 && combo.dp_powered_on && dp_phy.power_count == 1);
	assert(dp.msm_dp_display.power_on && trains == 2);
	disable();
	notify(false);
	common_state(0, 0);

	/* An active DP stream defers mux changes. Once off, a forced
	 * reconfigure bypasses the normal reference-counted last exit. */
	for (int fail = 0; fail <= 1; ++fail) {
		setup(true, false);
		usb_owners(2);
		notify(true);
		enable();
		mux_disconnect();
		assert(combo.qmpphy_mode == QMPPHY_MODE_USB3DP && !hw.rail_disables);
		disable();
		notify(false);
		common_state(2, 0);
		fault = fail ? SUPPLY : OK;
		mux_disconnect();
		assert(combo.qmpphy_mode == QMPPHY_MODE_USB3_ONLY && hw.rail_disables == 1);
		assert(combo.usb_init_count == 1 && hw.usb_starts == 2 && usb_phy.init_count == 2);
		assert(combo.init_count == !fail && hw.rails == !fail);
		usb_owners(0);
		assert(combo.init_count == -fail && !hw.rails);
	}
}

/* Supply synthetic AUX replies, separately from the simulated sink.
 * Both a successful read and an AUX timeout balance the same PM pair. */
static void temporary_votes(int count, bool timeout)
{
	u8 byte = 0;
	struct drm_dp_aux_msg msg = { .request = DP_AUX_NATIVE_READ, .buffer = &byte, .size = 1 };
	aux_data.aux_error_num = timeout ? DP_AUX_ERR_TOUT : DP_AUX_ERR_NONE;
	for (int i = 0; i < count; ++i) {
		assert(msm_dp_aux_transfer(dp.aux, &msg) == (timeout ? -ETIMEDOUT : 1));
		assert(!aux_data.cmd_busy && !aux_data.mutex);
	}
	aux_data.aux_error_num = DP_AUX_ERR_NONE;
}

/* Counterexample: the same histogram even with the WRONG DPM order.
 * Here DP.prepare precedes DPU.prepare, the reverse of the old trace.
 * This needs six plug holds, not the seven in ordered_training(). */
static void vote_histogram(void)
{
	int cases = 0;
	for (int length = 0; length <= 6; ++length) {
		for (unsigned bits = 0; bits < (1U << length); ++bits) {
			/* With the guard, a first probe prevents mode discovery.
			 * H D D D D D still reaches six. One-ref never does. */
			int probes = __builtin_popcount(bits);
			if (length && (SHARE || (GUARD ? ((bits & 1) || probes != 5) : length + probes != 6)))
				continue;
			for (int schedule = 0; schedule < 2 * 58; ++schedule) {
				int prior = schedule / 2;
				bool timeout = schedule & 1;
				setup(true, false);
				if (!length) {
					notify(true);
					/* Same counts even with five unrelated holds. */
					for (int i = 0; i < 5; ++i)
						pm_runtime_get_noresume(&pdev.dev);
				}
				for (int i = 0; i < length; ++i) {
					if (bits & (1U << i))
						assert(detect() == connector_status_connected);
					else
						notify(true);
				}
				assert(refs == 6 && modes() == 2);
				enable();
				assert(refs == 7 && dp.msm_dp_display.power_on);
				rpm.watch = true;
				pm_runtime_get_noresume(&pdev.dev);
				temporary_votes(prior, timeout);
				disable();
				assert(!pm_runtime_force_suspend(&pdev.dev));
				common_state(0, 0);
				assert(refs == 7 && !hw.votes[CORE] && pdev.dev.power.needs_force_resume);
				assert(!pm_runtime_force_resume(&pdev.dev));
				enable();
				temporary_votes(57 - prior, timeout);
				pm_runtime_put(&pdev.dev);
				rpm.watch = false;
				assert(refs == 7 && !rpm.other && rpm.get8 == 1 && rpm.get9 == 57);
				assert(rpm.put7 == 1 && rpm.put8 == 57 && rpm.async7 == 1);
				disable();
				notify(false);
				assert(refs == 5);
				if (!length)
					for (int i = 0; i < 5; ++i)
						pm_runtime_put(&pdev.dev);
				assert(refs == (length ? 5 : 0) && hw.votes[CORE] == !!length);
				common_state(0, 0);
				cases++;
			}
		}
	}
	assert(cases == 2 * 58 * (SHARE ? 1 : GUARD ? 2 : 14));
	printf("%d histories with same RPM histogram; ", cases);
}

static void routing(void)
{
	setup(true, false);
	mux_disconnect();
	assert(combo.qmpphy_mode == QMPPHY_MODE_USB3DP && !hw.rail_enables);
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

#include "training.h"

int main(void)
{
	for (unsigned n = 1; n <= 5; ++n)
		for (unsigned bits = 0; bits < (1U << n); ++bits)
			sequence(bits, n);
	streams();
	failures();
	routing();
	last_owner();
	zero_sinks();
	partial_enable();
	combo_faults();
	mux_events();
	ordered_training();
	vote_histogram();
	printf("%s: 62 detect/HPD + 42 shared-PHY + 64 mux schedules, routing, zero sinks and fault controls\n",
	       SKIP ? "190629f1" : SHARE ? "one-ref" : GUARD ? "c354a5ff" : "daily");
}
