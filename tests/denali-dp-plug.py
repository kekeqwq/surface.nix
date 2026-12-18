"""Offline rc4 DP hotplug, AUX, link, runtime PM and shared USB/DP PHY replay."""

import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DISPLAY = 'drivers/gpu/drm/msm/dp/dp_display.c'
VARIANTS = {
    'daily': '946b659aef5ccd9ae44c3e2da83bdf123b8dd17b1f0eab29f0e45dfae16f1589',
    'c354a5ff': 'ca918034f0413052e03efa75de8a3f3ddc454d5fc4832535645484f56324a549',
    'one-ref': 'c54d5241b379cc27918be1ac1add061744a53b6fc38c0efe997c79731b41d8d5',
    '190629f1': 'ccbedb18df2b817aeaa2e55acbebf6ad55435fcce9549b8e3e2a4b66160fcc65',
}
PINS = {
    'drivers/gpu/drm/msm/dp/dp_ctrl.c': 'f12464883204c3726e8b06c1ee63bd85e04774df57048b834e9f4649d5d0b7e5',
    'drivers/soc/qcom/pmic_glink_altmode.c': '7e9ae2d7f66c4840dc847c45b09b1da218db3f827a7a49e51b67c6ced9c05a6d',
    'drivers/usb/typec/mux/ps883x.c': 'e73d203dc2ebba71547668c41719b7b10901f09b550327831e51018adca234e0',
    'include/linux/usb/typec.h': 'a19188e1e92ed7f57bae8dcff4e65e232f2957b59deecbc2d7b2dce5cd06d2e4',
    'include/linux/usb/typec_altmode.h': '29807a97f847cdb359f743d70b075085bd92f2570a68f4b7022f77ab539560a3',
    'include/linux/usb/typec_dp.h': '601bc7daf26aee18d4efce18e18af659c9b5937ca59b16f4026e7cde04ba2c50',
    'drivers/phy/phy-core.c': '391d9788ff9da26bbbd7bb6ee6dca0cabf38304def43d2b5cb4c7edbc8a38115',
    'drivers/phy/qualcomm/phy-qcom-qmp-combo.c': 'd8d7eb04e4eced14cd7e49de9617d7d535f2b095720166ed4678d50203a9f9a8',
    'include/linux/phy/phy.h': '65426bf203ce2b4b3e7cbdb0bee71426ed9d54d437af01b486563ab3661b3322',
    'drivers/gpu/drm/drm_bridge.c': 'c8d2def31f1a208f2b64dd9fe15af4dd0a9f7cf2a90b22359e0af70d9d9955a1',
    'drivers/gpu/drm/drm_probe_helper.c': '5d899eab0a18d459598f9ebf08561ab614990b4411fc5fdb4f54093c7610bcad',
    'drivers/gpu/drm/drm_edid.c': '85dbe1d5f088949a97c4e07fb484df17527ef971ab2431053595ebb42dbd4552',
    'drivers/gpu/drm/display/drm_bridge_connector.c': '592fd91eebb5b2050099d2f4a068aedc652d24a64a6c2d1126b3683702bf2f49',
    'drivers/gpu/drm/bridge/aux-hpd-bridge.c': 'ed72fe887dff7a108d0bfe2fe1f5c2623cc0b97895ec149a383abf388715db58',
    'drivers/gpu/drm/bridge/aux-bridge.c': 'ccd7e9d71cf2190647d5cd0b60137c54036bc748561ba99926b7838bddb276dc',
    'drivers/gpu/drm/msm/dp/dp_drm.c': '7a77a5102171883ff3fbf2b776e24f3903f08776ead127b5a58bfb0c09b84b91',
    'drivers/gpu/drm/msm/dp/dp_aux.c': 'fe62c2a8c4ee891ba3a912f2ff2ed7c3f7fb3c94490c6305c141470c5fb3021f',
    'drivers/gpu/drm/msm/dp/dp_reg.h': 'e01b9661ed1a7cc5e20999990f9922e17e9e41c253c061c1abe52e1890e501bc',
    'drivers/gpu/drm/msm/dp/dp_link.h': '57d11f78fbd4e2a461b45d7a5d00e17372960c77ff9d51af5b787e5028eb7a0b',
    'drivers/gpu/drm/msm/dp/dp_link.c': '27e3ba1fd6a0adf9f82e02d18ea86b75048ef5d3cff7e5b2cb9a751416506435',
    'drivers/gpu/drm/msm/dp/dp_panel.c': '54dad3796f0ccf7a087d10dda1f5c04637c86b7ddd234fd3d8a6aaaf32d0d0e8',
    'drivers/base/power/main.c': 'fcc83d8fa6be034ab1a6a420da209a4becdb8039d4c8005bcd4417a551e1b1ea',
    'include/drm/display/drm_dp_helper.h': '302830595c4ade35a877d48e2347335735fb033edeb52971c530e5be6c1234f9',
    'drivers/base/power/runtime.c': '8e506366e856bb42b53b2e96608e14f764038064f7536759ee9d808d0b779ced',
    'include/linux/pm_runtime.h': '1438ecfadd7cad95fdb9c7c0df23e2f2c380b1d854aed3a65c9ceaf52db905bb',
    'include/drm/display/drm_dp.h': 'c16caea8a4bd02c2fcffe1f60f4c516ec81e28189088fce9ecafd4b6e048af9a',
    'drivers/gpu/drm/display/drm_dp_helper.c': 'ca8c3a83ed612c6f8f931a81966628b8d2bfcbaf1902ef8d34a40b38cf7deb7f',
}


