"""Replay one Denali USB2 root, the DWC3 host and its two nested PHYs offline."""

import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPEATER = 'drivers/phy/qualcomm/phy-qcom-eusb2-repeater.c'
VERSIONS = {
    'daily': 'bac786ffcc2527bcbc60d9fed72f87d6bb6447808c07519a5dca26a28889b073',
    'a6d71ecf': '43afcea0b5ec4a64db552891a41fc654dee19e3b01debde7cc006838d90a5874',
}
PINS = {
    'drivers/phy/phy-core.c': '391d9788ff9da26bbbd7bb6ee6dca0cabf38304def43d2b5cb4c7edbc8a38115',
    'drivers/phy/phy-snps-eusb2.c': '7dff1f217ea55941ad09165af412ce29e28002cf0ef5b76e67b494d4934310ce',
    'drivers/regulator/core.c': 'ca092fec3b3a47ede7add92ed28362b8d75b4a8866e74bc3415e962ad14284b1',
    'drivers/usb/core/driver.c': 'ca3d84e8b90b6bacd471107f4566ed3677c8cdf84f91c1b0a10225d1d89bda86',
    'drivers/usb/core/generic.c': '9bb92cd02dcd6762f07106db3670c5c6c8ce158e0fab59812ab6cca31295991d',
    'drivers/usb/core/hcd.c': 'd6e9054bc5f47236ed122b3ac8b24e9107dda9fafcb22040d73ec3191b7ad917',
    'drivers/usb/core/hub.c': '2ae3cf1962375e008934fb7079a517e9c695ff1a78e324b10b00e6bc8b256c41',
    'drivers/usb/core/phy.c': '7ea6e747f39016652dbff0cce678cec61ad6e833c237d4e8e92883440ee135bd',
    'drivers/usb/dwc3/core.c': 'e80512670d61d2408bfa3678687aab610f8eeed7845290f3ebfd005dfcb07bf8',
    'drivers/usb/dwc3/core.h': 'd32673951c7749607131af3bcc02120c0b783fd36c6539d36e5a090ef3765191',
    'drivers/usb/dwc3/dwc3-qcom.c': '1550c5cf584c05b8074c85e31b4dbb96c67c81361ac036fd924d9ba7ec10672e',
    'drivers/usb/dwc3/host.c': 'ce8b598e9974097dfa3318afc51188d40c0ed6c5d7ace1ea1fa1711765edd01c',
    'drivers/usb/host/xhci-plat.c': '071c1e24e13f378d398a77d184f5944947f6c78aca75a5439cb6c6d5350000f6',
    'include/linux/phy/phy.h': '65426bf203ce2b4b3e7cbdb0bee71426ed9d54d437af01b486563ab3661b3322',
}


def function(src, name):
    m = re.search(rf'^(?:static )?(?:int|void|bool) {name}\([^;{{]+\n\{{', src, re.MULTILINE)
    if not m:
        raise ValueError(f'missing {name}')
    return src[m.start():src.index('\n}', m.end()) + 2]


def section(src, start, stop='\n};'):
    i = src.index(start)
    return src[i:src.index(stop, i) + len(stop)]


