#!/usr/bin/env python3
import runpy
from pathlib import Path
import unittest

night = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-acwake-night.py'))


class BatteryAdmission(unittest.TestCase):
    def record(self):
        return {'ac': {'ADP1': '0', 'qcom-battmgr-ac': '0'},
                'battery': {'BAT1': {'status': 'Discharging', 'capacity': '80',
                                     'energy_now': '38648000', 'energy_full': '48310000'},
                            'qcom-battmgr-bat': {'status': 'Discharging'}}}

    def test_uses_sam_and_requires_both_ac_paths_offline(self):
        record = self.record()
        self.assertTrue(night['battery_ready'](record))
        for source in record['ac']:
            with self.subTest(source=source):
                changed = self.record()
                changed['ac'][source] = '1'
                self.assertFalse(night['battery_ready'](changed))

    def test_dock_off_topology_allows_panel_dpms_but_no_external_usb(self):
        record = {'dp': {'card1-DP-2': 'disconnected'},
                  'edp': {'card1-eDP-1': 'disabled'},
                  'edp_status': {'card1-eDP-1': 'connected'},
                  'usb': {'usb1': ('1d6b', '0002')}}
        self.assertTrue(night['screen_topology_ready'](record))
        record['usb']['1-1'] = ('1050', '0407')
        self.assertFalse(night['screen_topology_ready'](record))
        del record['usb']['1-1']
        record['usb']['3-1'] = ('0b05', '1ace')
        self.assertFalse(night['screen_topology_ready'](record))
        del record['usb']['3-1']
        record['dp']['card1-DP-2'] = 'connected'
        self.assertFalse(night['screen_topology_ready'](record))

    def test_refuses_missing_low_and_inconsistent_values(self):
        for field, value in [('capacity', {'errno': 61}), ('capacity', '74'),
                             ('energy_now', '35999999'), ('energy_now', '99999999')]:
            with self.subTest(field=field, value=value):
                record = self.record()
                record['battery']['BAT1'][field] = value
                self.assertFalse(night['battery_ready'](record))
        record = self.record()
        record['battery']['qcom-battmgr-bat']['status'] = 'Full'
        self.assertFalse(night['battery_ready'](record))


if __name__ == '__main__':
    unittest.main()