def function(src, name):
    m = re.search(rf'^(?:static )?(?:inline )?(?:int|void|bool|u8|u32|ssize_t|enum drm_connector_status)\s+'
                  rf'{name}\([^;{{]+\n\{{', src, re.MULTILINE)
    if not m:
        raise ValueError(f'missing {name}')
    return src[m.start():src.index('\n}', m.end()) + 2]


def training_helpers(files):
    # The order *between* devices is one observed schedule, not a DPM invariant.
    if ('pm_runtime_get_noresume(dev);' not in function(files['main.c'], 'device_prepare')
            or not function(files['main.c'], 'device_complete').endswith('pm_runtime_put(dev);\n}')):
        raise ValueError('review DPM prepare and complete holds')
    # Keep multiline LTTPR register and lane masks, but no unrelated headers.
    for path in ('drm_dp.h', 'dp_link.h', 'drm_dp_helper.c'):
        for line in files[path].replace('\\\n', ' ').splitlines():
            if re.match(r'#\s*define\s+(?:AUX_RETRY_INTERVAL|__DP_LTTPR[12]_BASE|DP_(?:'
                        r'(?:ADJUST_|TRAIN_|TRAINING_|128B132B_TRAINING_|LINK_BW_|ALTERNATE_SCRAMBLER_|'
                        r'LANE_COUNT_|LANE0_1_STATUS|LTTPR_|EDP_CONFIGURATION_|LINK_CAP_)\w*|'
                        r'PHY_LTTPR|LINK_RATE_SET|LINK_SCRAMBLING_DISABLE|SPREAD_AMP_0_5|SET_ANSI_8B10B|'
                        r'DOWNSPREAD_CTRL|DPCD_REV_1[34]|MAX_LANE_COUNT|MAX_DOWNSPREAD|TPS[34]_SUPPORTED|'
                        r'SINK_STATUS|INTERLANE_ALIGN_DONE|CHANNEL_EQ_BITS|LANE_(?:CR_DONE|CHANNEL_EQ_DONE|'
                        r'SYMBOL_LOCKED)))\b', line):
                yield line.partition('/*')[0].rstrip()
    # rc4 uses int transfer results, size_t lengths and unsigned lane counts.
    yield '#pragma GCC diagnostic push'
    yield '#pragma GCC diagnostic ignored "-Wsign-compare"'
    for path, funcs in (
        ('phy-core.c', 'phy_pm_runtime_get_sync phy_pm_runtime_put'),
        ('drm_dp_helper.c', ('dp_link_status dp_get_lane_status drm_dp_channel_eq_ok drm_dp_clock_recovery_ok '
                             'drm_dp_get_adjust_request_voltage drm_dp_get_adjust_request_pre_emphasis '
                             'drm_dp_link_rate_to_bw_code drm_dp_dpcd_access drm_dp_dpcd_probe '
                             'dpcd_access_needs_probe drm_dp_dpcd_read drm_dp_dpcd_write')),
        ('drm_dp_helper.h', ('drm_dp_dpcd_readb drm_dp_dpcd_read_data drm_dp_dpcd_read_byte drm_dp_dpcd_writeb '
                             'drm_dp_tps3_supported drm_dp_tps4_supported drm_dp_alternate_scrambler_reset_cap')),
        ('drm_dp_helper.c', ('drm_dp_dpcd_read_phy_link_status __8b10b_clock_recovery_delay_us '
                             '__8b10b_channel_eq_delay_us __128b132b_channel_eq_delay_us __read_delay '
                             'drm_dp_read_clock_recovery_delay drm_dp_read_channel_eq_delay')),
        ('dp_link.c', 'msm_dp_link_adjust_levels msm_dp_link_reset_phy_params_vx_px'),
        ('dp_ctrl.c', ('msm_dp_aux_link_configure msm_dp_ctrl_set_vx_px msm_dp_ctrl_update_phy_vx_px '
                       'msm_dp_ctrl_train_pattern_set msm_dp_ctrl_link_train_1 msm_dp_ctrl_clear_training_pattern '
                       'msm_dp_ctrl_link_train_2 msm_dp_ctrl_link_train_1_2 msm_dp_ctrl_link_train '
                       'msm_dp_ctrl_setup_main_link')),
    ):
        for name in funcs.split():
            yield function(files[path], name)
    yield '#pragma GCC diagnostic pop'