def extract(files, dest):
    def functions(path, *names):
        return '\n\n'.join(function(files[path], n) for n in names)

    def emit(name, *parts):
        (dest / f'{name}.inc').write_text('\n\n'.join(parts) + '\n')

    rptr, snps = files[REPEATER], files['drivers/phy/phy-snps-eusb2.c']
    glue = 'drivers/usb/dwc3/dwc3-qcom.c'
    core = 'drivers/usb/dwc3/core.c'
    hcd = 'drivers/usb/core/hcd.c'
    driver = 'drivers/usb/core/driver.c'
    # The simulated roothub has only the successfully resolved, named USB2
    # PHY. Do not confuse xhci-plat's legacy usb-phy lookup with this one.
    if ('xhci-skip-phy-init-quirk' in files['drivers/usb/dwc3/host.c']
            or 'xhci-skip-phy-init-quirk' not in files['drivers/usb/host/xhci-plat.c']
            or 'usb_phy_roothub_add_phy_by_name(dev, "usb2-phy"' not in files['drivers/usb/core/phy.c']
            or 'intf->needs_remote_wakeup = 1;' not in files['drivers/usb/core/hub.c']
            or 'phy_set_mode(' in function(files[core], 'dwc3_core_init')):
        raise ValueError('review host and hub assumptions')
    emit('types', section(files['include/linux/phy/phy.h'], 'enum phy_mode {'),
         section(rptr, '#define EUSB2_RPTR_STATUS', 'static const char * const pm8550b_vreg_l[] = {\n\t"vdd18", "vdd3",\n};'),
         section(rptr, 'static const struct eusb2_repeater_init_tbl_reg smb2360_init_tbl'),
         section(rptr, 'static const struct eusb2_repeater_cfg smb2360_eusb2_cfg'),
         section(snps, 'static const char * const eusb2_hsphy_vreg_names', 'const struct snps_eusb2_phy_drvdata *data;\n};'),
         *(line for path in (glue, 'drivers/usb/dwc3/core.h') for line in files[path].splitlines()
           if re.match(r'#define (?:PWR_EVNT_LPM_(?:IN|OUT)_L2_MASK|DWC3_GUSB[23]\w+_(?:SUSPHY|ENBLSLPM))\s', line)))
    emit('phy', functions('drivers/regulator/core.c', 'regulator_bulk_enable_async', 'regulator_bulk_enable',
                           'regulator_bulk_disable'),
         functions('drivers/phy/phy-core.c', 'phy_init', 'phy_exit', 'phy_power_on', 'phy_power_off', 'phy_set_mode_ext'),
         functions(REPEATER, 'eusb2_repeater_init', 'eusb2_repeater_set_mode', 'eusb2_repeater_exit', 'eusb2_repeater_remove'),
         section(rptr, 'static const struct phy_ops eusb2_repeater_ops'),
         functions('drivers/phy/phy-snps-eusb2.c', 'snps_eusb2_hsphy_init', 'snps_eusb2_hsphy_set_mode',
                   'snps_eusb2_hsphy_exit'), section(snps, 'static const struct phy_ops snps_eusb2_hsphy_ops'))
    # Stop before bus registration. Allocation is a fixture, but use the actual
    # primary/shared skip decision, init, SS-mode fallback and power-on calls.
    add = function(files[hcd], 'usb_add_hcd')
    admission = add[add.index('int skip_phy_initialization;'):add.index('\n\tdev_info(')]
    emit('hub', functions('drivers/usb/core/phy.c', *('usb_phy_roothub_' + op for op in (
             'init', 'exit', 'set_mode', 'power_on', 'power_off', 'suspend', 'resume'))),
         'static int add_phy(struct usb_hcd *hcd) {\n\tint retval;\n\t' + admission +
         '\n\treturn 0;\nerr_usb_phy_roothub_power_on:\n\tusb_phy_roothub_exit(hcd->phy_roothub);\n\treturn retval;\n}',
         functions(hcd, 'hcd_bus_suspend', 'hcd_bus_resume'),
         functions('drivers/usb/core/generic.c', 'usb_generic_driver_suspend', 'usb_generic_driver_resume'),
         functions(driver, 'usb_suspend_both', 'usb_resume_both', 'autosuspend_check', 'usb_runtime_suspend',
                   'usb_runtime_resume', 'choose_wakeup', 'usb_suspend', 'usb_resume'))
    emit('host', functions(core, 'dwc3_enable_susphy', 'dwc3_phy_init', 'dwc3_phy_exit', 'dwc3_phy_power_on',
                           'dwc3_phy_power_off', 'dwc3_core_exit', 'dwc3_core_init_for_resume', 'dwc3_suspend_common',
                           'dwc3_resume_common', 'dwc3_pm_suspend', 'dwc3_pm_resume'),
         functions(glue, 'dwc3_qcom_is_host', 'dwc3_qcom_suspend', 'dwc3_qcom_resume',
                   'dwc3_qcom_pm_suspend', 'dwc3_qcom_pm_resume'))


def run(kernel, version, fixture):
    sources = {}
    for path, digest in (PINS | {REPEATER: VERSIONS[version]}).items():
        raw = (kernel / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f'review {path}')
        sources[path] = raw.decode()
    with tempfile.TemporaryDirectory() as temp:
        extract(sources, Path(temp))
        exe = Path(temp) / 'eusb2'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-UNDEBUG',
                        f'-DUPSTREAM={int(version != "daily")}', '-I', temp, fixture, '-o', exe], check=True)
        subprocess.run([exe], check=True)


if __name__ == '__main__':
    run(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
