"""Synthetic notebook snapshots. No hardware access."""
import unittest
from scripts.collect_system_info import build_system_info
from scripts.collect_gpu_driver import build_gpu_info
from scripts.report_decision import prepare_delivery
from scripts.report_markdown_report import render_markdown_report
from scripts.report_html_report import render_html_report


def machine(power=None, kind=2):
    raw = {"computer_system": {"PCSystemType": kind}, "portable_power": power,
           "gpus": [{"Name": "Intel(R) Iris Xe Graphics"}, {"Name": "NVIDIA GeForce RTX 4060 Laptop GPU"}],
           "gpu_preferences": {"X6Game.exe": "GpuPreference=2;"}}
    return {"schema_version": "m2.v1", "redaction": {"applied": True}, "lang": "zh-CN",
            "system": build_system_info(raw), "gpu": build_gpu_info(raw), "triage": {"branch": "performance"}}


class LaptopTests(unittest.TestCase):
    def test_battery_and_thermal_data_only_contribute_context(self):
        report = machine({"supply": "NotPresent", "saving": "On", "battery": "Discharging"})
        samples = [{"source": "other", "at": f"2026-12-23T12:00:{i*2:02}Z",
                    "readings": {"gpu_c": 65+i*3, "gpu_w": 95-4*i, "gpu_mhz": 2200-100*i, "fps": 60-4*i}}
                   for i in range(7)]
        data = prepare_delivery(report, monitor_samples=samples)
        for doc in (render_markdown_report(data), render_html_report(data)):
            for expected in ("电池供电", "节能已开启", "游戏实际使用的显卡未知", "频率下降", "功耗下降"):
                self.assertIn(expected, doc)
        self.assertNotIn("battery", str(data["analysis"]["rule_ids"]))

    def test_log_adapter_beats_windows_preference(self):
        report = machine({"supply": "Adequate", "saving": "Off"})
        report["triage"] = {"branch": "crash_in_play"}
        report["crash_evidence"] = {"incident_records": [{"time_utc": "2026-12-23T12:00:00Z",
            "kind": "crash_context", "rhi": {"adapter_name": "Intel(R) Iris Xe Graphics"},
            "matched_rule_ids": ["dxgi_device_removed"]}]}
        scope = prepare_delivery(report)["analysis"]["scope"]
        self.assertIn("故障记录显示使用核显", str(scope["laptop"]))
        self.assertIn("外接电源", str(scope["laptop"]))
        self.assertIn("高性能", str(scope["laptop"]))
        self.assertNotIn("laptop", prepare_delivery(machine(kind=1))["analysis"]["scope"])
        self.assertIn("供电未知", str(prepare_delivery(machine())["analysis"]["scope"]["laptop"]))
        report["input"] = {"system_stop": True}
        self.assertNotIn("laptop", prepare_delivery(report)["analysis"]["scope"])

    def test_enumeration_is_not_selection_and_a_choice_must_cover_this_session(self):
        from scripts.parse_ue_log_parser import parse_ue_logs
        from scripts.parse_crash_correlator import correlate_evidence
        report = machine()
        report["input"] = {"incident_at": "2026-12-23T12:00:20Z"}
        prefix = (
            "2026-12-23T12:00:00Z LogD3D12RHI: Found D3D12 adapter 0: Intel(R) Iris Xe Graphics (VendorId: 8086)\n"
            "2026-12-23T12:00:01Z LogD3D12RHI: Found D3D12 adapter 1: NVIDIA GeForce RTX 4060 Laptop GPU (VendorId: 10DE)\n")
        suffix = "2026-12-23T12:00:28Z LogD3D12RHI: Error: DXGI_ERROR_DEVICE_REMOVED\n"

        def laptop(choices, branch="performance"):
            report["triage"]["branch"] = branch
            parsed = parse_ue_logs({"logs": [{"head_raw": (prefix + choice + suffix).encode()} for choice in choices]})
            report["crash_evidence"] = correlate_evidence(parsed, {}, {}, {}, report, [])
            return str(prepare_delivery(report)["analysis"]["scope"]["laptop"])

        discrete = "2026-12-23T12:00:03Z LogD3D12RHI: Chosen D3D12 Adapter Id = 1\n"
        integrated = discrete.replace("= 1", "= 0")
        self.assertIn("使用独显", laptop([discrete]))
        self.assertIn("使用核显", laptop([integrated]))
        for rows in ([""], [integrated, discrete], [discrete + integrated], [discrete.replace("12:00:03", "12:00:21")]):
            self.assertIn("实际使用的显卡未知", laptop(rows))
        self.assertIn("实际使用的显卡未知", laptop([""], "crash_in_play"))
        report["input"]["incident_at"] = "2026-12-23T13:00:20Z"
        self.assertIn("实际使用的显卡未知", laptop([discrete]))

    def test_gpu_preferences_are_only_clues_for_the_game_executable(self):
        from scripts.collect_gpu_driver import build_gpu_info
        for entries, expected in (
            ({r"D:\Infinity Nikki\Launcher.exe": "GpuPreference=2;"}, False),
            ({"X6Game.exe": "GpuPreference=20;"}, False),
            ({"X6Game.exe": "GpuPreference=2;", "X6Game-Win64-Shipping.exe": "GpuPreference=1;"}, None),
            ({"X6Game-Win64-Shipping.exe": "GpuPreference=2;"}, True),
        ):
            with self.subTest(entries=entries):
                gpu = build_gpu_info({"gpu_preferences": entries})
                self.assertIs(gpu["user_gpu_preference"]["explicit_high_performance_found"], expected)

    def test_mobile_amd_integrated_graphics_and_ups(self):
        gpu = build_gpu_info({"gpus": [{"Name": "AMD Radeon 780M Graphics"}, {"Name": "AMD Radeon RX 7600M XT"}]})
        self.assertTrue(gpu["has_discrete_gpu"] and gpu["has_integrated_gpu"])
        self.assertIsNone(build_system_info({"portable_power": {"supply": "Adequate"}})["portable"])
        tablet = build_system_info({"enclosure": {"ChassisTypes": [31]}, "portable_power": {"supply": "Inadequate"}})
        self.assertEqual(tablet["portable"], {"supply": "limited", "saving": None})
