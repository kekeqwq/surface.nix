#!/usr/bin/env python3
"""Enroll one USB FIDO2 key on an existing LUKS2 volume from Surface Live."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


def run(*argv):
    return subprocess.run(argv, check=True, text=True, stdout=subprocess.PIPE).stdout


def walk(rows):
    for row in rows:
        yield row
        yield from walk(row.get('children', ()))


def select_volume(row):
    if row['type'] not in ('disk', 'part'):
        raise ValueError('specify a physical disk or partition')
    candidates = [row]
    if row['type'] == 'disk':
        candidates.extend(r for r in row.get('children', ()) if r['type'] == 'part')
    volumes = [r['path'] for r in candidates if r.get('fstype') == 'crypto_LUKS']
    if len(volumes) != 1:
        raise ValueError(f'expected one existing LUKS volume (found {len(volumes)}); specify its partition directly')
    return volumes[0]


def unique_usb_token(listing, usb_check):
    devices = re.findall(r'^(/dev/hidraw[0-9]+):', listing, re.M)
    if (len(devices) != 1 or len(listing.splitlines()) != 1 or not usb_check(devices[0])):
        raise ValueError('insert only one USB FIDO2 key; cannot identify a unique USB authenticator')
    return devices[0]


def is_usb_hidraw(device):
    hid = (Path('/sys/class/hidraw') / Path(device).name / 'device').resolve(strict=True)
    return any((p / 'idVendor').is_file() and (p / 'idProduct').is_file() for p in hid.parents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--method', required=True, choices=['luks'])
    parser.add_argument('--regkeys', required=True, metavar='DEVICE')
    args = parser.parse_args()
    if (os.geteuid() != 0 or not all(s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr))
            or not re.fullmatch(r'/dev/tty[0-9]+', os.ttyname(sys.stdin.fileno()))):
        parser.error('run as root on the local Live console')
    try:
        medium, fstype = run('findmnt', '-nro', 'SOURCE,FSTYPE', '--mountpoint', '/iso').strip().split()
        if fstype != 'iso9660' or not stat.S_ISBLK(os.stat(medium).st_mode):
            raise ValueError('expected the Live boot medium at /iso')
        target = str(Path(args.regkeys).resolve(strict=True))
        if not stat.S_ISBLK(os.stat(target).st_mode):
            raise ValueError('target is not a block device')
        fields = 'NAME,PATH,TYPE,FSTYPE,MAJ:MIN'
        rows = json.loads(run('lsblk', '--json', '--output', fields, '--', target))['blockdevices']
        if len(rows) != 1:
            raise ValueError('cannot uniquely resolve the target')
        volume = select_volume(rows[0])
        # Compare block identities of both ancestor chains, not user-supplied aliases.
        def ancestry(device):
            data = json.loads(run('lsblk', '--inverse', '--json', '--output', fields, '--', device))
            ids = {r['maj:min'] for r in walk(data['blockdevices'])}
            if not ids or None in ids:
                raise ValueError('cannot resolve block device ancestry')
            return ids
        if ancestry(volume) & ancestry(medium):
            raise ValueError('refusing to enroll on the Live boot disk')
        subprocess.run(['cryptsetup', 'isLuks', '--type', 'luks2', volume], check=True)
        print(f'Existing LUKS2 volume: {volume}. No formatting or installation.', flush=True)
        if input('To add a keyslot, type the displayed volume path: ') != volume:
            raise ValueError('target not confirmed')
        print('Leave only one intended USB FIDO2 key connected. Enter the existing recovery passphrase when prompted, then touch the key.', flush=True)
        unique_usb_token(run('fido2-token', '-L'), is_usb_hidraw)
        subprocess.run(['systemd-cryptenroll', '--fido2-device=auto', '--fido2-with-client-pin=no',
                        '--fido2-with-user-presence=yes', '--fido2-with-user-verification=no', volume], check=True)
        print('FIDO2 key enrolled; existing slots and partitions were not removed.')
    except (ValueError, OSError, KeyError, EOFError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Enrollment stopped: {exc}\n')


if __name__ == '__main__':
    main()
