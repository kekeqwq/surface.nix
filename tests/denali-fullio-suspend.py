#!/usr/bin/env python3
"""Test the Denali systemd pre/post state machine without audio or suspend."""

from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest

MOD = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-fullio-suspend.py'))
prepare, restore, error = (MOD[name] for name in ('prepare', 'restore', 'SuspendError'))
HOLDER, KEEPER = (MOD[name] for name in ('HOLDER', 'KEEPER'))


class Session:
    deep = True
    manager = True
    clients = False
    late_client = False
    holder_stream_count = 1
    initial_pcm = 'state: RUNNING'
    stuck_pcm = False
    pcm_close_polls = 0
    stop_fails = False
    start_fails = False

    def __init__(self):
        self.units = {HOLDER: 'active', KEEPER: 'active'}
        self.calls = []

    def is_deep(self):
        return self.deep

    def has_manager(self):
        return self.manager

    def active_state(self, unit):
        return self.units[unit]

    def check_pcm(self):
        pass

    def streams(self):
        active = self.units[HOLDER] == 'active'
        return ((['fullio-graph-holder'] * self.holder_stream_count if active else []) +
                (['client'] if self.clients or (self.late_client and not active) else []))

    def playback_state(self):
        if self.units[HOLDER] == 'active':
            return self.initial_pcm
        if self.stuck_pcm:
            return 'state: RUNNING'
        if self.pcm_close_polls:
            self.pcm_close_polls -= 1
            return 'state: SETUP'
        return 'closed'

    def systemctl(self, action, unit):
        self.calls.append((action, unit))
        self.units[unit] = 'inactive' if action == 'stop' else 'active'
        if (action == 'stop' and self.stop_fails) or (action == 'start' and self.start_fails):
            raise error('ambiguous request')


class ModePolicy(unittest.TestCase):
    def test_explicit_deep_takes_precedence_over_selected_s2idle(self):
        self.assertTrue(MOD['uses_deep']('[Sleep]\nMemorySleepMode=deep\nSuspendState=mem', '[s2idle] deep'))

    def test_legacy_policy_observes_selected_mode(self):
        self.assertTrue(MOD['uses_deep']('[Sleep]\n# SuspendState=freeze', 's2idle [deep]'))
        self.assertFalse(MOD['uses_deep']('[Sleep]', '[s2idle] deep'))

    def test_no_fallback_or_unsupported_policy(self):
        for config, modes in (
            ('MemorySleepMode=deep\nSuspendState=mem', '[s2idle]'),
            ('MemorySleepMode=deep s2idle\nSuspendState=mem', 's2idle [deep]'),
            ('MemorySleepMode=deep\nSuspendState=mem freeze', 's2idle [deep]'),
            ('MemorySleepMode=deep', 's2idle [deep]'),
            ('MemorySleepMode=deep\nSuspendState=mem\nMemorySleepMode=', 's2idle [deep]'),
        ):
            with self.subTest(config=config), self.assertRaises(error):
                MOD['uses_deep']('[Sleep]\n' + config, modes)


