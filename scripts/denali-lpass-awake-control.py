#!/usr/bin/env python3
"""One attended holder close/restore while awake; reuses the deployed guard."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('helper', type=Path)
    parser.add_argument('pw_dump')
    parser.add_argument('--attended', action='store_true', required=True)
    parser.add_argument('--trace-marker', type=Path)
    args = parser.parse_args()
    if os.geteuid() or not sys.stdin.isatty():
        parser.error('root and attended tty required')
    if not args.helper.is_absolute() or not str(args.helper).startswith('/nix/store/'):
        parser.error('use the deployed systemd-suspend helper')
    ns = runpy.run_path(str(args.helper))
    session = ns['Session']('keke', args.pw_dump)
    clocks = ('LPASS_CLK_ID_TX_CORE_MCLK', 'LPASS_CLK_ID_RX_CORE_TX_MCLK',
              'LPASS_CLK_ID_WSA_CORE_TX_MCLK', 'LPASS_CLK_ID_WSA2_CORE_TX_MCLK',
              'LPASS_HW_MACRO', 'LPASS_HW_DCODEC', 'fsgen')
    root = Path('/sys/kernel/debug/clk')
    epoch_files = [Path('/proc/sys/kernel/random/boot_id'), *(Path('/sys/power/suspend_stats') / k for k in ('success', 'fail')),
                   *(Path('/sys/class/power_supply') / k / 'online' for k in ('ADP1','qcom-battmgr-ac'))]
    epoch = [p.read_text().strip() for p in epoch_files]

    def snapshot(label):
        if [p.read_text().strip() for p in epoch_files] != epoch:
            raise RuntimeError('boot, suspend count or supply changed')
        # These sysfs reads do not acquire a runtime-PM reference.
        pm = Path('/sys/bus/platform/devices')
        devices = ('6b00000.codec', '6d44000.codec', 'sound')
        rec = dict(label=label, mono_ns=time.monotonic_ns(), pcm=session.playback_state(),
                   runtime={dev: (pm/dev/'power/runtime_status').read_text().strip()
                            for dev in devices if (pm/dev/'power/runtime_status').is_file()},
                   clocks={clk: [int((root/clk/field).read_text())
                                 for field in ('clk_prepare_count', 'clk_enable_count')]
                           for clk in clocks})
        if args.trace_marker is not None:
            args.trace_marker.write_text(f'fullio_awake {label}\n')
        print(json.dumps(rec), flush=True)

    expected = ns['HOLDER']
    holder_state = session.active_state(expected)
    streams = session.streams()
    if holder_state != 'active' or streams != ['fullio-graph-holder']:
        parser.error(f'expected only the idle holder stream; holder={holder_state!r}, '
                     f'running streams={streams!r}; nothing changed')
    with tempfile.TemporaryDirectory(prefix='denali-lpass-awake.', dir='/run') as d:
        marker = Path(d) / 'holder-owned'
        invocation = uuid.uuid4().hex
        snapshot('before')
        try:
            ns['prepare'](session, marker, invocation)
            if not marker.exists() or session.playback_state() != 'closed':
                raise RuntimeError('deployed guard did not close graph')
            snapshot('closed')
            time.sleep(3)
            snapshot('closed-3s')
            if args.trace_marker is not None:
                # Cover the observed 5 s ASoC pmdown_time setting plus the
                # 100 ms runtime autosuspend delay, without forcing either.
                time.sleep(3.5)
                if session.playback_state() != 'closed':
                    raise RuntimeError('playback reopened during the idle window')
            snapshot('settled-closed')
        finally:
            ns['restore'](session, marker, invocation) if marker.exists() else None
        for _ in range(40):
            if session.playback_state() == 'state: RUNNING':
                break
            time.sleep(0.25)
        snapshot('restored')
        if session.playback_state() != 'state: RUNNING' or session.active_state(ns['KEEPER']) != 'active':
            raise RuntimeError('playback did not return; no automatic retry or DSP replay')


if __name__ == '__main__':
    main()
