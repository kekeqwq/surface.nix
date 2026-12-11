#!/usr/bin/env python3
import runpy
import unittest
from pathlib import Path

module = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-rpmh-votes.py'))
join, final_window = module['join'], module['final_window']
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
        self.assertEqual(join(DB, msg('active', '0x30100', '0'))['messages'][0]['state'], 'active')
        with self.assertRaises(ValueError):
            join(DB, msg('invalid', '0x51230', '0'))


class FinalWindow(unittest.TestCase):
    stats = '--- /sys/kernel/tracing/instances/test/per_cpu/cpu0/stats ---\noverrun: 0\ncommit overrun: 0\ndropped events: 0\n'

    def line(self, payload, task='systemd-sleep-7'):
        return f'   {task}  [000] d.... 12.340000: {payload}'

    def check(self, events, stats=None, missed=0):
        rows = [self.line('suspend_resume: machine_suspend[3] begin'),
                self.line('suspend_resume: machine_suspend[3] end')]
        trace = f'# entries-in-buffer/entries-written: {len(events)+2}/{len(events)+2}   #P:1\n'
        profile = '\n'.join(f'{name} {sum(name+":" in event for event in events)} {missed}'
                            for name in ('rpmh_invalidate_probe', 'rpmh_flush_return_probe'))
        return final_window(DB, trace + '\n'.join(events + rows), self.stats if stats is None else stats, profile)

    def writes(self, data):
        return msg('sleep', '0x51230', data).replace('  idle', '  systemd-sleep-7')

    def test_ignores_awake_programming_and_matches_equal_timestamp_order(self):
        result = self.check([msg('sleep', '0x51230', '0x6000c005').replace('idle', 'idle-0'),
                             self.line('rpmh_invalidate_probe: (rpmh_rsc_invalidate)'),
                             self.writes('0x40000000'), self.line('rpmh_flush_return_probe: (rpmh_flush) result=0')])
        self.assertEqual(result['status'], 'observed_final_linux_rebuild')
        self.assertEqual(result['observed'], 1)
        self.assertFalse(result['messages'][0]['bcm']['valid'])

    def test_losses_cache_reuse_and_later_writes_do_not_turn_into_zero(self):
        flush = self.line('rpmh_flush_return_probe: (rpmh_flush) result=0')
        mark = self.line('rpmh_invalidate_probe: (rpmh_rsc_invalidate)')
        sample = [mark, self.writes('0x40000000'), flush]
        self.assertEqual(self.check(sample, self.stats.replace('overrun: 0', 'overrun: 2'))['status'],
                         'trace_loss_or_unverified')
        self.assertEqual(self.check(sample, missed=1)['status'], 'probe_loss_or_unverified')
        self.assertEqual(self.check(sample + [flush])['status'], 'cache_reuse_or_rebuild_not_observed')
        self.assertEqual(self.check(sample + [self.writes('0x60000001')])['status'],
                         'interleaved_programming_unattributed')


class ArcWindow(unittest.TestCase):
    group = 'denali_suspend_7'
    sync = f'rpmh_write_arc_return_{group}'
    async_ = f'rpmh_write_async_arc_return_{group}'
    start = 'suspend_resume: suspend_enter[3] begin'
    handoff = 'suspend_resume: machine_suspend[3] begin'
    wake = 'suspend_resume: machine_suspend[3] end'

    def check(self, entries, *, missed=0):
        trace = f'# entries-in-buffer/entries-written: {len(entries)}/{len(entries)}   #P:1\n'
        trace += '\n'.join(f'    kworker-2 [003] d.... 1.000: {p}' for p in entries)
        profile = f'{self.sync} 8 {missed}\n{self.async_} 20 0\n'
        return module['arc_window'](DB, trace, FinalWindow.stats, profile, self.group)

    def test_reports_request_even_without_tcs_programming_and_excludes_awake_edges(self):
        active = msg('active', '0x30100', '0x2').split(': rpmh_send_msg:', 1)[1]
        programming = f'rpmh_send_msg:{active}'
        api = f'{self.async_}: (rpmh_write_async) state=0 addr=0x30100 data=0 count=1 result=0'
        report = self.check([programming, self.start, api, programming, self.handoff, self.wake, api])
        self.assertEqual(report['status'], 'observed_arc_activity')
        self.assertEqual([(r['kind'], r['state'], r['data']) for r in report['events']],
                         [('api_return', 'sleep', '0'), ('programming', 'active', '0x2')])
        self.assertNotIn('controller', report['events'][0])
        self.assertEqual(self.check([self.start, self.handoff, self.wake])['status'], 'no_arc_activity_observed')
        self.assertEqual(self.check([self.start, self.handoff, self.wake], missed=1)['status'],
                         'probe_loss_or_unverified')
        self.assertEqual(self.check([self.handoff, self.wake])['status'], 'no_unique_deep_boundary')
        self.assertEqual(self.check([self.start, api.replace('count=1', 'count=2'), self.handoff, self.wake])['status'],
                         'unsupported_multi_command_return')


class LpassWindow(unittest.TestCase):
    group = 'denali_suspend_7'
    pre = 'suspend_resume: machine_suspend[3] begin'
    post = 'suspend_resume: machine_suspend[3] end'
    mclk = f'q6prm_mclk_result_{group}'
    unvote = f'wsa_unvote_return_{group}'
    vote = f'wsa_vote_return_{group}'

    def check(self, entries, *, missed=0, lost=False):
        n = len(entries)
        header = f'# entries-in-buffer/entries-written: {n}/{n + lost}   #P:1\n'
        trace = header + '\n'.join(f'    kworker-2 [003] d.... 1.000: {p}' for p in entries)
        profile = f'{self.mclk} 4 {missed}\n{self.vote} 0 0\n{self.unvote} 2 0\n'
        return module['lpass_window'](trace, FinalWindow.stats, profile, self.group)

    def test_return_is_distinct_from_ccf_and_post_wake(self):
        report = self.check([f'{self.mclk}: (q6prm+0x1 <- q6dsp) id=0x314 rate=0 result=-110',
                             'clk_unprepare_complete: LPASS_CLK_ID_WSA_CORE_TX_MCLK',
                             f'{self.unvote}: (q6prm+0x1) core=2 result=0', self.pre, self.post,
                             f'{self.mclk}: id=0x314 rate=19200000 result=0'])
        self.assertEqual(report['status'], 'observed_host_returns')
        self.assertEqual([(r['phase'], r['operation'], r['id'], r['result']) for r in report['calls']],
                         [('pre', 'mclk_release', 0x314, -110), ('pre', 'core_release', 2, 0),
                          ('post', 'mclk_request', 0x314, 0)])
        self.assertEqual(report['clock_edges'][0]['phase'], 'pre')

    def test_no_return_is_not_success_and_checks_quality(self):
        self.assertEqual(self.check([self.pre, self.post])['status'], 'no_target_return_observed')
        self.assertEqual(self.check([self.pre, self.post], missed=1)['status'], 'probe_loss_or_unverified')
        self.assertEqual(self.check([self.pre, self.post], lost=True)['status'], 'trace_loss_or_unverified')
        self.assertEqual(self.check([self.pre, self.pre, self.post])['status'], 'no_unique_deep_boundary')
        self.assertEqual(self.check([self.pre, self.post, f'{self.mclk}: malformed'])['status'],
                         'unparsed_lpass_return')


if __name__ == '__main__':
    unittest.main()
