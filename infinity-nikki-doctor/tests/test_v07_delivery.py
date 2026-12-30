"""Exercise v0.7 through the real CLI, replacing only Windows and file probes."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch, Mock

from scripts import run_diagnosis as cli
from scripts import actions_approval as gate
from scripts.report_decision import prepare_delivery, result_delivery


def run_cli(*args, fmt="json", **overrides):
    fixtures = {
        "collect_raw_cim": {"ok": True, "blocks": {}}, "collect_gpu_usage": {}, "discover_game_path": {},
        "collect_log_sources": {}, "build_runtime_report": {}, "scan_shader_caches": [], "inspect_game_layout": {},
        "inspect_game_config": {}, "collect_crash_events": {}, "collect_wer_files": {}, "inspect_path_and_storage": {},
        **overrides}
    with patch.multiple(cli, **{k: Mock(return_value=v) for k, v in fixtures.items()}):
        with redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as error:
            status = cli.main(["--no-history", "--format", fmt, *args])
            if status == 3:
                raise AssertionError(error.getvalue())
            return status, output.getvalue()


class DeliveryTests(unittest.TestCase):
    def test_unverified_tip_and_static_settings_cannot_suggest_repairs(self):
        result, raw = run_cli("--emit-actions", "--symptom", "crash_in_play", "--symptom-hint",
                              "听说改 PSOVersion.ini 并置只读，关光追能解决闪退，靠谱吗？",
                              inspect_game_config={"user_engine_ini": {"exists": True,
                                                   "overridden_keys": ["r.ScreenPercentage"]}},
                              scan_shader_caches=[{"exists": True, "file_count": 1200, "total_gb": 19}])
        self.assertEqual(result, 0)
        data = json.loads(raw)
        self.assertEqual(data["analysis"]["status"], "insufficient")
        self.assertFalse(data["top_reasons"])
        self.assertFalse(data["actions"]["items"])
        self.assertFalse(data["triage"]["actions_planned"])
        self.assertFalse(data["repair_plan"]["agent"])
        self.assertFalse(any(c["emphasized"] for c in data["guide_cards"]))
        self.assertNotIn("置只读", str(data["repair_plan"]))

    def test_approved_player_readings_are_in_memory_only_and_scoped(self):
        from scripts.report_html_report import render_html_report
        report = json.loads(run_cli("--symptom-hint", "拍照时掉帧", "--target-fps", "60", "--game-version", "3.0")[1])
        rows = [{"source": "gamepp", "at": f"2026-12-24T21:30:{i*2:02}+08:00",
                 "readings": {"gpu_pct": 97, "fps": 41}} for i in range(12)]
        reviewed = prepare_delivery(report, monitor_samples=rows)
        self.assertNotIn("monitoring", report)
        self.assertNotIn("monitor_check", str(reviewed["repair_plan"]))
        self.assertIn("景深", str(reviewed["repair_plan"]["manual"]))
        self.assertEqual(reviewed["analysis"]["scope"]["performance_step"], "shadow_down")
        self.assertIn("游戏加加", render_html_report(reviewed))
        self.assertEqual(reviewed["monitoring"][0]["sample_count"], 12)
        for bad in (dict(rows[-1], nickname="private"), dict(rows[-1], source="heybox"),
                    dict(rows[-1], at=None), dict(rows[-1], readings={"gpu_pct": 111})):
            with self.assertRaises(ValueError):
                prepare_delivery(report, monitor_samples=rows[:-1] + [bad])

    def test_measurements_after_incident_cannot_trigger_a_setting_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "table.csv"
            csv.write_text("elapsed_s,gpu_pct,fps\n" +
                           "".join(f"{i},75,60\n" for i in range(10, 31)) +
                           "".join(f"{i},99,40\n" for i in range(31, 1000)))
            args = ["--monitor-file", str(csv), "--target-fps", "60", "--scenario", "world",
                    "--monitor-start", "2026-12-24T20:00:00+08:00"]
            report = json.loads(run_cli(*args, "--incident-at", "2026-12-24T20:00:30+08:00")[1])
            self.assertNotIn("shadow_down", str(report["repair_plan"]))
            self.assertIn("故障前", str(report["analysis"]["basis"]))
            self.assertIn("故障后", str(report["analysis"]["basis"]))
            self.assertEqual(report["monitoring"][0]["window"]["before"]["metrics"]["fps"]["avg"], 60)
            early = json.loads(run_cli(*args, "--incident-at", "2026-12-24T20:00:01+08:00")[1])
            self.assertEqual(early["analysis"]["scope"]["trace_offsets"], [None])

    def test_gaps_and_nonoverlapping_metrics_are_not_combined(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "table.csv"
            path.write_text("elapsed_s,gpu_pct,fps\n" + "".join(f"{i*2},98,\n" for i in range(10))
                            + "".join(f"{90+i*2},,34\n" for i in range(10)))
            args = ["--monitor-file", str(path), "--target-fps", "60", "--monitor-start", "2026-12-24T12:00:00Z"]
            self.assertNotIn("shadow_down", run_cli(*args)[1])
            gap = json.loads(run_cli(*args, "--incident-at", "2026-12-24T12:00:55Z")[1])
            self.assertEqual(gap["analysis"]["scope"]["trace_offsets"], [None])

    def test_performance_support_draft_omits_historical_crash_attachments(self):
        rc, raw = run_cli("--symptom", "performance", "--scenario", "photo", "--emit-actions",
                          "--answer", "rt_toggle=still", "--target-fps", "60")
        self.assertEqual(rc, 0)
        data = json.loads(raw)
        self.assertFalse(data["actions"]["items"])
        self.assertFalse(data["guide_cards"])
        self.assertFalse(any(row.get("actions") for row in data["top_reasons"]))
        from scripts.report_support_bundle import build_support_bundle
        data["crash_evidence"].update(dumps_present=True, sources_summary={"ue_logs": {"files_scanned": 2},
                                                                        "crash_contexts": {"context_count": 3}})
        draft = build_support_bundle(data)
        self.assertIn("帧", draft["ticket_title"])
        self.assertIn("拍照", draft["ticket_body"])
        self.assertIn("60 FPS", draft["ticket_body"])
        self.assertNotIn("关闭光线追踪后仍然闪退", draft["ticket_body"])
        self.assertEqual([row["label"] for row in draft["attachments"]], ["诊断报告"])

    def test_fatal_whea_stops_both_kinds_of_sampling(self):
        event = {"ProviderName": "Microsoft-Windows-WHEA-Logger", "Id": 18,
                 "TimeCreated": "2026-12-25T12:31:10Z", "Message": ""}
        with patch.object(cli, "collect_live") as live, patch.object(cli, "collect_deep_profile") as deep:
            for option in ("--monitor-seconds", "--deep"):
                rc, output = run_cli("--symptom", "performance", option, "--emit-actions",
                                     collect_crash_events={"ok": True, "events": [event]})
                self.assertEqual(rc, 0)
                result = json.loads(output)
                self.assertTrue(result["analysis"]["scope"]["fatal_hardware_error"])
                self.assertEqual(result["repair_plan"]["agent"], [])
                self.assertEqual(result["actions"]["items"], [])
            live.assert_not_called()
            deep.assert_not_called()

    def test_file_import_is_explicit_redacted_and_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "PrivateSample.csv"
            data.write_text("elapsed_s,cpu_pct,Comment\n0,75,Secret\n2,91,Secret", encoding="utf8")
            args = ["--monitor-file", str(data), "--resolution", "2560x1440", "--target-fps", "60"]
            rc, output = run_cli(*args)
            self.assertEqual(rc, 0)
            report = json.loads(output)
            self.assertEqual(report["triage"]["branch"], "performance")
            auto = json.loads(run_cli(*args, "--symptom", "auto")[1])
            self.assertEqual(auto["triage"]["branch"], report["triage"]["branch"])
            self.assertIn("performance", cli.build_parser().format_help())
            self.assertEqual(report["monitoring"][0]["metrics"]["cpu_pct"]["max"], 91)
            self.assertEqual(report["performance_goal"]["target_fps"], 60)
            self.assertNotIn("PrivateSample", output)
            self.assertNotIn("Secret", output)
            self.assertEqual(run_cli(*args, "--no-redact"), (2, ""))
            self.assertEqual(run_cli(*args, "--quality-goal", "smooth"), (2, ""))
            self.assertEqual(run_cli("--monitor-seconds", "601"), (2, ""))
            self.assertEqual(run_cli("--monitor-seconds", "10", "--deep"), (2, ""))
            self.assertEqual(run_cli("--monitor-start", "2026-12-24T15:10:00Z"), (2, ""))
            for invalid in (("--monitor-offset", "+15:00"), ("--monitor-start", "2026-12-25T17:01:00"),
                            ("--monitor-gpu-index", "0"), ("--monitor-file", str(data)),
                            ("--no-triage",), ("--monitor-file", str(data.with_suffix(".txt")))):
                with self.subTest(invalid=invalid):
                    self.assertEqual(run_cli(*args, *invalid), (2, ""))
            self.assertEqual([data], list(Path(tmp).iterdir()))

    def test_active_sampling_consent_and_system_stop(self):
        with patch.object(cli, "collect_live", return_value={"source": "windows", "sample_count": 0,
                  "metrics": {}, "frames": {}, "duration_s": 0, "warnings": ["unavailable"]}) as live:
            report = json.loads(run_cli("--symptom", "performance")[1])
            live.assert_not_called()
            plan = report["repair_plan"]
            self.assertEqual([a["id"] for a in plan["agent"]], ["monitor_check"])
            pin = plan["plan_id"]
            with self.assertRaises(gate.ApprovalError):
                gate.start_next(plan, current_plan_id=pin)
            active = gate.approve_plan(plan, "执行 A1", current_plan_id=pin)
            running = gate.start_next(active, current_plan_id=pin)
            self.assertEqual(running["agent"][0]["operation"], "monitor_check")
            self.assertEqual(running["agent"][0]["seconds"], 120)
            stopped = json.loads(run_cli("--symptom-hint", "掉帧后电脑蓝屏", "--monitor-seconds")[1])
            live.assert_not_called()
            self.assertEqual(stopped["repair_plan"]["agent"], [])
            self.assertEqual(stopped["monitoring"], [])
            direct = json.loads(run_cli("--monitor-seconds")[1])
            live.assert_called_once_with(120)
            self.assertEqual(direct["monitoring"][0]["sample_count"], 0)
            self.assertFalse(direct["repair_plan"]["agent"])

    def test_host_records_observation_only_after_approval(self):
        from scripts.report_decision import monitor_delivery
        report = json.loads(run_cli("--symptom", "performance")[1])
        plan = report["repair_plan"]
        pin = plan["plan_id"]
        trace = {"source": "windows", "duration_s": 118, "metrics": {}, "frames": {}, "sample_count": 60,
                 "start_utc": "2026-12-26T12:00:00Z", "warnings": [], "skipped": 0}
        with patch("scripts.collect_monitor.collect_live", return_value=trace) as sample:
            with self.assertRaises(gate.ApprovalError):
                monitor_delivery(report, plan, current_plan_id=pin)
            sample.assert_not_called()
            approved = gate.approve_plan(plan, "执行 A1", current_plan_id=pin)
            running = gate.start_next(approved, current_plan_id=pin)
            result = monitor_delivery(report, running, current_plan_id=pin)
            sample.assert_called_once_with(120)
            self.assertEqual(result["monitoring"], [trace])
            self.assertEqual(result["repair_plan"]["agent"][0]["status"], "succeeded")
            self.assertEqual(result["repair_plan"]["approval_prompt"], "")
            self.assertEqual(plan["status"], "pending")

    def test_trends_are_bounded_by_incident_and_drive_one_trial(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "table.csv"
            data.write_text("elapsed_s,gpu_pct,gpu_c,gpu_mhz,gpu_w,vram_mb,fps\n" +
                "".join(f"{i*2},98,{64+i},{1800-40*i},{155-4*i},{4500+i*90},40\n" for i in range(15)))
            args = ["--monitor-file", str(data), "--target-fps", "60",
                    "--monitor-start", "2026-12-20T18:00:00+08:00", "--scenario", "photo"]
            report = json.loads(run_cli(*args, "--incident-at", "2026-12-20T18:00:20+08:00")[1])
            details = report["analysis"]
            self.assertEqual(details["scope"]["trace_offsets"], [20])
            self.assertIn("频率", str(details["factors"]))
            self.assertIn("显存", str(details["factors"]))
            self.assertIn("功耗", str(details["factors"]))
            self.assertNotIn("确认过热", str(details))
            self.assertEqual(len(report["repair_plan"]["manual"]), 1)
            self.assertIn("频率", str(report["repair_plan"]["manual"]))
            old = json.loads(run_cli(*args, "--incident-at", "2026-12-22T18:02:20+08:00")[1])
            self.assertEqual(old["analysis"]["scope"]["trace_offsets"], [None])
            self.assertNotIn("频率", str(old["analysis"]["factors"]))
            self.assertIn("仅供参考", str(old["analysis"]["limitations"]))

    def test_sustained_load_and_low_fps_suggest_just_one_reversible_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "table.csv"
            data.write_text("elapsed_s,gpu_pct,fps\n" + "".join(f"{i*2},98,42\n" for i in range(15)))
            args = ["--monitor-file", str(data), "--target-fps", "60", "--scenario", "world"]
            report = json.loads(run_cli(*args)[1])
            item, = report["repair_plan"]["manual"]
            self.assertIn("阴影", item["title"])
            self.assertIn("原值", str(item["rollback"]))
            self.assertIn("42", str(report["analysis"]["basis"]))
            self.assertIn("42", report["analysis"]["basis"][0])
            self.assertFalse(report["repair_plan"]["agent"])

    def test_frame_hitch_is_visible_without_opening_technical_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "monitor.csv"
            csv.write_text("Application,CPUStartTime,FrameTime,DisplayedTime,FrameType\n" +
                           "".join(f"X6Game.exe,{i*15},15,{90 if i == 19 else 15},Application\n" for i in range(200)))
            args = ["--monitor-file", str(csv), "--target-fps", "60", "--lang", "en"]
            rc, raw = run_cli(*args, collect_crash_events={"ok": True, "events": []})
            self.assertEqual(rc, 0)
            observed = json.loads(raw)
            self.assertIn("90 ms", observed["analysis"]["basis"][0])
            self.assertIn("long", observed["analysis"]["cause"].lower())
            self.assertIn("observed", observed["analysis"]["status"])
            for probe in observed["probes"]:
                self.assertNotRegex(probe.get("note", ""), "检查最近|本次暂不|保留相关|合并相同")

    def test_bilingual_offline_metrics_and_incident_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "monitor.csv"
            csv.write_text("Application,CPUStartTime,FrameTime,DisplayedTime,FrameType\n" +
                           "".join(f"X6Game.exe,{i*10},10,10,Application\n" for i in range(200)))
            args = ["--monitor-file", str(csv), "--monitor-start", "2026-12-24T20:00:00+08:00",
                    "--incident-at", "2026-12-24T20:00:01+08:00"]
            for lang, label in (("zh-CN", "实际显示帧"), ("en", "Displayed frames")):
                rc, page = run_cli(*args, "--lang", lang, fmt="html")
                self.assertEqual(rc, 0)
                self.assertGreaterEqual(page.count(label), 2)
                self.assertIn('class="trace-event"', page)
                self.assertIn('class="trace-line"', page)
                self.assertIn("1% Low", page)
                self.assertNotIn('src="http', page)
                rc, text = run_cli(*args, "--lang", lang, fmt="markdown")
                self.assertIn(label, text)
                self.assertIn("100 FPS", text)
                self.assertIn("P99", text)
