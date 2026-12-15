#!/usr/bin/env python3
"""Attended awake CC/VBUS disconnect A/B using MCCI 3142 fixtures.

Run on the separate control computer, never over a control path being cut.
The built-in voltage meter is at the Surface-side plug, not the load side.
"""
import argparse
from contextlib import ExitStack
import json
import os
import re
import signal
import time


class FixtureError(RuntimeError):
    pass


def emit(event, **fields):
    print(json.dumps(dict(event=event, time_ns=time.time_ns(), **fields)), flush=True)


class Switch:
    def __init__(self, dev, tty):
        self.dev = dev
        self.tty = tty
        status = self.command("status", multiline=True)
        if not re.search(r"\bModel 3142\b", status):
            raise FixtureError(f"{dev}: status does not identify a Model 3142")

    def command(self, command, *, multiline=False):
        request = f"{command}\r\n".encode("ascii")
        self.tty.reset_input_buffer()
        if self.tty.write(request) != len(request):
            raise FixtureError(f"{self.dev}: short serial write: {command}")
        lines = []
        for _ in range(32 if multiline else 1):
            line = self.tty.read_until(size=256)
            if not line:
                break
            if not line.endswith(b"\n"):
                raise FixtureError(f"{self.dev}: incomplete reply to {command}")
            lines.append(line.decode("ascii").strip())
        else:
            if multiline:
                raise FixtureError(f"{self.dev}: oversized status reply")
        if not lines:
            raise FixtureError(f"{self.dev}: no reply to {command}")
        return "\n".join(lines)

    def port(self):
        reply = self.command("port")
        if reply not in {"0", "1", "2"}:
            raise FixtureError(f"{self.dev}: bad port readback {reply!r}")
        return int(reply)

    def set_port(self, port):
        # ACK is not the selection readback and neither is voltage evidence.
        self.command(f"port {port}")
        actual = self.port()
        if actual != port:
            raise FixtureError(f"{self.dev}: requested selection {port}, read {actual}")
        emit("selection", dev=self.dev, port=actual)

    def voltage(self):
        reply = self.command("volts")
        if not re.fullmatch(r"\d{1,2}(?:\.\d+)?\s+V", reply):
            raise FixtureError(f"{self.dev}: bad voltage readback {reply!r}")
        return float(reply.split()[0])


def measure(switches, phase):
    readings = [s.voltage() for s in switches]
    emit("plug-voltage", phase=phase, readings=[
        dict(dev=s.dev, volts=v) for s, v in zip(switches, readings, strict=True)
    ])
    return readings


def await_voltage(switches, phase, accepts):
    deadline = time.monotonic() + 8
    passes = 0
    while time.monotonic() < deadline:
        if all(accepts(v) for v in measure(switches, phase)):
            passes += 1
            if passes == 3:
                return
        else:
            passes = 0
        time.sleep(0.2)
    raise FixtureError(f"{phase}: plug voltage did not stabilize in range")


def cycle(switches):
    previous = [s.port() for s in switches]
    if 0 in previous:
        raise FixtureError("each fixture must already be connected to its test load")
    # A deliberately narrow, non-PD 5 V experiment. Not a calibration claim.
    def awake(v):
        return 4.4 <= v <= 5.5

    await_voltage(switches, "baseline", awake)
    attempted = []
    failure = None
    try:
        for s, port in zip(switches, previous, strict=True):
            attempted.append((s, port))  # even a lost ACK may follow a real change
            s.set_port(0)
        await_voltage(switches, "detached", lambda v: v <= 0.5)
    except BaseException as exc:
        failure = exc
    errors = []
    for s, port in reversed(attempted):
        try:
            s.set_port(port)
        except BaseException as exc:
            errors.append(f"{s.dev}: {exc}")
    if errors:
        raise FixtureError("RESTORE FAILED; inspect fixtures locally: " + "; ".join(errors)) from failure
    await_voltage(switches, "restored", awake)
    if failure is not None:
        raise failure
    emit("awake-fixture-cycle-passed", scope="sampled Surface-side plug voltage only")


def interrupt(signum, _frame):
    raise InterruptedError(signal.Signals(signum).name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("read", "cycle"))
    p.add_argument("device", nargs="+", help="one or two explicit Model 3142 serial paths")
    args = p.parse_args()
    devices = [os.path.realpath(d) for d in args.device]
    if not 1 <= len(devices) <= 2 or len(set(devices)) != len(devices):
        p.error("specify one or two distinct serial devices")
    try:
        import serial
    except ImportError:
        p.exit(1, "pyserial 3.5 required on the separate control computer\n")
    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    try:
        with ExitStack() as stack:
            switches = [Switch(d, stack.enter_context(serial.Serial(
                d, 115200, timeout=1, write_timeout=1, exclusive=True,
            ))) for d in devices]
            if args.action == "cycle":
                cycle(switches)
            else:
                for s in switches:
                    emit("readback", dev=s.dev, port=s.port(), volts=s.voltage())
    except (OSError, FixtureError, UnicodeError) as exc:
        p.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
