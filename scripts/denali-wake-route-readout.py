#!/usr/bin/env python3
"""Read a saved Denali --next-deep trace. Never infer the firmware wake reason."""
import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path


HEADER = re.compile(r"entries-in-buffer/entries-written: (\d+)/(\d+)\s+#P:(\d+)")
EVENT = re.compile(r"\[(\d+)\]\s+\S+\s+(\d+\.\d+):\s+(\w+):\s*(.*)$")
LOSS = re.compile(r"/cpu(\d+)/stats:(overrun|commit overrun|dropped events):\s+(\d+)$")


@dataclass(frozen=True)
class Event:
    cpu: int
    time: str
    name: str
    detail: str


def readout(trace, losses):
    h = HEADER.search(trace)
    if h is None:
        raise ValueError("missing trace header")
    retained, written, cpus = map(int, h.groups())
    rows = (line for line in trace.splitlines() if line.strip() and not line.startswith("#"))
    events = []
    for line in rows:
        match = EVENT.search(line)
        if not match:
            raise ValueError("unrecognized trace record")
        cpu, timestamp, name, detail = match.groups()
        events.append(Event(int(cpu), timestamp, name, detail))
    if not retained or len(events) != retained or retained != written:
        raise ValueError("missing/lost ring records")
    counts = set()
    for line in losses.splitlines():
        match = LOSS.search(line)
        if not match or int(match[3]) != 0:
            raise ValueError("malformed or nonzero loss counter")
        counts.add((int(match[1]), match[2]))
    # #P is the number of online CPUs at readback. Require a full counter
    # set for each reported CPU, and at least one for every CPU in the trace.
    seen = {cpu for cpu, _ in counts}
    keys = {"overrun", "commit overrun", "dropped events"}
    if len(seen) < cpus or counts != {(cpu, key) for cpu in seen for key in keys} or not {
        event.cpu for event in events
    } <= seen:
        raise ValueError("incomplete per-CPU loss accounting")

    def boundary(pattern):
        hits = [i for i, e in enumerate(events) if e.name == "suspend_resume" and re.fullmatch(pattern, e.detail)]
        if len(hits) != 1:
            raise ValueError(f"expected exactly one boundary: {pattern}")
        return hits[0]

    mach = boundary(r"machine_suspend\[3\] end")
    core = boundary(r"syscore_resume\[0\] end")
    noirq = boundary(r"dpm_resume_noirq\[\d+\] end")
    if not mach < core < noirq:
        raise ValueError("invalid deep return order")
    # The traceon trigger can omit the record that first turns recording on.
    # Only classify delivered interrupts strictly between the resume markers.
    first_cpu_on = next((i for i in range(core + 1, noirq) if events[i].name == "suspend_resume"
                         and re.fullmatch(r"CPU_ON\[\d+\] begin", events[i].detail)), None)
    records = []
    names = {
        "irq_handler_entry", "ipcc_preclear", "ipcc_noirq", "bat_notify", "status_reply", "wake_irq",
        # The parallel ring uses these older names for the same probe sites.
        "battery_notification", "status_response", "wakeup_source_activate",
    }
    for i in range(mach + 1, noirq):
        e = events[i]
        if e.name in names:
            phase = ("syscore-resume" if i < core else "cpu-on-boundary-unavailable" if first_cpu_on is None
                     else "before-first-CPU_ON" if i < first_cpu_on else "CPU_ON-or-later")
            records.append({**asdict(e), "phase": phase})
    return {
        "evidence": "Linux return window only; no firmware wake reason inferred",
        "trace_records": retained,
        "boundaries": {
            "machine_return": asdict(events[mach]),
            "syscore_return": asdict(events[core]),
            "first_cpu_on": None if first_cpu_on is None else asdict(events[first_cpu_on]),
            "noirq_return": asdict(events[noirq]),
        },
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Saved directory containing events and losses")
    args = parser.parse_args()
    try:
        result = readout((args.archive / "events").read_text(), (args.archive / "losses").read_text())
    except (OSError, ValueError) as error:
        parser.exit(1, f"Unqualified capture: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
