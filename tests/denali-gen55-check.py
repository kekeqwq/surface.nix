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
        'release': '7.4.0-rc4-Surface',
        'adc5_gen3': True,
        'adc_driver': 'qcom-spmi-adc5-gen3',
        'deferred': [],
        'hwmon': ['surface_thermal', 'pmic_adc'],
        'thermal_zones': 51,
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
        errors, _ = api['check'](facts)
        self.assertTrue(any('not been followed by a reboot' in e for e in errors))
        self.assertTrue(any('predates Gen 55' in e for e in errors))
        self.assertTrue(any('unbound' in e for e in errors))
        self.assertTrue(any('8 temp-alarm(s) still deferred' in e for e in errors))
        self.assertTrue(any('no PMIC hwmon' in e for e in errors))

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
        facts['mem_sleep'] = 's2idle'
        errors, _ = api['check'](facts)
        self.assertTrue(any('not deep' in e for e in errors))

    def test_three_entries_is_only_a_note(self):
        facts = good()
        facts['entries'] = ['52', '53', '54']
        errors, notes = api['check'](facts)
        self.assertEqual(errors, [])
        self.assertTrue(any('expected 4' in n for n in notes))

    def test_pmic_hwmon_matched_by_several_spellings(self):
        for name in ('pmic_adc', 'spmi_adc', 'qpnp-tm'):
            facts = good()
            facts['hwmon'] = [name]
            errors, _ = api['check'](facts)
            self.assertEqual(errors, [], name)

    def test_adc5_gen3_detected_in_a_modules_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertFalse(api['adc5_gen3_present'](root))
            adc = root / '7.4.0-rc4-Surface' / 'kernel/drivers/iio/adc'
            adc.mkdir(parents=True)
            (adc / 'qcom-spmi-adc5.ko.zst').write_text('')
            self.assertFalse(api['adc5_gen3_present'](root))
            (adc / 'qcom-spmi-adc5-gen3.ko.zst').write_text('')
            self.assertTrue(api['adc5_gen3_present'](root))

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
