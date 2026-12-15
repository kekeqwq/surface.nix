#!/usr/bin/env python3
import contextlib
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "fixture", Path(__file__).resolve().parents[1] / "scripts/denali-vbus-fixture.py"
)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class Tty:
    def __init__(self, name, port):
        self.pending = []
        self.commands = []
        self.port = port
        self.name = name
        self.disconnect_voltage = b"0.18 V\r\n"
        self.status_header = b"Model 3142\r\n"
        self.lose_ack = set()

    def reset_input_buffer(self):
        self.pending.clear()

    def write(self, packet):
        self.commands.append(packet)
        if packet == b"status\r\n":
            self.pending = [self.status_header, b"other status line\r\n"]
        elif packet == b"port\r\n":
            self.pending = [f"{self.port}\r\n".encode()]
        elif packet.startswith(b"port "):
            self.port = int(packet[5:])
            if self.port not in self.lose_ack:
                self.pending = [f"p{self.port}\r\n".encode()]
        elif packet == b"volts\r\n":
            self.pending = [b"5.00 V\r\n" if self.port else self.disconnect_voltage]
        else:
            raise AssertionError(packet)
        return len(packet)

    def read_until(self, size):
        return self.pending.pop(0) if self.pending else b""


class Cycle(unittest.TestCase):
    def setUp(self):
        self.a = Tty("a", 1)
        self.b = Tty("b", 2)
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        now = [0]

        def sleep(s):
            now[0] += s

        self.enterContext(patch.object(fixture.time, "sleep", sleep))
        self.enterContext(patch.object(fixture.time, "monotonic", lambda: now[0]))

    def cycle(self):
        fixture.cycle([fixture.Switch(t.name, t) for t in (self.a, self.b)])

    def test_two_ports_restore_original_selections(self):
        self.cycle()
        self.assertIn('"event": "awake-fixture-cycle-passed"', self.output.getvalue())
        self.assertEqual((1, 2), (self.a.port, self.b.port))
        self.assertIn(b"port 0\r\n", self.a.commands)
        self.assertIn(b"port 0\r\n", self.b.commands)

    def test_cut_ack_without_cut_voltage_fails_and_restores(self):
        self.b.disconnect_voltage = b"5.00 V\r\n"
        with self.assertRaisesRegex(fixture.FixtureError, "detached: plug voltage"):
            self.cycle()
        self.assertEqual((1, 2), (self.a.port, self.b.port))

    def test_missing_cut_ack_restores_even_the_ambiguous_write(self):
        self.b.lose_ack.add(0)
        with self.assertRaisesRegex(fixture.FixtureError, "no reply to port 0"):
            self.cycle()
        self.assertEqual((1, 2), (self.a.port, self.b.port))

    def test_restore_failure_does_not_skip_other_switch(self):
        self.b.lose_ack.add(2)
        with self.assertRaisesRegex(fixture.FixtureError, "RESTORE FAILED"):
            self.cycle()
        self.assertEqual(1, self.a.port)
        self.assertIn(b"port 1\r\n", self.a.commands)

    def test_wrong_model_never_writes_port(self):
        self.b.status_header = b"Model 3141\r\n"
        with self.assertRaisesRegex(fixture.FixtureError, "Model 3142"):
            self.cycle()
        self.assertNotIn(b"port 0\r\n", self.a.commands + self.b.commands)

    def test_unknown_voltage_is_not_zero_and_restores(self):
        self.b.disconnect_voltage = b"0 mV\r\n"
        with self.assertRaisesRegex(fixture.FixtureError, "bad voltage readback"):
            self.cycle()
        self.assertEqual((1, 2), (self.a.port, self.b.port))


if __name__ == "__main__":
    unittest.main()
