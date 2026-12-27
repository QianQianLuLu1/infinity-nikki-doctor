"""Bounded sensor sampling, imports and capability/consent boundaries."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import actions_approval as gate, report_decision as delivery
from scripts.collect_monitor import load_monitor
from scripts.validate import ValidationError
from test_v07_delivery import run_cli


class SensorTests(unittest.TestCase):
    def test_sensor_capability_and_isolated_approval(self):
        raw = json.loads(run_cli("--symptom", "performance")[1])
        self.assertNotIn("LibreHardwareMonitor", str(raw["repair_plan"]["agent"]))
        caps = {"diagnostics": True, "sensor_read": True}
        with self.assertRaises(ValueError):
            delivery.prepare_delivery(raw, capabilities={"diagnostics": True}, monitor_source="lhm")
        rep = delivery.prepare_delivery(raw, capabilities=caps, monitor_source="lhm")
        plan = rep["repair_plan"]
        self.assertIn("LibreHardwareMonitor", str(plan["agent"]))
        args = {"current_plan_id": plan["plan_id"]}
        with patch("scripts.collect_monitor.run_powershell_script") as proc:
            with self.assertRaises(gate.ApprovalError):
                gate.approve_plan(plan, "执行全部 A 项", **args)
            with self.assertRaises(gate.ApprovalError):
                delivery.monitor_delivery(rep, plan, **args)
            proc.assert_not_called()
            proc.return_value = {"ok": True, "stdout": json.dumps([
                {"at": "2026-12-22T12:12:14Z", "readings": [
                    {"Identifier": "/gpu-nvidia/0/temperature/0", "Name": "GPU Core", "Value": 75},
                    {"Identifier": "/gpu-nvidia/0/load/0", "Name": "GPU Core", "Value": 95},
                    {"Identifier": "/gpu-nvidia/0/clock/0", "Name": "GPU Core", "Value": 1890},
                    {"Identifier": "/intelcpu/0/power/0", "Name": "CPU Package", "Value": 87},
                    {"Identifier": "/private/1/fan/0", "Name": "Secret", "Value": 123},
                ]}])}
            live = gate.start_next(gate.approve_plan(plan, "执行 A1", **args), **args)
            result = delivery.monitor_delivery(rep, live, **args)
            with self.assertRaises(gate.ApprovalError):
                delivery.monitor_delivery(rep, live, **args)
            self.assertEqual(proc.call_count, 1)
            trace = result["monitoring"][0]
            self.assertEqual(trace["source"], "lhm")
            self.assertIn("root\\LibreHardwareMonitor", proc.call_args.args[0])
            self.assertEqual(set(trace["metrics"]), {"gpu_c", "gpu_pct", "gpu_mhz", "cpu_w"})
            self.assertNotIn("Secret", str(result))
            self.assertNotIn("/intelcpu", str(result))

    def test_cli_source_requires_duration_and_no_fake_values(self):
        self.assertEqual(run_cli("--monitor-source", "ohm")[0], 2)
        self.assertEqual(run_cli("--monitor-source", "untrusted", "--monitor-seconds", "3")[0], 2)
        with patch("scripts.collect_monitor.run_powershell_script", return_value={"ok": False}) as proc:
            r = json.loads(run_cli("--monitor-source", "ohm", "--monitor-seconds", "12")[1])
            self.assertIn("root\\OpenHardwareMonitor", proc.call_args.args[0])
            self.assertFalse(r["monitoring"][0]["sample_count"])
            self.assertIn("sensor_unavailable", r["monitoring"][0]["warnings"])

    def test_dual_header_and_ambiguous_hardware(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "example.csv"
            headers = ",/amdcpu/0/temperature/0,/gpu-nvidia/0/clock/0,/gpu-nvidia/0/temperature/0\n"
            labels = 'Time,"CPU Package","GPU Core","GPU Core"\n'
            rows = "".join(f"12/24/2026 10:15:{2*i:02},68,{1900-i*60},{71+i}\n" for i in range(9))
            path.write_text(headers + labels + rows)
            result = load_monitor(path, offset="+08:00")
            self.assertEqual(result["start_utc"], "2026-12-24T02:15:00+00:00")
            self.assertEqual(result["metrics"]["gpu_c"]["max"], 79)
            self.assertEqual(result["source"], "lhm_csv")
            r = json.loads(run_cli("--monitor-file", str(path), "--monitor-offset", "+08:00")[1])
            self.assertEqual(r["analysis"]["scope"]["performance_step"], "thermal")
            path.write_text(headers.replace("nvidia/0/clock", "nvidia/1/clock") + labels + rows)
            bad = load_monitor(path)
            self.assertEqual(set(bad["metrics"]), {"cpu_c"})
            self.assertIn("ambiguous", bad["warnings"])
            path.write_text(headers + labels + rows + headers + labels)
            with self.assertRaises(ValidationError):
                load_monitor(path)

    def test_adjacent_sources_do_not_create_a_gpu_trial(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "frames.csv"
            q = Path(td) / "hw.csv"
            p.write_text("Application,TimeInSeconds,DisplayedTime,GPUBusy\n" +
                         "".join(f"X6Game.exe,{i/30},33.33,12\n" for i in range(600)))
            q.write_text("Date,Time,GPU Core Load [%],GPU Board Power [W]\n" +
                         "".join(f"24.12.2026,10:15:{i*2:02},99,192\n" for i in range(10)))
            r = json.loads(run_cli("--monitor-file", str(p), "--monitor-file", str(q), "--target-fps", "60",
                                   "--monitor-start", "2026-12-24T10:15:05+08:00", "--monitor-offset", "+08:00")[1])
            self.assertEqual(r["analysis"]["scope"]["trace_overlap_s"], 13)
            self.assertNotEqual(r["analysis"]["scope"]["performance_step"], "shadow_down")
            self.assertEqual(r["monitoring"][0]["metrics"]["gpu_busy_ms"]["avg"], 12)
            self.assertEqual(r["monitoring"][1]["metrics"]["gpu_w"]["avg"], 192)
