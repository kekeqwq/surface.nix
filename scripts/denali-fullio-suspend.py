#!/usr/bin/env python3
"""Scoped pre/post coordination for an opt-in Denali systemd-suspend.service."""

import argparse
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import time

HOLDER = 'fullio-graph-holder.service'
KEEPER = 'fullio-endpoint-keeper.service'
# PipeWire can leave the ALSA node open after the holder disappears. Match
# the 15-second closure budget of the attended holder-off experiment.
PCM_CLOSE_POLLS = 60
PCM_CLOSE_INTERVAL = 0.25


class SuspendError(RuntimeError):
    pass


def run(*args):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE, timeout=5).stdout


def uses_deep(merged, modes):
    # Accept the shipped single-mode policy, or legacy configurations that
    # take the selected kernel mode. Refuse overrides we cannot coordinate.
    keys = {'MemorySleepMode': 'deep', 'SuspendState': 'mem'}
    seen = set()
    section = None
    for line in merged.splitlines():
        line = line.strip()
        if line.startswith('[') and line.endswith(']'):
            section = line[1:-1]
        if section != 'Sleep':
            continue
        key, sep, value = line.partition('=')
        key = key.strip()
        if sep and key in keys:
            if value.strip() != keys[key]:
                raise SuspendError('unsupported systemd sleep override for FullIO deep')
            seen.add(key)
    if seen:
        if seen != set(keys) or not any(mode.strip('[]') == 'deep' for mode in modes.split()):
            raise SuspendError('FullIO requires explicit deep/mem and kernel deep support')
        return True
    return '[deep]' in modes.split()


class Session:
    mode = Path('/sys/power/mem_sleep')
    pcm = Path('/proc/asound/card0/pcm0p/sub0/status')
    pcm_info = Path('/proc/asound/card0/pcm0p/info')
    wsa_runtime = Path('/sys/bus/platform/devices/6b00000.codec/power/runtime_status')

    def __init__(self, user, pw_dump):
        account = pwd.getpwnam(user)
        if account.pw_uid == 0:
            raise SuspendError('FullIO desktop user must not be root')
        self.user = account.pw_name
        self.pw_dump = pw_dump
        self.runtime = Path(f'/run/user/{account.pw_uid}')

    def active_state(self, unit):
        return self.systemctl('show', '--property=ActiveState', '--value', unit).strip()

    def systemctl(self, *args):
        return run('systemctl', '--user', f'--machine={self.user}@.host', *args)

    def has_manager(self):
        return (self.runtime / 'bus').is_socket()

    def is_deep(self):
        merged = run('systemd-analyze', 'cat-config', 'systemd/sleep.conf')
        return uses_deep(merged, self.mode.read_text())

    def streams(self):
        rows = json.loads(run('runuser', '-u', self.user, '--', 'env', '-i',
                              f'XDG_RUNTIME_DIR={self.runtime}', self.pw_dump))
        streams = []
        for row in rows:
            if row.get('type') != 'PipeWire:Interface:Node':
                continue
            info = row.get('info', {})
            props = info.get('props', {})
            if info.get('state') == 'running' and props.get('media.class', '').startswith('Stream/'):
                streams.append(props.get('node.name', '(unnamed)'))
        return streams

    def check_pcm(self):
        if 'id: MultiMedia1 Playback (*)' not in self.pcm_info.read_text().splitlines():
            raise SuspendError('expected Denali FullIO playback PCM at card0/device0')

    def playback_state(self):
        return self.pcm.read_text().splitlines()[0]

    def wsa_runtime_state(self):
        if (self.wsa_runtime.parent.parent / 'driver').resolve().name != 'wsa_macro':
            raise SuspendError('expected bound Denali WSA playback macro')
        return self.wsa_runtime.read_text().strip()


def wait_for_wsa_idle(session, *, sleep, log):
    # Read-only: let the existing autosuspend run rather than forcing clocks.
    # At most six seconds after PCM closure; an abort uses the usual restore.
    for attempt in range(61):
        state = session.wsa_runtime_state()
        if state == 'suspended':
            if session.streams() or session.active_state(KEEPER) != 'active' or session.playback_state() != 'closed':
                raise SuspendError('FullIO graph changed while waiting for WSA runtime idle')
            if session.wsa_runtime_state() == 'suspended':
                log('Denali WSA runtime suspended before deep')
                return
        if state not in ('active', 'suspending', 'resuming', 'suspended'):
            raise SuspendError(f'WSA runtime PM not available: {state}')
        if attempt != 60:
            sleep(0.1)
    raise SuspendError('WSA runtime suspend was not observed after PCM closure')


