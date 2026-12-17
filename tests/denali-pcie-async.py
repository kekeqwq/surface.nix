"""Compile the candidate's gate and rc4 PM scheduling/wait helpers in userspace."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path


def function(source, name):
    match = re.search(rf'^(?:static )?(?:inline )?(?:bool|int|void)\s+{name}\([^);]*\)\n\{{',
                      source, re.MULTILINE)
    if not match:
        raise ValueError(f'missing {name}')
    return source[match.start():source.index('\n}', match.end()) + 2]


def extract(root):
    device = (root / 'include/linux/device.h').read_text()
    ids = (root / 'include/linux/pci_ids.h').read_text()
    core = (root / 'drivers/base/core.c').read_text()
    pm = (root / 'drivers/base/power/main.c').read_text()
    callback = (root / 'drivers/pci/controller/dwc/pcie-qcom.c').read_text()
    yield from (line for line in device.splitlines() if line.startswith('#define DL_FLAG_'))
    yield from (line for line in ids.splitlines()
                if line.startswith(('#define PCI_VENDOR_ID_QCOM\t', '#define PCI_CLASS_NETWORK_OTHER\t')))
    yield core[core.index('#define DL_MARKER_FLAGS'):core.index('bool device_link_flag_is_sync_state_only(')]
    yield function(core, 'device_link_flag_is_sync_state_only')
    yield function(device, 'device_enable_async_suspend')
    yield function((root / 'drivers/base/power/power.h').read_text(), 'device_pm_initialized')
    yield function(callback, 'qcom_pcie_denali_wlan_async')
    for name in ('dpm_wait', 'dpm_wait_fn', 'dpm_wait_for_children', 'dpm_wait_for_suppliers',
                 'dpm_wait_for_superior', 'dpm_wait_for_consumers', 'dpm_wait_for_subordinate',
                 'is_async', '__dpm_async', 'dpm_async_fn', 'dpm_async_with_cleanup', 'dpm_async_resume_children',
                 'dpm_async_resume_subordinate', 'dpm_async_suspend_parent', 'dpm_async_suspend_superior',
                 'dpm_clear_async_state', 'dpm_root_device', 'dpm_noirq_resume_devices'):
        yield function(pm, name)


def main(root, fixture):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / 'dpm-under-test.h').write_text('\n\n'.join(extract(root)) + '\n')
        exe = work / 'pcie'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-UNDEBUG',
                        '-I', tmp, str(fixture), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
