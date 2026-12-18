/* Boundaries for the extracted PHY core, QMP combo and DP controller helpers.
 * Count software calls only. No PHY programming, timing or electrical model. */
#define __iomem
#define ENOTSUPP 524
#define dev_err(...) ((void)0)
#define dev_dbg(...) ((void)0)
#define usleep_range(...) ((void)0)
#define msleep(...) ((void)0)
#define WARN_ON_ONCE(x) ((x) ? (++hw.pixel_rejects, true) : false)
#define readl(addr) 0
#define writel(value, addr) ((void)(value))
#define qphy_setbits(addr, reg, bits) ((void)(addr), (void)(reg), (void)(bits))
#define qphy_clrbits(addr, reg, bits) ((void)(addr), (void)(reg))
#define qmp_configure_lane(dev, tx, ...) ((void)(tx))
#define reset_control_bulk_assert(n, ...) ((void)(n), reset_line(true))
#define reset_control_bulk_deassert(...) reset_line(false)
#define regulator_enable(...) (assert(false), -EIO)
#define regulator_disable(...) assert(false)
#define regulator_bulk_enable(...) supply_on()
#define regulator_bulk_disable(...) supply_off()
#define clk_bulk_prepare_enable(n, group) clk_prepare_enable(group)
#define clk_bulk_disable_unprepare(n, group) clk_disable_unprepare(group)
#define clk_set_rate(...) (fault == PIXEL_RATE ? -EIO : 0)

enum failure { OK, SUPPLY, PIPE, QMP_TIMEOUT, LINK_CLOCK, RETRY_CLOCK,
	       PIXEL_RATE, PIXEL_CLOCK, VIDEO_TIMEOUT, RETRAIN };
static enum failure fault;
enum clock_id { CORE, LINK, PIXEL, COMMON, PIPE_CLK, NUM_CLOCKS };
static struct {
	int votes[NUM_CLOCKS], extra_drops, link_requests, off_link_reads, off_link_writes, pixel_rejects;
	int rails, rail_enables, rail_disables, aux_starts, configures, usb_starts;
	bool reset;
} hw;

static int reset_line(bool asserted)
{
	hw.reset = asserted;
	return 0;
}

static int supply_on(void)
{
	if (fault == SUPPLY)
		return -EIO;
	hw.rail_enables++;
	hw.rails++;
	return 0;
}

static void supply_off(void)
{
	hw.rail_disables++;
	hw.rails--;
}

static int clk_prepare_enable(enum clock_id id)
{
	if (id == LINK) {
		hw.link_requests++;
		if (fault == LINK_CLOCK || (fault == RETRY_CLOCK && hw.link_requests == 2))
			return -EIO;
	}
	if ((id == PIPE_CLK && fault == PIPE) || (id == PIXEL && fault == PIXEL_CLOCK))
		return -EIO;
	hw.votes[id]++;
	return 0;
}

static void clk_disable_unprepare(enum clock_id id)
{
	if (hw.votes[id])
		hw.votes[id]--;
	else
		hw.extra_drops++;
}

struct phy_configure_opts_dp { int lanes, link_rate; u8 voltage[4], pre[4]; bool ssc, set_voltages; };
union phy_configure_opts { struct phy_configure_opts_dp dp; };
struct phy;
struct phy_ops {
	int (*init)(struct phy *), (*exit)(struct phy *);
	int (*power_on)(struct phy *), (*power_off)(struct phy *);
	int (*configure)(struct phy *, union phy_configure_opts *);
};
struct phy {
	const struct phy_ops *ops;
	int init_count, power_count, mutex;
	int votes; /* Net requests, not a simulated kernel usage_count. */
	bool pwr;
	struct device dev;
};
static struct phy dp_phy, usb_phy;
static void track_phy_vote(struct phy *, bool);
#define phy_pm_runtime_get_sync(p) ((p)->votes++, track_phy_vote(p, true), 0)
#define phy_pm_runtime_put(p) ((p)->votes--, track_phy_vote(p, false))
#define phy_pm_runtime_put_sync(p) phy_pm_runtime_put(p)
#define phy_get_drvdata(p) (&combo)
#define typec_mux_get_drvdata(m) (&combo)

