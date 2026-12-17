#!/usr/bin/env python3
"""Check the Gen 55 deployment's runtime expectations on a booted Denali.

Gen 55 added exactly one deployed-behaviour change, CONFIG_QCOM_SPMI_ADC5_GEN3=m,
plus a boot-retention fix. A switch cannot verify either: it changes what will
boot, not what is running. Run this after the reboot.

Read-only. It inspects sysfs, /proc and the ESP; it never loads a module,
writes a file or changes a boot entry.
"""
import argparse
import json
import os
from pathlib import Path

ADC = Path('/sys/bus/platform/devices/c42d000.spmi:pmic@0:adc@9000')
DEFERRED = Path('/sys/kernel/debug/devices_deferred')
HWMON = Path('/sys/class/hwmon')
THERMAL = Path('/sys/class/thermal')
BOOTED = Path('/run/booted-system')
GEN55 = Path('/nix/var/nix/profiles/system-55-link')
ENTRIES = Path('/boot/loader/entries')
SUPPLY = Path('/sys/class/power_supply')
# Gen 55 UKI: thermal-sensors -> temp-alarm@a00 -> adc@9000, channel
# (SPMI SID << 8) | 3. pm8010-thermal instead points at disabled pmic@c's
# temp-alarm@2400, which does not consume this ADC.
PMICS = {1: 'pm8550', 2: 'pm8550ve-2', 3: 'pmc8380-3', 4: 'pmc8380-4',
         5: 'pmc8380-5', 6: 'pmc8380-6', 8: 'pm8550ve-8', 9: 'pm8550ve-9'}
PMIC_ZONES = tuple(name + '-thermal' for name in PMICS.values())
ALARMS = tuple(f'c42d000.spmi:pmic@{sid}:temp-alarm@a00' for sid in PMICS)
DIE_LABELS = {f'in_temp{(sid << 8) | 3}_label': name.replace('-', '_') + '_die_temp'
              for sid, name in PMICS.items()}
EXPECTED_ZONES = 51 + len(PMIC_ZONES)


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ''


def link_name(path):
    """Basename of a symlink target, or '' when absent/not a link.

    Path.resolve() would happily return the path itself when nothing exists,
    which would make a missing device look bound to a driver named after the
    link, so read the link directly.
    """
    try:
        return Path(os.readlink(path)).name
    except OSError:
        return ''


def system_name(path):
    try:
        return Path(path).resolve(strict=True).name
    except (OSError, RuntimeError):
        return ''


def deferred_names(path=DEFERRED):
    try:
        text = path.read_text()
    except OSError:
        return None  # unreadable debugfs is not an empty list
    return [line.strip() for line in text.splitlines() if line.strip()]


def die_labels(adc=ADC):
    devices = [p for p in adc.glob('iio:device*') if read(p / 'name') == 'spmi-adc5-gen3']
    if len(devices) != 1:
        return {}
    return {attr: read(devices[0] / attr) for attr in DIE_LABELS}


def hwmon_names():
    return {read(h / 'name') for h in sorted(HWMON.glob('hwmon*'))} - {''}


def pmic_temperatures(zones):
    # Read just the eight standard thermal attributes, never raw SPMI or
    # unrelated IIO channels. A registered zone can still fail conversion.
    result = {}
    for path, name in zones.items():
        if name in PMIC_ZONES:
            try:
                result[name] = int(read(path / 'temp'))
            except ValueError:
                result[name] = None
    return result


def boot_versions(root=ENTRIES):
    versions = []
    try:
        confs = sorted(Path(root).glob('*.conf'))
    except OSError:
        return versions
    for conf in confs:
        for line in read(conf).splitlines():
            if line.startswith('version '):
                versions.append(line.split()[1])
    return versions


def adc5_gen3_present(release, system=BOOTED):
    # NixOS doesn't provide /lib/modules. A switched but not yet booted
    # system can have the same uname -r yet a different module tree.
    adc = system / 'kernel-modules/lib/modules' / release / 'kernel/drivers/iio/adc'
    return bool(release) and any((adc / ('qcom-spmi-adc5-gen3.ko' + ext)).is_file()
                                 for ext in ('', '.zst', '.xz', '.gz'))


def snapshot():
    release = read('/proc/sys/kernel/osrelease')
    zones = {p: read(p / 'type') for p in THERMAL.glob('thermal_zone*')}
    return {
        'current': system_name('/run/current-system'),
        'booted': system_name(BOOTED),
        'gen55': system_name(GEN55),
        'release': release,
        'adc5_gen3': adc5_gen3_present(release),
        'adc_driver': link_name(ADC / 'driver'),
        'die_labels': die_labels(),
        'alarm_drivers': {name: link_name(ADC.parent / name / 'driver') for name in ALARMS},
        'deferred': deferred_names(),
        'hwmon': sorted(hwmon_names()),
        'thermal_zones': len(zones),
        'zone_types': sorted(zones.values()),
        'pmic_mC': pmic_temperatures(zones),
        'entries': boot_versions(),
        'mem_sleep': read('/sys/power/mem_sleep'),
        'capacity': read(SUPPLY / 'BAT1' / 'capacity'),
    }


