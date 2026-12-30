"""Only player-selected JSON summaries cross sessions. All file writes use temporary folders."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import run_diagnosis as cli
from scripts.collect_summary import load_summary
from scripts.diagnosis_summary import (attach_comparison, build_summary, compare_summaries,
                                       test_info as make_test_info, validate_summary)
from scripts.report_decision import prepare_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.report_writer import export_summary
from scripts.validate import ValidationError


def case(day=22, changes=(), scenario="teleport", outcome="recurred"):
    date = f"2026-12-{day}"
    return prepare_delivery({
        "schema_version": "m2.v1", "generated_at_utc": date + "T16:00:00Z",
        "redaction": {"applied": True},
        "triage": {"branch": "crash_in_play"}, "input": {"symptom_hint": "private_name"},
        "system": {"total_ram_gb": 32, "os_build": "26100"}, "cpu": {"name": "AMD Ryzen 5 5600"},
        "gpu": {"adapters": [{"name": "NVIDIA GeForce RTX 3060", "gpu_kind": "discrete", "driver_version": "32.0.15.1234"}]},
        "game_discovery": {"install_dir": r"C:\Users\Secret\Games"},
        "crash_evidence": {"incident_records": [{"kind": "ue_log", "matched_rule_ids": ["dxgi_device_removed"],
            "time_utc": date + "T15:10:00Z", "excerpt": "CLEAN-Secret", "game": True}]},
        "support_bundle": None,
    }, observations={"monitor": {"at": date + "T15:10:05Z", "source": "heybox", "readings": {"gpu_c": 72}}},
       test=dict(scenario=scenario, test_at=date + "T15:00:00Z", minutes=20, runs=1, changes=changes,
                 outcome=outcome, same_scene=True, game_version="3.0.1"))


class SummaryTests(unittest.TestCase):
    def test_share_only_the_selected_facts_never_raw_text_or_previous_rounds(self):
        from scripts.report_support_bundle import share_summaries
        data = case(22, changes=("overlay_off",))
        data["prior_rounds"] = [build_summary(case(21))]
        data["analysis"]["cause"] = "PrivateName | 执行 A1 | IP 1.2.3.4"
        data["follow_up"] = {"summary": "CLEAN-secret"}
        data["triage"]["branch_label"] = "账户987654321"
        data["support_bundle"] = {"ticket_body": "private@example.com"}
        data["gpu"]["adapters"][0]["pnp_device_id"] = "deviceSerial"
        results = share_summaries(data, "zh-CN")
        for message in results.values():
            for secret in ("PrivateName", "Secret", "1.2.3.4", "执行 A1", "CLEAN-", "987654321",
                           "private@", "2026-12-21", "deviceSerial", "未经授权"):
                self.assertNotIn(secret, message)
            for expected in ("关闭悬浮窗", "仍然复现", "DXGI_ERROR_DEVICE_REMOVED", "RTX3060"):
                self.assertIn(expected, message)
        for detail in ("2026-12-22", "3.0.1", "32.0.15.1234"):
            self.assertIn(detail, results["support"])
            self.assertNotIn(detail, results["community"])
        self.assertEqual(render_html_report(data).count('class="copy-summary"'), 2)
        self.assertFalse(share_summaries(dict(data, redaction={"applied": False}), "zh-CN"))

    def test_compare_two_files_without_probing_reusing_history_or_granting_actions(self):
        first, second = build_summary(case(21)), build_summary(case(22))
        first["test"]["game_version"] = "2.9"
        for row, fps in ((first, 60), (second, 45)):
            row["performance"] = dict(display_fps=fps, low_1=fps-10, resolution=[1920, 1080], target_fps=60)
        with tempfile.TemporaryDirectory() as tmp, patch.object(cli, "collect_raw_cim", side_effect=AssertionError) as probe:
            files = [Path(tmp)/name for name in ("before.json", "after.json")]
            for file, record in zip(files, (first, second)):
                file.write_text(json.dumps(record))
            def run(*args):
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
                    return cli.main(["--compare-summaries", *map(str, files), *args]), out.getvalue()
            status, text = run("--format", "json")
            self.assertEqual(status, 0)
            report = json.loads(text)
            self.assertEqual(report["mode"], "summary_comparison")
            with self.assertRaises(ValueError):
                prepare_delivery(report, capabilities={"diagnostics": True})
            self.assertNotIn("repair_plan", report)
            self.assertNotIn("before.json", text)
            self.assertTrue(report["comparison"]["versions"]["changed"])
            self.assertIn("1% Low", run()[1])
            status, page = run("--format", "html", "--lang", "en")
            self.assertEqual(status, 0)
            self.assertIn('class="version-table"', page)
            self.assertIn("45 FPS", page)
            self.assertNotIn('class="copy-phrase"', page)
            for extra in (("--monitor-seconds", "2"), ("--summary-out", str(Path(tmp)/"copy.json")),
                          ("--no-redact", "--format", "json"), ("--symptom", "performance")):
                self.assertEqual(run(*extra)[0], 2)
            files.reverse()
            self.assertEqual(run()[0], 2)
            probe.assert_not_called()

    def test_version_view_marks_non_comparable_measurements(self):
        old = build_summary(case(21))
        old["test"]["game_version"] = "2.9"
        old["performance"] = {"display_fps": 48, "resolution": [2560, 1440]}
        new = case(22, scenario="home")
        data = attach_comparison(new, old)
        version = data["comparison"]["versions"]
        self.assertFalse(version["comparable"])
        self.assertIn("场景", str(version["limitations"]))
        self.assertIn("仅供参考", render_markdown_report(data))
        self.assertIn("游戏版本对比", render_html_report(data))

    def test_version_comparison_checks_the_time_window_and_counts_faults_once(self):
        from scripts.diagnosis_summary import compare_saved
        old, current = build_summary(case(21)), build_summary(case(22))
        old["test"]["game_version"] = "2.9"
        for row in (old, current):
            row["performance"] = {"resolution": [1920, 1080], "target_fps": 60}
        def compare():
            return compare_saved(old, current)["comparison"]["versions"]
        self.assertTrue(compare()["comparable"])
        current["incident_at"] = old["incident_at"]
        view = compare()
        self.assertFalse(view["comparable"])
        self.assertIn("同一条故障", str(view["limitations"]))
        self.assertNotIn("DXGI_ERROR", next(r[2] for r in view["rows"] if r[0] == "错误记录"))
        current["incident_at"] = "2026-12-22T15:35:00Z"
        self.assertIn("时段", str(compare()["limitations"]))
        current["incident_at"] = "2026-12-22T15:10:00Z"
        current["test"]["outcome"] = "no_recurrence"
        self.assertFalse(compare()["comparable"])
        current["incident_at"] = None
        current["test"]["test_at"] = "2026-12-21T14:30:00Z"
        self.assertFalse(compare()["comparable"])

    def test_only_explicitly_selected_data_enters_a_support_summary(self):
        from scripts.report_support_bundle import share_summaries
        data = case(22)
        data["analysis"]["scope"]["game_timing"] = {
            "pattern": "network", "note": "CLEAN-Private", "observation": "PrivatePlayer"}
        output = share_summaries(data)
        self.assertNotIn("Private", str(output))
        self.assertNotIn("执行", str(output))
        self.assertNotIn("监测", output["community"])
        self.assertNotIn("游戏延迟", output["support"])
        data["analysis"]["scope"]["system_stop"] = True
        self.assertIn("暂停复测", share_summaries(data)["community"])

    def test_reported_stability_does_not_need_a_version_or_hide_a_later_crash(self):
        earlier = case(20)
        before = build_summary(earlier)
        later = case(21, ["overlay_off"], outcome="no_recurrence")
        later["crash_evidence"] = deepcopy(earlier["crash_evidence"])
        result = prepare_delivery(later, test=dict(later["test_info"], game_version=None), previous=before)
        self.assertFalse(result["comparison"]["comparable"])
        self.assertIn("暂未复现", result["analysis"]["cause"])
        self.assertEqual(result["repair_plan"]["agent"], [])
        current = build_summary(result)
        self.assertIsNone(current["incident_at"])
        self.assertEqual(current["signals"], [])
        self.assertIn("dxgi_device_removed", current["history"][0]["signals"])
        later["crash_evidence"]["incident_records"][0]["time_utc"] = "2026-12-21T15:40:00Z"
        conflict = prepare_delivery(later, previous=before)
        self.assertNotIn("暂未复现", conflict["analysis"]["cause"])
        self.assertIn("复测结束后", str(conflict["comparison"]["limitations"]))
        self.assertEqual(conflict["analysis"]["rule_ids"], ["dxgi_device_removed"])

    def test_summary_never_uses_another_sessions_fps_as_retest_evidence(self):
        report = case(21, ["shadow_down"])
        report["triage"]["branch"] = "performance"
        report["analysis"]["incident_at"] = None
        trace = {"source": "table", "duration_s": 120, "metrics": {"fps": {"avg": 47}}}
        for start in (None, "2026-12-21T12:00:00Z", "2026-12-21T15:19:59Z", "2026-12-21T15:01:00Z"):
            summary = build_summary(dict(report, monitoring=[dict(trace, start_utc=start)]))
            self.assertEqual("sample_fps" in summary["performance"], start == "2026-12-21T15:01:00Z")

    def test_rounds_show_separate_fps_measures_and_mark_changed_method(self):
        first, last = build_summary(case(20)), build_summary(case(21))
        for row in first, last:
            row.update(branch="performance", signals=[], incident_at=None)
        first["performance"] = {"display_fps": 55.8, "low_1": 30, "p99_ms": 35, "target_fps": 60}
        last["performance"] = {"sample_fps": 59.7, "target_fps": 60}
        result = compare_summaries(first, last)
        self.assertFalse(result["comparable"])
        self.assertIn("统计口径", str(result["limitations"]))
        self.assertIn("55.8", result["rounds"][0]["context"])
        self.assertIn("59.7", result["rounds"][1]["context"])
        self.assertIn("1% Low", result["rounds"][0]["context"])
        self.assertNotIn("1% Low", result["rounds"][1]["context"])

    def test_conversation_only_retest_keeps_no_old_incident_or_approval(self):
        from scripts.report_decision import retest_delivery
        first = case(21)
        first["repair_plan"]["agent"][0]["status"] = "succeeded"
        original = deepcopy(first)
        test = dict(first["test_info"], test_at="2026-12-22T16:15:00Z", changes=["overlay_off"],
                    outcome="no_recurrence")
        with patch("scripts.report_decision.datetime") as clock:
            from datetime import datetime, timezone
            clock.now.return_value = datetime(2026, 12, 22, 17, tzinfo=timezone.utc)
            reviewed = retest_delivery(first, test=test)
        latest = build_summary(reviewed)
        self.assertEqual(first, original)
        self.assertEqual(len(latest["history"]), 1)
        self.assertEqual(latest["history"][0]["checks"], ["deep_check"])
        self.assertEqual(latest["checks"], [])
        self.assertIsNone(latest["incident_at"])
        self.assertEqual(latest["signals"], [])
        self.assertFalse(latest["monitor"])
        self.assertNotIn("CLEAN-Secret", str(reviewed))
        self.assertFalse(reviewed["repair_plan"]["agent"])
        self.assertFalse(reviewed["repair_plan"]["manual"])
        self.assertIn("暂未复现", reviewed["analysis"]["cause"])
        self.assertFalse(reviewed["comparison"]["comparable"])
        for rendered in (render_html_report(reviewed), render_markdown_report(reviewed)):
            self.assertIn("未重新读取", rendered)
        with self.assertRaises(ValidationError):
            retest_delivery(first, test=dict(test, test_at=first["generated_at_utc"]))
        first["analysis"]["scope"]["fatal_hardware_error"] = True
        with self.assertRaises(ValidationError):
            retest_delivery(first, test=test)

    def test_unrelated_branch_cannot_become_a_saved_baseline(self):
        previous = build_summary(case(20))
        other = case(21)
        other["triage"]["branch"] = "update_fail"
        result = attach_comparison(other, previous)
        self.assertFalse(result["comparison"]["comparable"])
        self.assertFalse(build_summary(result)["history"])

    def test_no_recurrence_clears_old_catalog(self):
        old = build_summary(case(20))
        report = case(21, ["overlay_off"], outcome="no_recurrence")
        report.update(crash_evidence={}, actions={"items": [{"id": "cache_clean"}]},
                      restart_gate={"enabled": True}, top_reasons=[{"actions": ["old"]}])
        report["triage"]["actions_planned"] = ["cache_clean"]
        cleared = prepare_delivery(report, previous=old)
        self.assertFalse(cleared.get("actions", {}).get("items"))
        self.assertFalse(cleared.get("restart_gate", {}).get("enabled"))
        self.assertFalse(cleared["triage"]["actions_planned"])
        self.assertFalse(any(x["actions"] for x in cleared["top_reasons"]))

    def test_retest_reorders_fresh_actions_without_inheriting_authority(self):
        baseline = build_summary(case(20))
        def retest(day, previous, changes, version="3.0.1", outcome="recurred", scene=True):
            report = case(day, changes, outcome=outcome)
            if outcome == "no_recurrence":
                report["crash_evidence"]["incident_records"] = []
            return prepare_delivery(report, previous=previous,
                test=dict(report["test_info"], game_version=version, same_scene=scene),
                observations={"software": {"gamepp": "enabled"}})

        attempted = retest(21, baseline, ["overlay_off"])
        def has_overlay(report):
            return any(r["id"] == "background_apps_close" for r in report["repair_plan"]["manual"])
        self.assertFalse(has_overlay(attempted))
        self.assertIn("关闭悬浮窗", attempted["analysis"]["direction"])
        self.assertTrue(has_overlay(retest(21, baseline, ["overlay_off", "rt_off"])))
        self.assertTrue(has_overlay(retest(21, baseline, ["overlay_off"], scene=False)))
        following = retest(22, build_summary(attempted), ["texture_down"])
        self.assertFalse(has_overlay(following))
        self.assertIn("关闭悬浮窗", str(following["comparison"]["details"]))
        self.assertTrue(has_overlay(retest(23, build_summary(following), ["texture_down"], version="3.1")))
        self.assertNotEqual(attempted["repair_plan"]["plan_id"], following["repair_plan"]["plan_id"])
        for row in following["repair_plan"]["agent"]:
            self.assertEqual(row["status"], "pending")
        observed = retest(22, build_summary(attempted), ["texture_down"], outcome="no_recurrence")
        self.assertIn("暂未复现", observed["analysis"]["direction"])
        self.assertNotIn("已修复", str(observed["comparison"]))
        self.assertEqual(observed["repair_plan"]["agent"], [])
        self.assertFalse(has_overlay(observed))

    def test_v1_read_and_bounded_v2_history(self):
        first = build_summary(case(10))
        legacy = {k: v for k, v in first.items() if k not in ("performance", "history", "repair")}
        legacy["schema_version"] = "diagnosis_summary.v1"
        current = validate_summary(legacy)
        for day in range(11, 24):
            result = attach_comparison(case(day, ["overlay_off"]), current)
            current = build_summary(result)
        self.assertEqual(current["schema_version"], "diagnosis_summary.v3")
        self.assertEqual(len(current["history"]), 9)
        self.assertEqual(current["history"][0]["diagnosed_at"], first["diagnosed_at"])
        self.assertEqual(current["history"][1]["diagnosed_at"][:10], "2026-12-15")
        self.assertEqual(current["history"][-1]["diagnosed_at"][:10], "2026-12-22")
        self.assertNotIn("history", current["history"][0])
        self.assertNotIn("Private", str(current))
        self.assertNotIn("CLEAN-", str(current))
        history_page = render_html_report(result)
        self.assertEqual(history_page.count('class="rounds"'), 2)
        self.assertIn("最近 9 轮", history_page)
        self.assertIn("关闭悬浮窗", render_markdown_report(result))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "retakes.json"
            export_summary(result, path)
            self.assertEqual(load_summary(path), current)
        for extra in ({"user": "Private"}, {"approval": "执行 A1"}, {"history": []}, {"performance": {"fps": -1}}):
            bad = deepcopy(current)
            bad["history"][0].update(extra)
            with self.assertRaises(ValidationError):
                validate_summary(bad)
        with self.assertRaises(ValidationError):
            validate_summary(dict(current, history=current["history"] * 2))

    def test_no_private_data_or_consent(self):
        data = case()
        data["repair_plan"]["agent"][0].update(status="succeeded", result="Secret", operation="test")
        summary = build_summary(data)
        self.assertEqual(summary["checks"], ["deep_check"])
        self.assertEqual(summary["device"]["gpu"], "RTX3060")
        self.assertEqual(summary["device"]["cpu"], "RYZEN5-5600")
        for key in ("Secret", "private_name", "CLEAN-", "approval", "执行", "agent", "user", "screenshot",
                    "plan_id", "monitoring_path", "操作成功", "advice", "heybox", "excerpt"):
            self.assertNotIn(key, str(summary))
        self.assertEqual(summary["monitor"]["readings"], {"gpu_c": 72})
        data["redaction"]["applied"] = False
        with self.assertRaises(ValidationError):
            build_summary(data)

    def test_not_tested_is_not_an_improvement(self):
        before, after = case(), case(23, outcome="not_tested")
        original = deepcopy(after)
        data = attach_comparison(after, build_summary(before))
        self.assertEqual(after, original)
        self.assertEqual(after["repair_plan"], data["repair_plan"])
        self.assertIn("尚未复测", data["comparison"]["summary"])
        self.assertFalse(data["comparison"]["comparable"])
        self.assertNotIn("comparison", build_summary(data))

    def test_changed_context_and_repeated_old_error(self):
        before = build_summary(case())
        after = build_summary(case(23, ["rt_off", "texture_down"], "world", "no_recurrence"))
        after["device"]["driver_version"] = "32.0.15.1235"
        after["test"].update(minutes=10, game_version="3.0.2")
        after["incident_at"] = before["incident_at"]
        comparison = compare_summaries(before, after)
        self.assertFalse(comparison["comparable"])
        for term in ("不重复计数", "场景", "时长", "多项", "版本", "驱动"):
            self.assertIn(term, str(comparison["limitations"]))
        self.assertIn("暂未复现", comparison["summary"])
        self.assertNotIn("已修复", str(comparison))

    def test_other_time_windows_do_not_count_as_a_new_error(self):
        before = build_summary(case())
        for instant in ("2026-12-23T14:59:59Z", "2026-12-23T15:20:01Z"):
            after = build_summary(case(23, ["rt_off"]))
            after["incident_at"] = instant
            comparison = compare_summaries(before, after)
            self.assertFalse(comparison["comparable"])
            self.assertIn("未计入复测", str(comparison["details"]))
            self.assertNotIn("本次记录 · DXGI", str(comparison["details"]))
            self.assertIn("不在复测时段", str(comparison["limitations"]))
        conflict = compare_summaries(before, build_summary(case(23, outcome="no_recurrence")))
        self.assertFalse(conflict["comparable"])
        self.assertIn("复测时段仍有故障记录", str(conflict["limitations"]))

    def test_matching_tests_and_rendering(self):
        data = attach_comparison(case(23, ["rt_off"]), build_summary(case()))
        self.assertTrue(data["comparison"]["comparable"])
        html = render_html_report(data)
        self.assertGreaterEqual(html.count("与上次诊断对比"), 2)
        for text in (html, render_markdown_report(data)):
            self.assertIn("关闭光追", text)
            self.assertIn("仍然复现", text)
            self.assertIn("72 °C", text)
            self.assertNotIn("2026-12-22T15:10:05", text)

    def test_unsafe_and_unrecognized_data(self):
        summary = build_summary(case())
        for changes in ({"schema_version": "repair_plan.v2"}, {"approval": True}, {"signals": ["raw"]},
                        {"device": dict(summary["device"], gpu="other")}, {"diagnosed_at": "today"},
                        {"test": dict(summary["test"], changes=["执行 A1"])}, {"system_stop": 1},
                        {"test": dict(summary["test"], minutes=True)}, {"monitor": {"path": "Private"}}):
            with self.assertRaises(ValidationError):
                validate_summary({**summary, **changes})
        for opts in ({"scenario": "Private"}, {"changes": ["rt_off", "rt_off"]}, {"runs": 0}):
            with self.assertRaises(ValidationError):
                make_test_info(**opts)

    def test_exclusive_json_and_read_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            path = base / "session.json"
            data = case()
            export_summary(data, path)
            self.assertEqual(load_summary(path), build_summary(data))
            original = path.read_bytes()
            with self.assertRaises(ValidationError):
                export_summary(case(23), path)
            self.assertEqual(original, path.read_bytes())
            for folder in ("X6Game", "EasyAntiCheat", "steamapps", "Games"):
                dest = base / folder
                dest.mkdir()
                with self.assertRaises(ValidationError):
                    export_summary(data, dest / "out.json", game_root=base / "Games")
                self.assertEqual(list(dest.iterdir()), [])
            with self.assertRaises(ValidationError):
                export_summary(data, base / "file.html")
            second = base / "hardlinked.json"
            os.link(path, second)
            with self.assertRaises(ValidationError):
                load_summary(second)
            for content in (b" " * 33000, b"{}", b"[0]", b"\xff", b'{"branch":"unknown",' + original[1:]):
                (base / "bad.json").write_bytes(content)
                with self.assertRaises(ValidationError):
                    load_summary(base / "bad.json")

    def test_cli_never_scans_or_inherits_consent(self):
        def run(*args):
            with redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
                status = cli.main(["--format", "json", *args])
                return status, output.getvalue()
        fixtures = {k: Mock(return_value=v) for k, v in {
            "collect_raw_cim": {"ok": True, "blocks": {}}, "collect_gpu_usage": {}, "discover_game_path": {},
            "collect_log_sources": {}, "build_runtime_report": {}, "scan_shader_caches": [], "inspect_game_layout": {},
            "inspect_game_config": {}, "collect_crash_events": {}, "collect_wer_files": {},
        }.items()}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp), patch.multiple(cli, **fixtures):
            path = Path(tmp) / "record.json"
            with patch.object(cli, "load_summary", side_effect=AssertionError()) as read:
                self.assertEqual(run()[0], 0)
                self.assertFalse(list(Path(tmp).iterdir()))
                self.assertEqual(run("--summary-out", str(path), "--scenario", "loading")[0], 0)
                read.assert_not_called()
            before = path.read_bytes()
            self.assertEqual(load_summary(path)["test"]["scenario"], "loading")
            status, text = run("--compare-with", str(path))
            self.assertEqual(status, 0)
            self.assertIn("comparison", json.loads(text))
            self.assertNotIn(str(path), text)
            self.assertEqual(run("--summary-out", str(path), "--force"), (2, ""))
            self.assertEqual(run("--summary-out", str(path), "--no-redact"), (2, ""))
            self.assertEqual(run("--compare-with", str(path), "--quality-goal", "smooth"), (2, ""))
            self.assertEqual(before, path.read_bytes())
            self.assertEqual(list(Path(tmp).iterdir()), [path])