enum qmpphy_mode { QMPPHY_MODE_USB3DP, QMPPHY_MODE_DP_ONLY, QMPPHY_MODE_USB3_ONLY, QMPPHY_MODE_USB4 };
/* Only equality/branching matters for the synthetic mux and register calls. */
enum { USB_TYPEC_TBT_SID = 0x8087 };
#define BIT(n) (1U << (n))
enum { QPHY_AON_TOGGLE_ENABLE, QPHY_PCS_USB4_CLAMP_ENABLE, QPHY_DP_AON_TOGGLE_ENABLE,
       QPHY_SW_RESET, QPHY_START_CTRL, QPHY_PCS_POWER_DOWN_CONTROL, REG_COUNT };
enum { QPHY_V3_DP_COM_POWER_DOWN_CTRL, QPHY_V3_DP_COM_RESET_OVRD_CTRL, QPHY_V3_DP_COM_SWI_CTRL,
       QPHY_V3_DP_COM_SW_RESET, CLAMP_EN, SW_DPPHY_RESET_MUX, SW_DPPHY_RESET,
       SW_USB3PHY_RESET_MUX, SW_USB3PHY_RESET, SW_USB4PHY_RESET_MUX, SW_USB4PHY_RESET,
       DP_TUNNELING_CLOCK_GEN_EN, SW_PWRDN, SW_PORTSELECT_MUX, SW_PORTSELECT_VAL,
       INVERT_CC_POLARITY, USB3_MODE, USB4_MODE, DP_MODE, DP_PHY_PD_CTL_PSR_PWRDN, SW_RESET };
struct typec_mux_dev { int unused; };
struct typec_altmode { unsigned int svid; };
struct typec_mux_state { struct typec_altmode *alt; void *data; int mode; };
struct typec_retimer_state { struct typec_altmode *alt; void *data; int mode; };
struct typec_retimer;
struct typec_switch_dev { void *data; };
struct ps883x_retimer {
	int lock;
	bool in_reset, fail_set;
	enum typec_orientation orientation;
	struct typec_switch_dev *typec_switch;
	struct typec_mux_dev *typec_mux;
};
struct work_struct { int unused; };
struct pmic_glink_altmode { unsigned acks; };
struct pmic_glink_altmode_port {
	struct pmic_glink_altmode *altmode;
	struct work_struct work;
	struct auxiliary_device *bridge;
	struct typec_altmode dp_alt;
	struct typec_mux_state state;
	struct typec_retimer_state retimer_state;
	struct typec_switch_dev *typec_switch;
	struct typec_mux_dev *typec_mux;
	enum typec_orientation orientation;
	unsigned int svid;
	u8 mode, mux_ctrl;
	bool hpd_state, hpd_irq;
};

/* Model one synchronous switch -> retimer -> QMP route. The connector
 * has a retimer switch, not a direct mode mux. No PD payloads or I/O. */
