"""Exercise the two host post-init paths and PCI core's own link restore."""

import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DWC = 'drivers/pci/controller/dwc/'
SOURCES = {
    'drivers/pci/pci.h': '94e054663c765844b4f124b16b5f1bbe093977f17bdd649b33576a325763ea83',
    'drivers/pci/controller/pci-host-common.c': 'b445d12f745aa6fc2b47520dd6fd90050a12be76e8b7984c454e41723ff71991',
    DWC + 'pcie-designware.h': '64ca24764a4fa61a1ec2091c34e7014b608ca39e098efeb4eab71589d1a09cee',
    'drivers/pci/bus.c': '9996d68270328343be54263ab31ff174676bf35975e053fbf5a3de5e3cfd668e',
    'drivers/pci/pci.c': '0b42af5341d8a444e84514af3bb503777736fd925a7a631fd06b984e4e1138fc',
    'drivers/pci/pci-driver.c': 'c68431c7a6329c2860d7ffce9804040d5a3677be824f3d9a477802e429fb5b71',
    'drivers/pci/pcie/aspm.c': '95a393fbbfd7e49bcb40ebc77fe83404c0678a891b7b83684857c46cab784987',
    'include/uapi/linux/pci_regs.h': '51d2a1344da2a56e913e9d69b3b5d90eaaf4fb0bf96e672a5674ea819182c69b',
    DWC + 'pcie-designware-host.c': '1578359d8946f359fb80f484255e6e404d55168f1b6420f18fe2afcdbddd1297',
}


def function(source, name):
    match = re.search(rf'^(?:static )?(?:bool|int|void) {name}\([^;{{]+\n\{{', source, re.MULTILINE)
    if not match:
        raise ValueError(f'missing {name}')
    return source[match.start():source.index('\n}', match.end()) + 2]


def extract(sources, qcom):
    for line in sources['include/uapi/linux/pci_regs.h'].splitlines():
        if re.match(r'#define\s+PCI_(?:EXP_(?:DEVCTL2?|LNKCTL2?|SLTCTL2?|RTCTL|LNKCTL_ASPMC)'
                    r'|L1SS_CTL[12](?:_L1_2_MASK)?)\s+', line):
            yield line
    header = sources[DWC + 'pcie-designware.h']
    start = header.index('enum dw_pcie_ltssm {')
    yield header[start:header.index('\n};', start) + 3]
    common = 'drivers/pci/controller/pci-host-common.c'
    yield from (line for line in sources[common].splitlines() if line.startswith('#define PCI_HOST_'))
    yield from (line for line in sources['drivers/pci/pci.h'].splitlines()
                if line.startswith('#define PCIE_PME_TO_L2_TIMEOUT_US'))
    for path, names in (
        ('drivers/pci/bus.c', ('__pci_walk_bus', 'pci_walk_bus')),
        ('drivers/pci/pci.c', ('pci_pme_capable', 'pci_suspend_retains_context')),
        (common, ('__pci_host_common_d3cold_possible', 'pci_host_common_d3cold_possible')),
        ('drivers/pci/pcie/aspm.c', ('pci_save_aspm_l1ss_state', 'pci_restore_aspm_l1ss_state')),
        ('drivers/pci/pci.c', ('pci_save_pcie_state', 'pci_restore_pcie_state')),
        ('drivers/pci/pci-driver.c', ('pci_pm_default_resume_early', 'pci_pm_resume_noirq')),
        (DWC + 'pcie-designware-host.c', ('dw_pcie_suspend_noirq', 'dw_pcie_resume_noirq')),
    ):
        for name in names:
            yield function(sources[path], name)
    for name in ('qcom_pcie_enable_aspm', 'qcom_pcie_host_post_init_2_7_0', 'qcom_pcie_host_post_init',
                 'qcom_pcie_host_deinit'):
        yield function(qcom, name)


def main(root, control, fixture):
    sources = {}
    for path, digest in SOURCES.items():
        data = (root / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'review {path}')
        sources[path] = data.decode()
    daily, fixed = control.read_text(), (root / DWC / 'pcie-qcom.c').read_text()
    walk = '\tpci_walk_bus(pp->bridge->bus, qcom_pcie_enable_aspm, NULL);'
    if daily.count(walk) != 1 or fixed != daily.replace(walk, '\tif (pcie->pci->suspended)\n\t\treturn;\n\n' + walk):
        raise ValueError('expected only the upstream suspend guard')
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        for skip, src in enumerate((daily, fixed)):
            (work / 'aspm-under-test.h').write_text('\n\n'.join(extract(sources, src)) + '\n')
            exe = work / 'aspm'
            subprocess.run(['cc', '-std=gnu11', '-fno-strict-aliasing', '-Wall', '-Wextra', '-Werror',
                            '-Wno-unused-parameter', '-UNDEBUG', f'-DSKIP_WALK={skip}', '-I', temp,
                            str(fixture), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
