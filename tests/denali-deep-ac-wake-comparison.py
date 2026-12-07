#!/usr/bin/env python3
"""Exercise the actual candidate decision functions with host C fixtures.

Pass an already patched source tree. This does not model firmware, irqchip
registers, kernel PM ordering, GLINK transport or queue delivery.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def extract(path, name):
    source = path.read_text()
    match = re.search(rf'^static (?:bool|int) {name}\([^\n]*\)\n\{{\n.*?^\}}',
                      source, re.M | re.S)
    if not match:
        raise ValueError(f'missing function {name} in {path}')
    return match.group()


def main():
    src = Path(sys.argv[1])
    glink = src / 'drivers/rpmsg/qcom_glink_smem.c'
    pmic = src / 'drivers/soc/qcom/pmic_glink.c'
    body = '\n'.join([extract(glink, 'denali_glink_suspend_noirq'),
                      extract(glink, 'denali_glink_resume_noirq'),
                      extract(pmic, 'pmic_glink_is_response')])
    prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
struct device { int dummy; };
struct qcom_glink_smem { struct device dev; int irq; bool compare, irq_masked; };
struct pmic_glink_hdr { unsigned owner, type, opcode; };
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define PMIC_GLINK_OWNER_BATTMGR 32778
#define PMIC_GLINK_REQ_RESP 1
#define PM_SUSPEND_MEM 3
#define dev_warn(...) ((void)0)
#define dev_info(...) ((void)0)
#define le32_to_cpu(x) (x)
static int pm_suspend_target_state, depth, replay, fail_replay;
static void disable_irq(int irq) { assert(irq == 246 && depth == 0); depth++; }
static void enable_irq(int irq) { assert(irq == 246 && depth == 1); depth--; }
static int generic_handle_irq_safe(int irq) {
    assert(irq == 246 && depth == 0); replay++; return fail_replay;
}
'''
    cases = r'''
int main(void) {
    struct qcom_glink_smem s = { .irq = 246 };
    struct pmic_glink_hdr h = { .owner = 32778, .type = 2, .opcode = 0x04 };
    assert(pmic_glink_is_response(true, &h));
    assert(!pmic_glink_is_response(false, &h));
    h.type = 1; h.opcode = 0x07;
    assert(!pmic_glink_is_response(true, &h));
    h.opcode = 0x01;
    assert(pmic_glink_is_response(true, &h));
    h.owner = 32779; h.type = 2;
    assert(!pmic_glink_is_response(true, &h));
    h.type = 1;
    assert(pmic_glink_is_response(true, &h));

    pm_suspend_target_state = PM_SUSPEND_MEM;
    assert(!denali_glink_suspend_noirq(&s.dev) && !depth);
    assert(!denali_glink_resume_noirq(&s.dev) && !replay);
    s.compare = true;
    pm_suspend_target_state = 1;
    assert(!denali_glink_suspend_noirq(&s.dev) && !depth);
    pm_suspend_target_state = PM_SUSPEND_MEM;
    assert(!denali_glink_suspend_noirq(&s.dev) && s.irq_masked && depth == 1);
    pm_suspend_target_state = 0; /* unwind after an aborted entry */
    assert(!denali_glink_resume_noirq(&s.dev) && !s.irq_masked && !depth && replay == 1);
    assert(!denali_glink_resume_noirq(&s.dev) && replay == 1);
    pm_suspend_target_state = PM_SUSPEND_MEM;
    fail_replay = -1;
    assert(!denali_glink_suspend_noirq(&s.dev) && depth == 1);
    assert(!denali_glink_resume_noirq(&s.dev) && !depth && replay == 2);
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as directory:
        c, exe = Path(directory) / 'check.c', Path(directory) / 'check'
        c.write_text(prefix + body + '\n' + cases)
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', str(c), '-o', str(exe)],
                       check=True)
        subprocess.run([str(exe)], check=True)
    print('Candidate decision functions: classification and masked-depth fixtures passed')


if __name__ == '__main__':
    main()