static struct ps883x_retimer chip;
static int typec_mux_set(struct typec_mux_dev *, struct typec_mux_state *);
static int typec_switch_set(struct typec_switch_dev *, enum typec_orientation);
static int ps883x_set(struct ps883x_retimer *r, struct typec_retimer_state *s)
{
	assert(r->lock);
	/* rc4 ps883x_configure() returns success on the reset path.
	 * Only inject a write error when configuration is attempted. */
	r->in_reset = !s->alt && s->mode == TYPEC_STATE_SAFE && r->orientation == TYPEC_ORIENTATION_NONE;
	return !r->in_reset && r->fail_set ? -EIO : 0;
}
#define typec_switch_get_drvdata(sw) ((sw)->data)
#define typec_retimer_get_drvdata(rtmr) (&chip)
#define typec_retimer_set(r, s) ps883x_retimer_set(NULL, s)
#define regmap_assign_bits(...) 0
#define work_to_altmode_port(w) container_of(w, struct pmic_glink_altmode_port, work)
#define pmic_glink_altmode_enable_tbt(...) assert(false)
#define pmic_glink_altmode_enable_usb4(...) assert(false)
#define pmic_glink_altmode_request(a, cmd, arg) do { assert((cmd) == ALTMODE_PAN_ACK); (a)->acks++; } while (0)
struct qmp_combo;
struct qmp_phy_cfg {
	int regs[REG_COUNT], num_resets;
	bool invert_cc_polarity;
	void (*dp_aux_init)(struct qmp_combo *), (*configure_dp_tx)(struct qmp_combo *);
	int (*configure_dp_phy)(struct qmp_combo *);
};
struct qmp_combo {
	const struct qmp_phy_cfg *cfg;
	int init_count, phy_mutex;
	enum typec_orientation orientation;
	unsigned usb_init_count, dp_init_count, usb4_init_count;
	bool dp_powered_on;
	enum qmpphy_mode qmpphy_mode;
	enum clock_id pipe_clk, clks;
	struct phy *usb_phy;
	struct phy_configure_opts_dp dp_opts;
	void *pcs_aon, *pcs, *usb4_pcs, *com, *aon_toggle, *dp_tx, *dp_tx2;
};
static struct qmp_combo combo;
static void aux_start(struct qmp_combo *q) { hw.aux_starts++; }
static void tune_tx(struct qmp_combo *q) {}
static int configure_dp(struct qmp_combo *q)
{
	hw.configures++;
	return fault == QMP_TIMEOUT ? -ETIMEDOUT : 0;
}
static int qmp_combo_usb_power_on(struct phy *p) { hw.usb_starts++; return 0; }
#define qmp_combo_dp_serdes_init(...) ((void)0)

struct msm_dp_ctrl { bool wide_bus_en; };
struct msm_dp_ctrl_private {
	struct drm_device *drm_dev;
	struct msm_dp_ctrl msm_dp_ctrl;
	struct msm_dp_link *link;
	struct drm_dp_aux *aux;
	struct phy *phy;
	union phy_configure_opts phy_opts;
	u32 hw_revision;
	bool core_clks_on, link_clks_on, stream_clks_on[1];
	enum clock_id core_clks, link_clks, pixel_clk[1];
};
static struct msm_dp_ctrl_private ctl;
static u32 msm_dp_read_link(struct msm_dp_ctrl_private *c, u32 reg)
{
	if (!hw.votes[LINK])
		hw.off_link_reads++;
	return 0;
}
static void msm_dp_write_link(struct msm_dp_ctrl_private *c, u32 reg, u32 val)
{
	if (!hw.votes[LINK])
		hw.off_link_writes++;
}
/* rc4 passes both signed and unsigned int training-step pointers. */
static int setup_link(struct msm_dp_ctrl_private *, struct msm_dp_panel *, int *);
static void clear_pattern(struct msm_dp_ctrl_private *, struct msm_dp_panel *, enum drm_dp_phy);
#define msm_dp_ctrl_setup_main_link(c, p, step) setup_link(c, p, (int *)(step))
#define msm_dp_read_ahb(...) 0
#define msm_dp_write_ahb(c, reg, value) ((void)(value))
#define msm_dp_ctrl_clock_recovery_any_ok(status, n) ((void)(status), false)
#define drm_dp_clock_recovery_ok(...) false
#define drm_dp_max_downspread(dpcd) ((void)(dpcd), false)
#define dev_pm_opp_set_rate(...) ((void)0)
#define msm_dp_ctrl_channel_eq_ok(...) true
#define msm_dp_ctrl_clear_training_pattern clear_pattern
#define reinit_completion(...) ((void)0)
#define msm_dp_ctrl_lane_mapping(...) ((void)0)
#define msm_dp_setup_peripheral_flush(...) ((void)0)
#define msm_dp_ctrl_configure_source_params(...) ((void)0)
#define msm_dp_ctrl_config_msa(...) ((void)0)
#define msm_dp_panel_clear_dsc_dto(...) ((void)0)
#define msm_dp_ctrl_setup_tr_unit(...) ((void)0)
#define msm_dp_ctrl_wait4video_ready(...) (fault == VIDEO_TIMEOUT ? -ETIMEDOUT : 0)
#define msm_dp_ctrl_mainlink_ready(...) true
