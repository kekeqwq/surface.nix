#!/usr/bin/env python3
import json
import runpy
import tempfile
import unittest
from pathlib import Path

api = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / 'scripts/denali-gen55-check.py'))


def good():
    """A snapshot that represents a successful Gen 55 boot."""
    return {
        'current': 'aaa-nixos-system-surface',
        'booted': 'aaa-nixos-system-surface',
        'gen55': 'aaa-nixos-system-surface',
        'release': '7.4.0-rc4-Surface',
        'adc5_gen3': True,
        'adc_driver': 'qcom-spmi-adc5-gen3',
        'deferred': [],
        'alarm_drivers': {name: 'spmi-temp-alarm' for name in api['ALARMS']},
        'die_labels': api['DIE_LABELS'].copy(),
        'pmic_mC': dict.fromkeys(api['PMIC_ZONES'], 28000),
        'hwmon': ['surface_thermal', 'pm8550_thermal'],
        'zone_types': sorted(api['PMIC_ZONES']) + ['cpu0-0-top-thermal'],
        'thermal_zones': 59,
        'entries': ['52', '53', '54', '55'],
        'mem_sleep': 's2idle [deep]',
        'capacity': '80',
    }


class Gen55Check(unittest.TestCase):
    def test_successful_boot_has_no_errors(self):
        errors, notes = api['check'](good())
        self.assertEqual(errors, [])
        self.assertEqual(notes, [])

    def test_switch_without_reboot_is_the_first_error(self):
        facts = good()
        facts['current'] = 'bbb-nixos-system-surface'   # new, but not booted
        facts['booted'] = 'ccc-nixos-system-surface'    # still the old one
        facts['adc5_gen3'] = False
        facts['adc_driver'] = ''
        facts['deferred'] = [f'c42d000.spmi:pmic@{n}:temp-alarm@a00'
                             for n in (1, 2, 3, 4, 5, 6, 8, 9)]
        facts['hwmon'] = ['surface_thermal']
        facts['zone_types'] = ['cpu0-0-top-thermal']
        errors, _ = api['check'](facts)
        self.assertTrue(any('not been followed by a reboot' in e for e in errors))
        self.assertTrue(any('modules tree' in e for e in errors))
        self.assertTrue(any('unbound' in e for e in errors))
        self.assertTrue(any('8 temp-alarm(s) still deferred' in e for e in errors))
        self.assertTrue(any('8 PMIC thermal zone(s) still missing' in e
                            for e in errors))

    def test_wrong_driver_on_the_adc_node_is_rejected(self):
        facts = good()
        facts['adc_driver'] = 'qcom-spmi-adc5'   # the gen2 driver
        errors, _ = api['check'](facts)
        self.assertTrue(any('not the gen3 driver' in e for e in errors))

    def test_a_single_deferred_alarm_is_still_an_error(self):
        facts = good()
        facts['deferred'] = ['c42d000.spmi:pmic@1:temp-alarm@a00']
        errors, _ = api['check'](facts)
        self.assertTrue(any('1 temp-alarm(s) still deferred' in e for e in errors))

    def test_non_alarm_deferrals_are_ignored(self):
        # efivars/timer style entries are normal and must not fail the check.
        facts = good()
        facts['deferred'] = ['some.other.device']
        errors, _ = api['check'](facts)
        self.assertEqual(errors, [])

    def test_mem_sleep_must_show_deep_selected(self):
        facts = good()
        for state in ('s2idle', '[s2idle] deep', ''):
            facts['mem_sleep'] = state
            errors, _ = api['check'](facts)
            self.assertTrue(any('not deep' in e for e in errors))

    def test_three_entries_is_only_a_note(self):
        facts = good()
        facts['entries'] = ['52', '53', '54']
        errors, notes = api['check'](facts)
        self.assertEqual(errors, [])
        self.assertTrue(any('expected 4' in n for n in notes))

    def test_pmic_zones_matched_by_their_dt_names(self):
        # Each declared zone is required individually; a subset fails.
        for zone in api['PMIC_ZONES']:
            facts = good()
            facts['zone_types'] = [z for z in api['PMIC_ZONES'] if z != zone]
            errors, _ = api['check'](facts)
            self.assertTrue(any('PMIC thermal zone(s) still missing' in e
                                for e in errors), zone)

    def test_ucsi_pmic_hwmon_is_not_a_pmic_thermal_zone(self):
        # ucsi_source_psy_pmic_glink contains "pmic" but is unrelated, so a
        # name match on it must not satisfy the check.
        facts = good()
        facts['hwmon'] = ['ucsi_source_psy_pmic_glink.ucsi.01']
        facts['zone_types'] = ['cpu0-0-top-thermal']
        errors, _ = api['check'](facts)
        self.assertTrue(any('PMIC thermal zone(s) still missing' in e
                            for e in errors))

    def test_adc5_gen3_detected_in_a_modules_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            release = '7.4.0-rc4-Surface'
            present = api['adc5_gen3_present']
            adc = root / 'kernel-modules/lib/modules' / release / 'kernel/drivers/iio/adc'
            adc.mkdir(parents=True)
            (adc / 'qcom-spmi-adc5.ko.zst').touch()
            (adc / 'qcom-spmi-adc5-gen3.ko.backup').touch()
            self.assertFalse(present(release, root))
            (adc / 'qcom-spmi-adc5-gen3.ko.zst').touch()
            self.assertTrue(present(release, root))
            self.assertFalse(present(release + '-old', root))
            self.assertFalse(present(release, root / 'older-generation'))

    def test_matching_current_and_booted_alone_is_not_gen55(self):
        for name in ('', 'old-system', None):
            errors, _ = api['check']({**good(), 'gen55': name})
            self.assertTrue(any('system-55-link' in e for e in errors))

    def test_eight_enabled_alarm_paths_not_all_declared_zones(self):
        self.assertEqual(set(api['PMIC_ZONES']), {
            'pm8550-thermal', 'pm8550ve-2-thermal', 'pm8550ve-8-thermal', 'pm8550ve-9-thermal',
            'pmc8380-3-thermal', 'pmc8380-4-thermal', 'pmc8380-5-thermal', 'pmc8380-6-thermal'})
        facts = good()
        facts['zone_types'].remove('pm8550-thermal')
        facts['zone_types'].append('pm8010-thermal')
        self.assertTrue(api['check'](facts)[0])

    def test_no_deferred_devices_is_not_proof_of_binding(self):
        for name in api['ALARMS']:
            facts = good()
            facts['alarm_drivers'].pop(name)
            self.assertTrue(any(name in e for e in api['check'](facts)[0]))
        self.assertTrue(api['check']({**good(), 'adc_driver': 'fake-adc5-gen3'})[0])

    def test_missing_debugfs_is_not_empty(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'devices_deferred'
            self.assertIsNone(api['deferred_names'](path))
            path.touch()
            self.assertEqual(api['deferred_names'](path), [])
        self.assertTrue(api['check']({**good(), 'deferred': None})[0])

    def test_iio_die_channel_numbers_and_labels(self):
        with tempfile.TemporaryDirectory() as temp:
            adc = Path(temp)
            iio = adc / 'iio:device2'
            iio.mkdir()
            (iio / 'name').write_text('spmi-adc5-gen3\n')
            for sid in (1, 2, 3, 4, 5, 6, 8, 9):
                label = 'pm8550' if sid == 1 else ('pm8550ve_' if sid in (2, 8, 9) else 'pmc8380_') + str(sid)
                (iio / f'in_temp{256 * sid + 3}_label').write_text(label + '_die_temp\n')
            self.assertEqual(api['die_labels'](adc), api['DIE_LABELS'])
            (iio / 'in_temp259_label').unlink()
            self.assertTrue(api['check']({**good(), 'die_labels': api['die_labels'](adc)})[0])
            (iio / 'name').write_text('different-adc')
            self.assertEqual(api['die_labels'](adc), {})

    def test_registered_but_unreadable_temperature(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            zone = 'pm8550-thermal'
            read = api['pmic_temperatures']
            self.assertEqual(read({path: zone}), {zone: None})
            (path / 'temp').write_text('23450\n')
            self.assertEqual(read({path: zone}), {zone: 23450})
            self.assertEqual(read({path: 'pm8010-thermal'}), {})
        for value in (None, False, -273100):
            facts = good()
            facts['pmic_mC'][zone] = value
            self.assertTrue(api['check'](facts)[0])
        facts = good()
        facts['zone_types'].append(zone)
        self.assertTrue(api['check'](facts)[0])

    def test_boot_versions_read_from_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            entries = Path(temp)
            for gen in ('52', '55'):
                (entries / f'nixos-{gen}.conf').write_text(
                    f'title NixOS (Generation {gen})\nversion {gen}\n')
            self.assertEqual(api['boot_versions'](entries), ['52', '55'])

    def test_missing_link_is_not_mistaken_for_a_driver(self):
        with tempfile.TemporaryDirectory() as temp:
            missing = Path(temp) / 'driver'   # does not exist
            self.assertEqual(api['link_name'](missing), '')
            real = Path(temp) / 'real'
            real.write_text('')
            link = Path(temp) / 'link'
            link.symlink_to(real)
            self.assertEqual(api['link_name'](link), 'real')

    def test_check_mode_evaluates_a_saved_snapshot(self):
        import contextlib
        import io

        def run(path):
            with contextlib.redirect_stdout(io.StringIO()):
                return api['main'](['--check', str(path)])

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'snap.json'
            path.write_text(json.dumps(good()))
            self.assertEqual(run(path), 0)
            facts = good()
            facts['adc5_gen3'] = False
            facts['adc_driver'] = ''
            path.write_text(json.dumps(facts))
            self.assertEqual(run(path), 1)


if __name__ == '__main__':
    unittest.main()