def check(facts):
    """Return (errors, notes) for a gathered snapshot.

    Errors are things this deployment was supposed to change and did not.
    Notes are context that must not be mistaken for a pass.
    """
    errors, notes = [], []

    if facts['current'] != facts['booted']:
        errors.append(
            f'running {facts["booted"] or "?"} while the profile points at '
            f'{facts["current"] or "?"}: the switch has not been followed by a '
            f'reboot, so nothing below reflects Gen 55')

    if not facts.get('gen55') or facts['booted'] != facts['gen55']:
        errors.append('booted system does not resolve to system-55-link')

    if not facts['adc5_gen3']:
        errors.append('qcom-spmi-adc5-gen3.ko is absent from the running '
                      'modules tree for this release')

    if not facts['adc_driver']:
        errors.append('adc@9000 is unbound; the gen3 ADC did not probe')
    elif facts['adc_driver'] != 'qcom-spmi-adc5-gen3':
        errors.append(f'adc@9000 bound {facts["adc_driver"]!r}, '
                      f'not the gen3 driver')

    if facts.get('die_labels') != DIE_LABELS:
        errors.append('adc@9000 lacks the eight expected Gen3 IIO die-temperature labels')

    if facts['deferred'] is None:
        errors.append('cannot read devices_deferred (run as root with debugfs mounted)')
    else:
        alarms = [d for d in facts['deferred'] if d.split() and d.split()[0] in ALARMS]
        if alarms:
            errors.append(f'{len(alarms)} temp-alarm(s) still deferred: {", ".join(alarms)}')
    unbound = [device for device in ALARMS
               if facts.get('alarm_drivers', {}).get(device) != 'spmi-temp-alarm']
    if unbound:
        errors.append('missing spmi-temp-alarm binding: ' + ', '.join(unbound))

    # The PMIC zones are named after their DT nodes, so hwmon names follow the
    # zone types. Matching on "pmic"/"spmi" in the hwmon name is wrong: it
    # also hits ucsi_source_psy_pmic_glink, which is unrelated.
    present = set(facts.get('zone_types') or [])
    missing = [z for z in PMIC_ZONES if z not in present]
    if missing:
        errors.append(f'{len(missing)} PMIC thermal zone(s) still missing: '
                      f'{", ".join(missing)}')

    for zone in PMIC_ZONES:
        if zone not in present:
            continue
        temp = facts.get('pmic_mC', {}).get(zone)
        if type(temp) is not int or temp <= -273000 or facts['zone_types'].count(zone) != 1:
            errors.append(f'{zone}: invalid temperature or ambiguous zone')
    if facts['thermal_zones'] != EXPECTED_ZONES:
        notes.append(f'expected {EXPECTED_ZONES} zones if all other providers are unchanged')
    if sorted(facts['entries']) != ['52', '53', '54', '55']:
        notes.append('boot entries differ; expected 4 generations (52–55)')

    if '[deep]' not in facts['mem_sleep'].split():
        errors.append(f'mem_sleep is {facts["mem_sleep"]!r}, not deep')

    return errors, notes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='emit the raw snapshot')
    parser.add_argument('--check', type=Path, metavar='JSON',
                        help='evaluate a saved snapshot instead of this machine')
    args = parser.parse_args(argv)

    if args.check:
        facts = json.loads(args.check.read_text())
    else:
        facts = snapshot()
        if args.json:
            print(json.dumps(facts, indent=2))
            return 0

    errors, notes = check(facts)
    print(f'release      : {facts["release"] or "?"}')
    print(f'booted       : {facts["booted"] or "?"}')
    print(f'current      : {facts["current"] or "?"}')
    print(f'adc5-gen3    : {"present" if facts["adc5_gen3"] else "ABSENT"}')
    print(f'adc@9000     : {facts["adc_driver"] or "UNBOUND"}')
    print(f'deferred     : {len(facts["deferred"]) if facts["deferred"] is not None else "unreadable"}')
    print(f'hwmon        : {", ".join(facts["hwmon"]) or "none"}')
    print(f'thermal zones: {facts["thermal_zones"]} (Gen 52: 51; expected: {EXPECTED_ZONES})')
    zones = facts.get('zone_types') or []
    found = [z for z in PMIC_ZONES if z in zones]
    print(f'pmic zones   : {len(found)}/{len(PMIC_ZONES)}')
    print(f'pmic m°C     : {facts.get("pmic_mC", {})}')
    print(f'boot entries : {", ".join(facts["entries"]) or "none"}')
    print(f'mem_sleep    : {facts["mem_sleep"] or "?"}')
    for note in notes:
        print(f'note: {note}')
    for error in errors:
        print(f'ERROR: {error}')
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