class Suspend(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marker = Path(tmp.name) / 'ownership'
        self.session = Session()

    def pre(self, **kwargs):
        prepare(self.session, self.marker, 'this-cycle', log=lambda _: None,
                **({'sleep': lambda _: None} | kwargs))

    def post(self, invocation='this-cycle'):
        restore(self.session, self.marker, invocation, log=lambda _: None)

    def test_exactly_one_start_after_acknowledged_stop(self):
        self.pre()
        self.assertEqual(self.session.playback_state(), 'closed')
        self.post()
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER), ('start', HOLDER)])

    def test_non_deep_and_no_session_pass_without_mutation(self):
        self.session.deep = False
        self.pre()
        self.session.deep, self.session.manager = True, False
        self.pre()
        self.post()
        self.assertEqual(self.session.calls, [])

    def test_wait_for_wsa_uses_natural_runtime_suspend(self):
        states = iter(['active', 'suspending', 'suspended', 'suspended'])
        self.session.wsa_runtime_state = lambda: next(states)
        waits = []
        self.pre(wait_wsa=True, sleep=waits.append)
        self.assertEqual(waits, [0.1, 0.1])
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER), ('start', HOLDER)])

    def test_wait_timeout_keeps_ownership_for_one_normal_restore(self):
        self.session.wsa_runtime_state = lambda: 'active'
        waits = []
        with self.assertRaisesRegex(error, 'WSA runtime suspend was not observed'):
            self.pre(wait_wsa=True, sleep=waits.append)
        self.assertEqual(waits, [0.1] * 60)
        self.post()
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER), ('start', HOLDER)])

    def test_wait_fails_closed_if_pcm_opens_again(self):
        def reopens():
            self.session.late_client = True
            return 'suspended'
        self.session.wsa_runtime_state = reopens
        with self.assertRaisesRegex(error, 'graph changed'):
            self.pre(wait_wsa=True)
        self.assertEqual(self.session.calls, [('stop', HOLDER)])

    def test_inactive_holder_is_not_started(self):
        self.session.units[HOLDER] = 'inactive'
        self.pre()
        self.post()
        self.assertEqual(self.session.calls, [])

    def test_client_stream_prevents_suspend_without_mutation(self):
        self.session.clients = True
        with self.assertRaisesRegex(error, 'client audio'):
            self.pre()
        self.post()
        self.assertEqual(self.session.calls, [])

    def test_missing_or_duplicate_holder_stream_is_not_reported_as_client(self):
        for count in (0, 2):
            self.session.holder_stream_count = count
            with self.subTest(count=count), self.assertRaisesRegex(error, 'exactly one running'):
                self.pre()
        self.assertFalse(self.marker.exists())
        self.post()
        self.assertEqual(self.session.calls, [])

    def test_nonrunning_pcm_is_not_reported_as_client(self):
        self.session.initial_pcm = 'state: SETUP'
        with self.assertRaisesRegex(error, 'PCM was not running'):
            self.pre()
        self.assertFalse(self.marker.exists())
        self.post()
        self.assertEqual(self.session.calls, [])

    def test_client_arriving_after_stop_aborts_and_restores_holder_once(self):
        self.session.late_client = True
        with self.assertRaisesRegex(error, 'graph changed'):
            self.pre()
        self.post()
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER), ('start', HOLDER)])

    def test_delayed_pcm_closure_within_attended_budget(self):
        self.session.pcm_close_polls = 24  # 6 s, beyond the old 3-second guard.
        waits = []
        prepare(self.session, self.marker, 'this-cycle', sleep=waits.append, log=lambda _: None)
        self.assertEqual(sum(waits), 6)
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER), ('start', HOLDER)])

    def test_open_pcm_aborts_and_restores_acknowledged_stop(self):
        self.session.stuck_pcm = True
        with self.assertRaisesRegex(error, 'did not close'):
            self.pre()
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER), ('start', HOLDER)])

    def test_keeper_failure_blocks_restart(self):
        self.pre()
        self.session.units[KEEPER] = 'failed'
        with self.assertRaisesRegex(error, 'keeper inactive'):
            self.post()
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER)])

    def test_stop_failure_does_not_get_reversed_by_guess(self):
        self.session.stop_fails = True
        with self.assertRaisesRegex(error, 'ambiguous'):
            self.pre()
        with self.assertRaisesRegex(error, 'not acknowledged'):
            self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER)])

    def test_start_failure_no_retry(self):
        self.pre()
        self.session.start_fails = True
        with self.assertRaisesRegex(error, 'ambiguous'):
            self.post()
        self.post()
        self.assertEqual(self.session.calls, [('stop', HOLDER), ('start', HOLDER)])

    def test_wrong_invocation_never_gets_to_start(self):
        self.pre()
        with self.assertRaisesRegex(error, 'does not match'):
            self.post('another-cycle')
        self.assertEqual(self.session.calls, [('stop', HOLDER)])


if __name__ == '__main__':
    unittest.main()
