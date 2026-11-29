#!/usr/bin/env python3
import runpy
import unittest
from pathlib import Path

join = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-rpmh-votes.py'))['join']
DB = 'Command DB DUMP\nSlave BCM (v1.0)\n0x51230: SH0 [00]\n0x51230: alias\nSlave ARC (v1.0)\n0x30100: cx.lvl\n'


def msg(state, address, data):
    return f'  idle [000] d... 12.3: rpmh_send_msg: apps_rsc: tcs(m): 2 [{state}] cmd(n): 0 msgid: 0x1 addr: {address} data: {data} complete: 1'


class Votes(unittest.TestCase):
    def test_join_preserves_aliases_unknown_addresses_and_zero_votes(self):
        result = join(DB, '\n'.join([msg('sleep', '0x51230', '0'), msg('wake', '0x30100', '0x2'),
                                    msg('sleep', '0x61230', '0x4')]))
        self.assertEqual(result['observed'], 3)
        rows = result['messages']
        self.assertEqual(rows[0]['data'], '0')
        self.assertEqual([r['name'] for r in rows[0]['resources']], ['SH0', 'alias'])
        self.assertEqual(rows[1]['resources'], [{'slave': 'ARC', 'name': 'cx.lvl'}])
        self.assertEqual(rows[2]['resources'], [])

    def test_bcm_flags_are_not_bandwidth_votes(self):
        result = join(DB, '\n'.join([msg('sleep', '0x51230', '0x40000000'),
                                     msg('sleep', '0x51230', '0x6000c005'),
                                     msg('sleep', '0x30100', '0x6000c005')]))
        first, second, arc = result['messages']
        self.assertEqual(first['bcm'], {'commit': True, 'valid': False, 'vote_x': 0, 'vote_y': 0})
        self.assertEqual(second['bcm'], {'commit': True, 'valid': True, 'vote_x': 3, 'vote_y': 5})
        self.assertNotIn('bcm', arc)

    def test_x1e_arc_corner_uses_unique_little_endian_aux_entry(self):
        db = DB.replace('cx.lvl\n', 'cx.lvl [00 00 10 00 00 01]\n')
        rows = join(db, '\n'.join([msg('sleep', '0x30100', '0x2'),
                                  msg('wake', '0x30100', '0x3'),
                                  msg('wake', '0x30100', '0').replace('apps_rsc', 'other_rsc')]))['messages']
        self.assertEqual(rows[0]['rpmhpd_arc'], {'corner_index': 2, 'raw_aux_level': 256})
        self.assertEqual(rows[1]['rpmhpd_arc'], {'corner_index': 3, 'raw_aux_level': None})
        self.assertNotIn('rpmhpd_arc', rows[2])

    def test_arc_unknown_alias_and_conflicting_metadata_are_not_decoded(self):
        evt = msg('sleep', '0x30100', '0x1')
        self.assertNotIn('rpmhpd_arc', join(DB + '0x30100: unknown\n', evt)['messages'][0])
        db = DB.replace('cx.lvl\n', 'cx.lvl [00 00 10 00]\n0x30100: cx.lvl [00 00 20 00]\n')
        self.assertIsNone(join(db, evt)['messages'][0]['rpmhpd_arc']['raw_aux_level'])
        malformed = DB.replace('cx.lvl\n', 'cx.lvl [aa]\n')
        self.assertIsNone(join(malformed, evt)['messages'][0]['rpmhpd_arc']['raw_aux_level'])

    def test_empty_trace_is_no_observation_not_zero_votes(self):
        self.assertEqual(join(DB, 'other event'), {'observed': 0, 'messages': []})
        with self.assertRaises(ValueError):
            join(DB, msg('active', '0x51230', '0'))


if __name__ == '__main__':
    unittest.main()
