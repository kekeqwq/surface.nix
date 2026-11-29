#!/usr/bin/env python3
"""Prepare an empty GPT disk, enroll a touch-only FIDO2 key, and open cryptroot."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


ESP_TYPE = 'C12A7328-F81F-11D2-BA4B-00A0C93EC93B'
LUKS_TYPE = 'CA7D7CCB-63ED-4C53-861C-1742536059CC'
LAYOUT = f'''label: gpt
size=889MiB, type={ESP_TYPE}, name="surface-efi"
type={LUKS_TYPE}, name="surface-cryptroot"
'''


def capture(*argv):
    return subprocess.check_output(argv, text=True)


def execute(*argv, **kwargs):
    subprocess.run(argv, check=True, **kwargs)


def block_info(device, fields, *flags):
    return json.loads(capture('lsblk', *flags, '--json', '--output', fields,
                              '--', device))['blockdevices']


def ancestry(device):
    return {r['maj:min'] for r in block_info(device, 'MAJ:MIN', '--inverse', '--list')}


def require_empty_gpt(rows):
    if (len(rows) != 1 or rows[0]['type'] != 'disk' or rows[0]['pttype'] != 'gpt'
            or rows[0].get('children') or any(rows[0]['mountpoints'] or [])):
        raise ValueError('expected an unused whole disk with an empty GPT (fdisk: g, then w)')


def partition_paths(rows):
    if len(rows) != 1:
        raise ValueError('cannot resolve the prepared disk')
    parts = {r['partn']: r['path'] for r in rows[0].get('children', ()) if r['type'] == 'part'}
    if parts.keys() != {1, 2}:
        raise ValueError('expected EFI partition 1 and LUKS partition 2 on the target disk')
    return parts[1], parts[2]


def prepare(target):
    medium, fstype = capture('findmnt', '-nro', 'SOURCE,FSTYPE', '--mountpoint', '/iso').split()
    if fstype != 'iso9660' or not medium.startswith('/dev/'):
        raise ValueError('expected the Live boot medium mounted at /iso')
    target_ids, live_ids = ancestry(target), ancestry(medium)
    if not target_ids or not live_ids or target_ids & live_ids:
        raise ValueError('cannot verify target is separate from the Live boot disk')
    require_empty_gpt(block_info(target, 'NAME,TYPE,PTTYPE,MOUNTPOINTS'))
    if Path('/dev/mapper/cryptroot').exists():
        raise ValueError('cryptroot is already open')
    if len(capture('fido2-token', '-L').splitlines()) != 1:
        raise ValueError('connect exactly one intended FIDO2 key before starting')

    print(f'{target}: creating EFI and LUKS2 partitions; old data is not preserved.', flush=True)
    execute('sfdisk', '--wipe-partitions', 'always', target, input=LAYOUT, text=True)
    execute('udevadm', 'settle', '--timeout=20')
    esp, volume = partition_paths(block_info(target, 'NAME,PATH,TYPE,PARTN'))
    execute('mkfs.fat', '-F', '32', '-n', 'SURFACEEFI', esp)
    print('Set a new independent recovery passphrase.', flush=True)
    execute('cryptsetup', 'luksFormat', '--batch-mode', '--verify-passphrase', '--type', 'luks2',
            '--cipher', 'aes-xts-plain64', '--key-size', '512', volume)
    print('Enter the recovery passphrase and touch the FIDO2 key when prompted.', flush=True)
    execute('systemd-cryptenroll', '--fido2-device=auto', '--fido2-with-client-pin=no',
            '--fido2-with-user-presence=yes', '--fido2-with-user-verification=no', volume)
    print('Enter the recovery passphrase once more to open cryptroot.', flush=True)
    execute('cryptsetup', 'open', volume, 'cryptroot')
    print(f'Ready: EFI {esp}; LUKS2 {volume}; /dev/mapper/cryptroot is open. No root filesystem created.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regkeys', required=True, metavar='DEVICE')
    args = parser.parse_args()
    if (os.geteuid() != 0 or not sys.stdin.isatty()
            or not re.fullmatch(r'/dev/tty[0-9]+', os.ttyname(sys.stdin.fileno()))):
        parser.error('run as root on the local Live console')
    try:
        prepare(str(Path(args.regkeys).resolve(strict=True)))
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Preparation stopped: {exc}\n')


if __name__ == '__main__':
    main()