def extract(files):
    dp = files['dp_display.c']
    drm = files['dp_drm.c']
    bridge = files['drm_bridge_connector.c']
    aux = files['aux-hpd-bridge.c']
    # Exercise the actual last-provider selection, not a hardcoded detect
    # followed by a direct call to the MSM plug handler.
    start = bridge.index('drm_for_each_bridge_in_chain(encoder, bridge) {')
    end = bridge.index('if (bridge->ops & DRM_BRIDGE_OP_HDMI)', start)
    flags = drm.index('if (!msm_dp_display->is_edp) {', drm.index('int msm_dp_bridge_init('))
    if ('data->bridge.ops = DRM_BRIDGE_OP_HPD;' not in aux or 'bridge.ops =' in files['aux-bridge.c']
            or 'link = devm_kzalloc_obj(dev, *link);' not in files['dp_link.c']
            or 'SET_SYSTEM_SLEEP_PM_OPS(pm_runtime_force_suspend,' not in dp
            or 'pm_runtime_force_resume)' not in dp):
        raise ValueError('review bridge ops, initial sink count and system PM')
    yield dp[dp.index('enum {\n\tISR_DISCONNECTED'):dp.index('struct msm_dp_display_private {')]
    ctrl = files['dp_ctrl.c']
    qmp = files['phy-qcom-qmp-combo.c']
    cfg = qmp[qmp.index('static const struct qmp_phy_cfg x1e80100_usb3dpphy_cfg = {'):]
    if ('qmp_v4_configure_dp_phy' not in cfg[:cfg.index('\n};')]
            or 'pm_runtime_forbid(dev);' not in qmp
            or not all(re.search(rf'\bint\s+{key}_count;', files['phy.h']) for key in ('power', 'init'))):
        raise ValueError('review X1E combo PHY callbacks, runtime defaults and signed counters')
    yield ctrl[ctrl.index('enum {\n\tDP_TRAINING_NONE'):ctrl.index('struct msm_dp_tu_calc_input {')]
    for path, anchor in (
        ('drm_dp.h', 'enum drm_dp_phy {'),
        ('dp_aux.c', 'enum msm_dp_aux_err {'), ('typec.h', 'enum typec_orientation {'),
        ('typec_altmode.h', 'enum {\n\tTYPEC_STATE_SAFE'), ('typec_altmode.h', 'enum {\n\tTYPEC_MODE_USB2'),
        ('typec_dp.h', 'enum {\n\tTYPEC_DP_STATE_A'), ('typec_dp.h', 'enum {\n\tDP_PIN_ASSIGN_A'),
    ):
        src = files[path]
        pos = src.index(anchor)
        yield src[pos:src.index('\n};', pos) + 3]
    if ('aux->msm_dp_aux.dev = dev;' not in files['dp_aux.c']
            or 'aux->msm_dp_aux.transfer = msm_dp_aux_transfer;' not in files['dp_aux.c']
            or 'dp->aux = msm_dp_aux_get(dev, phy,' not in dp):
        raise ValueError('review AUX runtime-PM device and callback')
    for path in ('drm_dp.h', 'dp_reg.h', 'dp_link.h', 'pm_runtime.h', 'dp_aux.c',
                 'typec_altmode.h', 'typec_dp.h', 'pmic_glink_altmode.c'):
        for line in files[path].splitlines():
            if re.match(r'#\s*define\s+(?:DP_(?:DPCD_REV(?:_11)?|DOWNSTREAMPORT_PRESENT|DWN_STRM_PORT_PRESENT|'
                        r'SINK_COUNT|GET_SINK_COUNT|RECEIVER_CAP_SIZE|TEST_LINK_\w+|LINK_STATUS_UPDATED|'
                        r'LANE_ALIGN_STATUS_UPDATED|DOWNSTREAM_PORT_STATUS_CHANGED|DP_HPD_STATE_STATUS_BITS_\w+)|'
                        r'REG_DP_(?:DP_HPD_INT_STATUS|MAINLINK_CTRL|STATE_CTRL|PHY_CTRL|SW_RESET|HW_VERSION)|'
                        r'DP_(?:PHY_CTRL_SW_RESET(?:_PLL)?|SW_RESET|MAINLINK_CTRL_ENABLE|STATE_CTRL_SEND_VIDEO|'
                        r'LINK_STATUS_SIZE|AUX_(?:I2C|NATIVE)_\w+|STATUS_(?:ENABLED|HPD_STATE|IRQ_HPD)|'
                        r'CONF_SET_PIN_ASSIGN)|TYPEC_MODAL_STATE|USB_TYPEC_DP_SID|MUX_CTRL_STATE_\w+|'
                        r'MAX_AUX_RETRIES|ALTMODE_PAN_ACK|RPM_(?:GET_PUT|ASYNC)|DS_PORT_STATUS_CHANGED)\b', line):
                yield line.partition('/*')[0].rstrip()
    yield '#include "model.h"'
    dp_types = files['typec_dp.h']
    pos = dp_types.index('struct typec_displayport_data {')
    yield dp_types[pos:dp_types.index('\n};', pos) + 3]
    yield ('static void select_bridges(struct drm_bridge_connector *bridge_connector, struct drm_encoder *encoder, '
           'struct drm_connector *connector) {\n' + bridge[start:end] + '}\n}')
    yield ('static void msm_ops(struct msm_dp *msm_dp_display, struct drm_bridge *bridge) {\n'
           + drm[flags:drm.index('rc = devm_drm_bridge_add', flags)] + '}')
    ops = drm[drm.index('static const struct drm_bridge_funcs msm_dp_bridge_ops = {'):]
    for name, funcs in (
        ('runtime.c', ('rpm_drop_usage_count __pm_runtime_idle __pm_runtime_resume pm_runtime_need_not_resume '
                      'pm_runtime_force_suspend pm_runtime_force_resume')),
        ('pm_runtime.h', ('pm_runtime_get_noresume pm_runtime_put_noidle pm_runtime_get_sync pm_runtime_get_active '
                         'pm_runtime_resume_and_get pm_runtime_put_sync pm_runtime_put')),
        ('drm_dp_helper.c', 'drm_dp_read_sink_count_cap drm_dp_read_sink_count'),
        ('drm_edid.c', 'drm_edid_connector_add_modes'),
        ('dp_aux.c', ('msm_dp_aux_enable_xfers msm_dp_aux_is_link_connected msm_dp_aux_init '
                      'msm_dp_aux_deinit msm_dp_aux_transfer')),
        ('phy-qcom-qmp-combo.c', ('qmp_combo_dp_configure qmp_combo_com_init qmp_combo_com_exit '
                                  'qmp_combo_dp_init qmp_combo_dp_exit qmp_combo_dp_power_on qmp_combo_dp_power_off '
                                  'qmp_combo_usb_power_off qmp_combo_usb_init qmp_combo_usb_exit '
                                  'qmp_combo_reconfigure_phy qmp_combo_typec_mux_set qmp_combo_typec_switch_set')),
        ('phy-core.c', 'phy_init phy_exit phy_power_on phy_power_off phy_configure'),
        ('dp_ctrl.c', ('msm_dp_ctrl_reset msm_dp_ctrl_mainlink_disable msm_dp_ctrl_link_rate_down_shift '
                       'msm_dp_ctrl_link_lane_down_shift msm_dp_ctrl_core_clk_enable msm_dp_ctrl_core_clk_disable '
                       'msm_dp_ctrl_link_clk_enable msm_dp_ctrl_link_clk_disable msm_dp_ctrl_enable_mainlink_clocks '
                       'msm_dp_ctrl_phy_reset msm_dp_ctrl_phy_init msm_dp_ctrl_phy_exit '
                       'msm_dp_ctrl_reinitialize_mainlink msm_dp_ctrl_deinitialize_mainlink '
                       'msm_dp_ctrl_on_pixel_clk msm_dp_ctrl_off_pixel_clk msm_dp_ctrl_on_link '
                       'msm_dp_ctrl_link_retrain msm_dp_ctrl_prepare_stream_on msm_dp_ctrl_on_stream '
                       'msm_dp_ctrl_reinit_phy msm_dp_ctrl_off_link')),
        ('dp_panel.c', 'msm_dp_panel_read_link_caps'),
        ('dp_link.c', ('msm_dp_link_parse_sink_status_field msm_dp_link_process_ds_port_status_change '
                      'msm_dp_link_process_request')),
        ('dp_display.c', ('msm_dp_display_process_hpd_high msm_dp_display_host_phy_init msm_dp_display_host_phy_exit '
                         'msm_dp_display_host_init msm_dp_display_host_deinit msm_dp_hpd_plug_handle '
                         'msm_dp_display_handle_plugged_change msm_dp_hpd_unplug_handle msm_dp_irq_hpd_handle '
                         'msm_dp_display_prepare_link msm_dp_display_enable msm_dp_display_disable msm_dp_display_get_modes '
                         'msm_dp_bridge_detect msm_dp_pm_runtime_suspend msm_dp_pm_runtime_resume '
                         'msm_dp_display_atomic_enable msm_dp_display_atomic_disable msm_dp_display_unprepare '
                         'msm_dp_display_atomic_post_disable msm_dp_bridge_hpd_enable msm_dp_bridge_hpd_disable '
                         'msm_dp_bridge_hpd_notify')),
        ('dp_drm.c', 'msm_dp_bridge_get_modes'),
        ('drm_bridge.c', 'drm_bridge_hpd_enable drm_bridge_hpd_disable drm_bridge_hpd_notify'),
        ('aux-hpd-bridge.c', 'drm_aux_hpd_bridge_notify'),
        ('drm_bridge_connector.c', ('drm_bridge_connector_hpd_notify drm_bridge_connector_handle_hpd '
                                   'drm_bridge_connector_hpd_cb drm_bridge_connector_enable_hpd '
                                   'drm_bridge_connector_disable_hpd drm_bridge_connector_detect_ctx '
                                   'drm_bridge_connector_get_modes')),
        ('drm_probe_helper.c', 'detect_connector_status'),
        ('ps883x.c', 'ps883x_sw_set ps883x_retimer_set'),
        ('pmic_glink_altmode.c', ('pmic_glink_altmode_enable_dp pmic_glink_altmode_enable_usb '
                                 'pmic_glink_altmode_safe pmic_glink_altmode_worker')),
    ):
        for f in funcs.split():
            if f == 'msm_dp_aux_transfer':
                # rc4 compares msg->size (size_t) against positive int limits.
                yield '#pragma GCC diagnostic push'
                yield '#pragma GCC diagnostic ignored "-Wsign-compare"'
            yield function(files[name], f)
            if f == 'msm_dp_aux_transfer':
                yield '#pragma GCC diagnostic pop'
    yield ('static const struct drm_bridge_funcs msm_ops_table = {\n'
           + ops[ops.index('.get_modes'):ops.index('.debugfs_init')] + '};')


def run(kernel, variant, fixture, resources, training):
    files = {}
    for path, digest in (PINS | {DISPLAY: VARIANTS[variant]}).items():
        raw = (kernel / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f'review {path}')
        files[Path(path).name] = raw.decode()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        model, main = fixture.read_text().split('/* Insert pinned helpers here. */')
        (out / 'model.h').write_text(model + resources.read_text())
        (out / 'training-kernel.h').write_text('\n'.join(training_helpers(files)) + '\n')
        (out / 'training.h').write_text(training.read_text())
        (out / 'replay.c').write_text('\n'.join(extract(files)) + '\n' + main)
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-UNDEBUG',
                        f'-DGUARD={int(variant == "c354a5ff")}', f'-DSHARE={int(variant == "one-ref")}',
                        f'-DSKIP={int(variant == "190629f1")}', 'replay.c', '-o', 'replay'], cwd=out, check=True)
        subprocess.run(['./replay'], cwd=out, check=True)


if __name__ == '__main__':
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]))
