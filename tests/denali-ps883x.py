"""Replay the pinned retimer lifecycle and RPMh single-request cache without hardware."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DRIVER = 'drivers/usb/typec/mux/ps883x.c'
CLOCK = 'drivers/clk/qcom/clk-rpmh.c'
CACHE = 'drivers/soc/qcom/rpmh.c'
TCS = 'include/soc/qcom/tcs.h'
BINDINGS = 'include/dt-bindings/clock/qcom,rpmh.h'
BOARD = 'arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi'
GLINK = 'drivers/soc/qcom/pmic_glink_altmode.c'
STAGES = ('rc4', 'usb-next', 'cleanup', 'idle-xo')


def section(source, start, end='\n}'):
    if source.count(start) != 1:
        raise ValueError(f'recheck kernel anchor: {start}')
    i = source.index(start)
    return source[i:source.index(end, i) + len(end)]


def clocks(clk, cache, tcs, ids, board, glink):
    table = section(clk, 'static struct clk_hw *x1e80100_rpmh_clocks[] = {', '\n};')
    vrms = []
    for number, bus, index in ((3, 3, 10), (4, 7, 19)):
        symbol = f'RPMH_RF_CLK{number}'
        node = section(section(board, f'&i2c{bus} {{', '\n};'), 'typec-mux@8 {', '\n\t};')
        # The clock's VRM enable command does not represent the GPIO rails.
        for rail, supplies in (('1p15', ('vdd', 'vddar', 'vddat')),
                               ('1p8', ('vddio',)), ('3p3', ('vdd33', 'vdd33-cap'))):
            label = f'vreg_rtmr{number - 3}_{rail}'
            fixed = section(board, f'\t{label}: regulator-', '\n\t};')
            if ('compatible = "regulator-fixed";' not in fixed or 'gpio = <&' not in fixed
                    or any(node.count(f'{s}-supply = <&{label}>;') != 1 for s in supplies)):
                raise ValueError(f'recheck GPIO supply mapping: {label}')
        for prop in ('compatible = "parade,ps8830";', f'clocks = <&rpmhcc {symbol}>;',
                     'orientation-switch;', 'retimer-switch;'):
            if node.count(prop) != 1:
                raise ValueError(f'check i2c{bus} retimer wiring: {prop}')
        for suffix, peer, n in (('', '', index), ('_A', '_ao', index + 1)):
            if (not re.search(rf'^#define\s+{symbol}{suffix}\s+{n}$', ids, re.MULTILINE)
                    or not re.search(rf'\[{symbol}{suffix}\]\s*= &clk_rpmh_clk{number}_a2{peer}\.hw,', table)):
                raise ValueError(f'check {symbol}{suffix} clock mapping')
        vrms.append(section(clk, f'DEFINE_CLK_RPMH_VRM(clk{number}, _a2,', ';'))
    if ('res_addr = cmd_db_read_addr(rpmh_clk->res_name);' not in clk
            or 'rpmh_clk->res_addr += res_addr;' not in clk):
        raise ValueError('recheck clock resource address')
    worker = section(glink, 'static void pmic_glink_altmode_worker(')
    orient = worker.index('typec_switch_set(alt_port->typec_switch, alt_port->orientation);')
    for func, mode in (('safe', 'SAFE'), ('enable_usb', 'USB')):
        name = f'pmic_glink_altmode_{func}('
        body = section(glink, 'static void ' + name)
        notify = body.index('typec_retimer_set(port->typec_retimer, &port->retimer_state);')
        if (worker.index(name) < orient or not all(
                f'port->retimer_state.{field};' in body[:notify]
                for field in ('alt = NULL', 'data = NULL', f'mode = TYPEC_STATE_{mode}'))):
            raise ValueError(f'recheck GLINK notification order: {mode}')
    return {
        'types': '\n'.join(section(src, key, '\n};') for src, key in (
            (tcs, 'enum rpmh_state {'), (tcs, 'struct tcs_cmd {'), (tcs, 'struct tcs_request {'),
            (cache, 'struct cache_req {'), (clk, 'struct clk_rpmh {'))),
        'cache': '\n'.join(section(cache, name) for name in (
            'static struct cache_req *__find_req(', 'static struct cache_req *cache_rpm_request(',
            'static int __rpmh_write(', 'static int is_req_valid(', 'int rpmh_flush(')),
        'clock': '\n'.join([section(clk, '#define CLK_RPMH_VRM_EN_OFFSET', '\n'),
                            section(clk, '#define __DEFINE_CLK_RPMH(', '\n\n'),
                            section(clk, '#define DEFINE_CLK_RPMH_VRM(', '\n\n'), *vrms,
                            section(clk, 'static inline struct clk_rpmh *to_clk_rpmh(',
                                    'clk_rpmh_aggregate_state_send_command(c, false);\n\tmutex_unlock(&rpmh_clk_lock);\n};')]),
    }


def run(name, fragments, stage=0):
    with tempfile.TemporaryDirectory() as tmp:
        for key, value in fragments.items():
            (Path(tmp) / (key + '.inc')).write_text(value + '\n')
        exe = Path(tmp) / name
        subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-UNDEBUG', f'-DSTAGE={stage}', '-I', tmp,
                        Path(__file__).with_name(f'denali-ps883x-{name}.c'), '-o', exe], check=True)
        subprocess.run([exe], check=True)


def replay(driver, stage):
    end = section(driver, 'static void ps883x_retimer_remove(')
    body = section(driver, '#define REG_USB_PORT_CONN_STATUS_0', end)
    if re.search(r'\.pm\s*=|SET_SYSTEM_SLEEP_PM_OPS|pm_runtime_', driver):
        raise ValueError('recheck new PM hooks')
    run('lifecycle', {'driver': body}, STAGES.index(stage))


if __name__ == '__main__':
    source, version = sys.argv[1:]
    root = Path(source)
    if version == 'rpmh':
        run('rpmh', clocks(*[(root / key).read_text() for key in (CLOCK, CACHE, TCS, BINDINGS, BOARD, GLINK)]))
    else:
        replay((root / DRIVER).read_text(), version)
