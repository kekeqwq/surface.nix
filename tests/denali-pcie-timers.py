"""Compile rc4 timer buckets and PCIe delay helpers; no kernel or device access."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path


def function(source, name):
    match = re.search(rf'^(?:static )?(?:inline )?(?:int|unsigned|void|signed long __sched) {name}\([^);]*\)\n\{{',
                      source, re.MULTILINE)
    if not match:
        raise ValueError(f'missing {name}')
    return source[match.start():source.index('\n}', match.end()) + 2]


def extract(read, config):
    if not re.search('^CONFIG_HZ=1000$', config, re.MULTILINE):
        raise ValueError('model requires HZ=1000')
    timer = read('kernel/time/timer.c')
    sleep = read('kernel/time/sleep_timeout.c')
    constants = read('drivers/pci/pci.h')
    common = read('drivers/pci/controller/pci-host-common.h')
    dwc = read('drivers/pci/controller/dwc/pcie-designware.c')
    qcom = read('drivers/pci/controller/dwc/pcie-qcom.c')
    wcn = read('drivers/power/sequencing/pwrseq-qcom-wcn.c')
    # Keep the modeled paths explicit: no GPIO or DWC register emulation.
    if ('expire = timeout + jiffies;' not in function(sleep, 'schedule_timeout')
            or 'usleep_range(PERST_DELAY_US, PERST_DELAY_US + 500);' not in function(qcom, '__qcom_pcie_perst_assert')
            or '.post_enable = pwrseq_qcom_wcn_pwup_delay,' not in
            wcn.split('pwrseq_qcom_wcn_wlan_target_data = {', 1)[1].split('};', 1)[0]):
        raise ValueError('recheck timer and power sequence')
    yield timer[timer.index('#define LVL_CLK_SHIFT'):timer.index('\n\n', timer.index('#define WHEEL_TIMEOUT_MAX'))]
    yield function(timer, 'calc_index')
    yield function(timer, 'calc_wheel_index')
    yield function(sleep, 'msleep')
    yield from (line for line in constants.splitlines() if line.startswith(
        ('#define PCIE_T_PVPERL_MS', '#define PCIE_RESET_CONFIG_WAIT_MS', '#define PCIE_LINK_WAIT_')))
    yield from (line for line in qcom.splitlines() if line.startswith('#define PERST_DELAY_US'))
    yield wcn[wcn.index('struct pwrseq_qcom_wcn_pdata {'):wcn.index('static void pwrseq_qcom_wcn_ensure_gpio_delay')]
    yield wcn[wcn.index('static const char *const pwrseq_wcn7850_vregs[]'):wcn.index('static int pwrseq_qcom_wcn_match_regulator')]
    yield function(wcn, 'pwrseq_qcom_wcn_pwup_delay')
    yield function(qcom, 'qcom_pcie_perst_deassert')
    yield function(common, 'pci_host_common_link_train_delay')
    yield function(dwc, 'dw_pcie_wait_for_link')


def run(read, config, fixture):
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        (work / 'timer-under-test.h').write_text('\n\n'.join(extract(read, config)) + '\n')
        exe = work / 'timers'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-UNDEBUG',
                        '-I', temp, str(fixture), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    src, configfile, test = map(Path, sys.argv[1:])
    run(lambda name: (src / name).read_text(), configfile.read_text(), test)
