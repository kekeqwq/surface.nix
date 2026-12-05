#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from importlib import import_module

readout = import_module("denali-wake-route-readout").readout

# Use the observed ftrace format. The boot clock can still display the
# pre-suspend time in machine_suspend end and syscore_resume begin.
RECORDS = [
    "sleep-42 [000] d.... 14492.000935: suspend_resume: machine_suspend[3] end",
    "sleep-42 [000] d.... 14492.000935: suspend_resume: syscore_resume[0] begin",
    "sleep-42 [000] dN... 29843.646589: suspend_resume: syscore_resume[0] end",
    "sleep-42 [000] d.h1. 29843.646648: irq_handler_entry: irq=13 name=408000.mailbox",
    "sleep-42 [000] d.h1. 29843.646650: ipcc_preclear: (qcom_ipcc_irq_fn+0x2c/0xc0) id=0x30000",
    "sleep-42 [000] d.h1. 29843.646651: irq_handler_entry: irq=246 name=glink-smem",
    "sleep-42 [000] dNh2. 29843.646701: bat_notify: (qcom_battmgr_callback+0x220/0x7e4 [qcom_battmgr]) subtype=129",
    "sleep-42 [000] ..... 29843.647333: suspend_resume: CPU_ON[1] begin",
    "<idle>-0 [001] d.h3. 29843.663829: status_reply: (qcom_battmgr_callback+0x68/0x7e4 [qcom_battmgr])",
    " sleep-worker-48 [001] ..... 29843.670328: ipcc_noirq: (qcom_ipcc_pm_resume+0x48/0x70) id=0xffffffff",
    "sleep-42 [000] ..... 29843.670349: suspend_resume: dpm_resume_noirq[16] end",
]
LOSS = "\n".join(
    f"/sys/kernel/tracing/instances/test/per_cpu/cpu{cpu}/stats:{key}: 0"
    for cpu in range(2) for key in ("overrun", "commit overrun", "dropped events")
)


def trace(records=RECORDS, lost=0):
    n = len(records)
    return f"# tracer: nop\n# entries-in-buffer/entries-written: {n}/{n + lost}   #P:2\n" + "\n".join(records)


class WakeRouteReadout(unittest.TestCase):
    def test_returns_early_and_late_routes_without_attribution(self):
        r = readout(trace(), LOSS)
        self.assertEqual(len(RECORDS), r["trace_records"])
        self.assertEqual("ipcc_preclear", r["records"][1]["name"])
        self.assertEqual("before-first-CPU_ON", r["records"][1]["phase"])
        self.assertEqual("CPU_ON-or-later", r["records"][-1]["phase"])
        self.assertIn("no firmware wake reason inferred", r["evidence"])

    def test_competing_wake_comes_before_ipcc(self):
        records = RECORDS[:3] + ["sleep-42 [000] d.h1. 29843.646633: wake_irq: (pm_system_irq_wakeup+0x8/0x98) irq=229"] + RECORDS[3:]
        r = readout(trace(records), LOSS)
        self.assertEqual("wake_irq", r["records"][0]["name"])

    def test_no_secondary_cpu_marker_is_not_early_evidence(self):
        r = readout(trace([r for r in RECORDS if "CPU_ON" not in r]), LOSS)
        self.assertIsNone(r["boundaries"]["first_cpu_on"])
        self.assertEqual("cpu-on-boundary-unavailable", r["records"][0]["phase"])

    def test_incomplete_or_lossy_capture_is_rejected(self):
        for data, losses in [(trace(lost=1), LOSS), (trace(), LOSS.replace("events: 0", "events: 1", 1)),
                             (trace(), "\n".join(LOSS.splitlines()[:-1])), (trace(RECORDS[:-1]), LOSS),
                             (trace(RECORDS[::-1]), LOSS), (trace([RECORDS[0], *RECORDS]), LOSS)]:
            with self.subTest(data=data[:80], losses=losses[-50:]), self.assertRaises(ValueError):
                readout(data, losses)


if __name__ == "__main__":
    unittest.main()