def prepare(session, marker, invocation, *, wait_wsa=False, sleep=time.sleep, log=print):
    if not session.is_deep() or not session.has_manager():
        return
    state = session.active_state(HOLDER)
    if state == 'inactive':
        return
    if state != 'active' or session.active_state(KEEPER) != 'active':
        raise SuspendError('FullIO holder or endpoint keeper is not ready')
    session.check_pcm()
    streams = session.streams()
    if any(name != 'fullio-graph-holder' for name in streams):
        raise SuspendError('close any client audio streams before suspending to deep')
    if streams != ['fullio-graph-holder']:
        raise SuspendError('expected exactly one running FullIO holder stream before deep')
    if session.playback_state() != 'state: RUNNING':
        raise SuspendError('FullIO playback PCM was not running before deep')
    # A stop job can outlive a client timeout. Only an acknowledged stop
    # authorizes restoration, including when subsequent preparation fails.
    with marker.open('x') as state_file:
        state_file.write(f'{invocation} pending\n')
    session.systemctl('stop', HOLDER)
    marker.write_text(f'{invocation} stopped\n')
    for attempt in range(PCM_CLOSE_POLLS + 1):
        if session.playback_state() == 'closed':
            break
        if attempt != PCM_CLOSE_POLLS:
            sleep(PCM_CLOSE_INTERVAL)
    else:
        raise SuspendError('FullIO playback PCM did not close')
    if session.streams() or session.active_state(KEEPER) != 'active' or session.playback_state() != 'closed':
        raise SuspendError('FullIO graph changed during suspend preparation')
    log('FullIO holder stopped and playback PCM closed before deep')
    if wait_wsa:
        wait_for_wsa_idle(session, sleep=sleep, log=log)


def restore(session, marker, invocation, *, log=print):
    if not marker.exists():
        return
    ownership = marker.read_text()
    if ownership not in (f'{invocation} pending\n', f'{invocation} stopped\n'):
        raise SuspendError('FullIO suspend ownership does not match this invocation')
    # Consume before starting. Do not replay a start on an ambiguous failure.
    marker.unlink()
    if ownership == f'{invocation} pending\n':
        raise SuspendError('holder stop was not acknowledged; leaving its state alone')
    if not session.has_manager():
        log('Desktop user manager vanished; leaving holder stopped')
        return
    if session.active_state(KEEPER) != 'active':
        raise SuspendError('endpoint keeper inactive: no holder restart or gain replay')
    state = session.active_state(HOLDER)
    if state == 'active':
        return
    if state != 'inactive':
        raise SuspendError(f'holder is {state}; refusing ambiguous restart')
    session.systemctl('start', HOLDER)
    log('FullIO holder start requested once; inspect keeper for endpoint ACKs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'restore'))
    parser.add_argument('user')
    parser.add_argument('pw_dump')
    parser.add_argument('--wait-wsa-idle', action='store_true')
    args = parser.parse_args()
    invocation = os.environ.get('INVOCATION_ID', '')
    if os.geteuid() != 0 or not re.fullmatch(r'[0-9a-f]{32}', invocation):
        parser.error('requires the root systemd-suspend.service invocation')
    directory = Path('/run/denali-fullio-suspend')
    try:
        st = directory.lstat()
        if not directory.is_dir() or directory.is_symlink() or st.st_uid != 0 or st.st_mode & 0o077:
            parser.error('requires a private root runtime directory')
        marker = directory / 'holder-owned'
        if args.action == 'restore' and not marker.exists():
            return 0
        session = Session(args.user, args.pw_dump)
        if args.action == 'prepare':
            prepare(session, marker, invocation, wait_wsa=args.wait_wsa_idle)
        else:
            restore(session, marker, invocation)
    except (SuspendError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f'FullIO suspend {args.action}: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
