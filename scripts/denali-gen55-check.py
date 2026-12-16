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
MODULES = Path('/lib/modules')
ENTRIES = Path('/boot/loader/entries')
SUPPLY = Path('/sys/class/power_supply')
# Eight PMIC temp-alarm nodes ship in the DTB (pmic@1-6, 8, 9). The DTB
# declares 59 thermal zones; 51 register today (50 of those plus
# qcom-battmgr-bat, which has no DT node). The nine PMIC zones below are the
# missing ones: they wait on the alarms, which wait on the gen3 ADC's thermal
# IIO channel.
TEMP_ALARMS = 8
PMIC_ZONES = ('pm8010-thermal', 'pm8550-thermal', 'pm8550ve-2-thermal',
              'pm8550ve-8-thermal', 'pm8550ve-9-thermal',
              'pmc8380-3-thermal', 'pmc8380-4-thermal',
              'pmc8380-5-thermal', 'pmc8380-6-thermal')
# The live boot registers 51 zones; these ten are the ones waiting on the ADC.
BASELINE_ZONES = 51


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


def deferred_names():
    text = read(DEFERRED)
    return [line.strip() for line in text.splitlines() if line.strip()]


def hwmon_names():
    return {read(h / 'name') for h in sorted(HWMON.glob('hwmon*'))} - {''}


def zone_types(root=THERMAL):
    """Thermal zone types; the PMIC ones only exist once the ADC binds."""
    types = set()
    for zone in sorted(Path(root).glob('thermal_zone*')):
        name = read(zone / 'type')
        if name:
            types.add(name)
    return types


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


def adc5_gen3_present(root=MODULES):
    """True when the gen3 ADC object exists in the running modules tree."""
    try:
        return any(root.glob('*/kernel/drivers/iio/adc/qcom-spmi-adc5-gen3.ko*'))
    except OSError:
        return False


def snapshot():
    deferred = deferred_names()
    zones = sorted(THERMAL.glob('thermal_zone*'))
    return {
        'current': link_name('/run/current-system'),
        'booted': link_name('/run/booted-system'),
        'release': read('/proc/sys/kernel/osrelease'),
        'adc5_gen3': adc5_gen3_present(),
        'adc_driver': link_name(ADC / 'driver'),
        'deferred': deferred,
        'hwmon': sorted(hwmon_names()),
        'thermal_zones': len(zones),
        'zone_types': sorted(zone_types()),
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

    if not facts['adc5_gen3']:
        errors.append('qcom-spmi-adc5-gen3.ko is absent from the running '
                      'modules tree: this kernel predates Gen 55')

    if not facts['adc_driver']:
        errors.append('adc@9000 is unbound; the gen3 ADC did not probe')
    elif 'adc5-gen3' not in facts['adc_driver']:
        errors.append(f'adc@9000 bound {facts["adc_driver"]!r}, '
                      f'not the gen3 driver')

    alarms = [d for d in facts['deferred'] if 'temp-alarm@' in d]
    if alarms:
        errors.append(f'{len(alarms)} temp-alarm(s) still deferred; they need '
                      f'the thermal IIO channel the gen3 ADC provides: '
                      f'{", ".join(alarms)}')

    # The PMIC zones are named after their DT nodes, so hwmon names follow the
    # zone types. Matching on "pmic"/"spmi" in the hwmon name is wrong: it
    # also hits ucsi_source_psy_pmic_glink, which is unrelated.
    present = set(facts.get('zone_types') or [])
    missing = [z for z in PMIC_ZONES if z not in present]
    if missing:
        errors.append(f'{len(missing)} PMIC thermal zone(s) still missing: '
                      f'{", ".join(missing)}')

    if len(facts['entries']) != 4:
        notes.append(f'{len(facts["entries"])} boot entries, expected 4 '
                     f'(booted + three rollback)')

    if 'deep' not in facts['mem_sleep'] or '[' not in facts['mem_sleep']:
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
    print(f'deferred     : {len(facts["deferred"])}')
    print(f'hwmon        : {", ".join(facts["hwmon"]) or "none"}')
    print(f'thermal zones: {facts["thermal_zones"]} (51 today, 60 once the ADC binds)')
    zones = facts.get('zone_types') or []
    found = [z for z in PMIC_ZONES if z in zones]
    print(f'pmic zones   : {len(found)}/{len(PMIC_ZONES)}')
    print(f'boot entries : {", ".join(facts["entries"]) or "none"}')
    print(f'mem_sleep    : {facts["mem_sleep"] or "?"}')
    for note in notes:
        print(f'note: {note}')
    for error in errors:
        print(f'ERROR: {error}')
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
