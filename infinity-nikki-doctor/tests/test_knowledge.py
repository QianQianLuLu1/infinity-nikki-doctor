"""Compatibility facts and selected personal records never provide approval or a diagnosis."""
import json
import tempfile
import unittest
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from scripts.knowledge import _catalog, knowledge_for
from scripts.parse_driver_versions import AMD_RELEASES

from scripts.diagnosis_summary import build_summary
from scripts.parse_crash_correlator import compare_driver_versions
from scripts.report_decision import prepare_delivery
from test_v07_delivery import run_cli


def hw(name, version):
    return {"ok": True, "blocks": {"gpus": [{"Name": name, "DriverVersion": version}]}}


class KnowledgeTests(unittest.TestCase):
    def test_release_review_detects_new_versions_bad_dates_and_missing_catalogs(self):
        import importlib.util
        import sys
        location = Path(__file__).resolve().parents[2] / "tools" / "review_sources.py"
        spec = importlib.util.spec_from_file_location("review_sources", location)
        reviewer = importlib.util.module_from_spec(spec)
        with patch.object(sys, "path", list(sys.path)):
            spec.loader.exec_module(reviewer)
        stamp = date.fromisoformat(_catalog("version_notes")[0]["reviewed_on"])
        version = _catalog("version_notes")[0]["through_version"]
        lines, warnings = reviewer.checklist(stamp, version)
        self.assertFalse(warnings)
        self.assertTrue(any("5230492" in x for x in lines))
        self.assertTrue(reviewer.checklist(stamp+timedelta(days=31), version)[1])
        self.assertTrue(reviewer.checklist(stamp-timedelta(days=1), version)[1])
        self.assertTrue(reviewer.checklist(stamp, "99.0")[1])
        with patch.object(reviewer, "_catalog", return_value=({}, [])):
            self.assertTrue(reviewer.checklist(stamp, version)[1])

    def test_driver_versions_are_not_guesswork(self):
        for vendor, user, system, expected in [
                ("NVIDIA", "576.02", "32.0.15.7602", False),
                ("NVIDIA", "576.02", "32.0.15.7628", True),
                ("AMD", "25.6.1", "32.0.21013.1000", False),
                ("AMD", "25.6.1", "32.0.99999.1111", None),
                ("Intel", "99.99", "32.0.101.9175", None)]:
            with self.subTest(vendor=vendor, system=system):
                r = compare_driver_versions(None, user, system, vendor=vendor)
                self.assertIs(r["driver_changed_since_log"], expected)

    def test_adapter_match_and_conflict(self):
        args = ["--symptom", "crash_in_play", "--game-version", "3.0"]
        for card, version, ids in [
                ("NVIDIA GeForce RTX 5070", "32.0.15.7602", ["NVIDIA_5230492"]),
                ("NVIDIA GeForce RTX 3070", "32.0.15.7602", []),
                ("Intel(R) Arc(TM) A770 Graphics", "32.0.101.9175", ["Intel_9175"]),
                ("AMD Radeon RX 7800 XT", "31.0.24019.1006", ["AMD_2421"])]:
            rep = json.loads(run_cli(*args, collect_raw_cim=hw(card, version))[1])
            self.assertEqual([item["id"] for item in rep["knowledge"]["drivers"]], ids)
            self.assertNotEqual(rep["analysis"]["status"], "likely")
            self.assertNotIn("cache_clean", str(rep["repair_plan"]))
        dual = hw("NVIDIA GeForce RTX 5070", "32.0.15.7602")
        dual["blocks"]["gpus"].append({"Name": "AMD Radeon RX 7800 XT", "DriverVersion": "31.0.24019.1006"})
        self.assertFalse(json.loads(run_cli(*args, collect_raw_cim=dual)[1])["knowledge"]["drivers"])

    def test_server_window_does_not_explain_unrelated_login_events(self):
        args = ["--symptom", "login_fail", "--game-version", "3.0"]
        for region, when, expected in (("cn", "2026-11-27T02:00:00+08:00", 1),
                                       ("global", "2026-11-27T02:00:00+08:00", 1),
                                       ("cn", "2026-11-27T11:00:00+08:00", 0)):
            data = json.loads(run_cli(*args, "--region", region, "--incident-at", when)[1])
            self.assertEqual(len(data["knowledge"]["versions"]), expected)
            if expected:
                self.assertEqual(data["knowledge"]["versions"][0]["region"], region)
        # A regional match uses that region's own source. No automatic fallback.
        self.assertFalse(json.loads(run_cli(*args, "--incident-at", "2026-11-27T02:00:00+08:00")[1])["knowledge"]["versions"])
        data = json.loads(run_cli("--symptom", "crash_rt", "--game-version", "4.0")[1])
        self.assertTrue(data["knowledge"]["refresh"])
        self.assertFalse(data["knowledge"]["versions"])

    def test_december_maintenance_requires_the_selected_region_and_exact_window(self):
        for region in ("cn", "global"):
            args = ["--symptom", "disconnect", "--game-version", "3.0", "--region", region]
            for when in ("2026-12-15T19:00:00-07:00", "2026-12-16T10:59:59+08:00", "2026-12-16T02:30:00Z"):
                data = json.loads(run_cli(*args, "--incident-at", when)[1])
                self.assertEqual([x["id"] for x in data["knowledge"]["versions"]], ["maintenance_30_december_" + region])
            for when in ("2026-12-16T01:59:59Z", "2026-12-16T03:00:00Z"):
                data = json.loads(run_cli(*args, "--incident-at", when)[1])
                self.assertEqual(data["knowledge"]["versions"], [])
        for args in (["--symptom","login_fail","--game-version","3.0"],
                     ["--symptom","login_fail","--game-version","3.1","--region","global"]):
            data = json.loads(run_cli(*args, "--incident-at", "2026-12-16T02:30:00Z")[1])
            self.assertEqual(data["knowledge"]["versions"], [])

    def test_personal_cases_are_separate_from_retest(self):
        with tempfile.TemporaryDirectory() as td:
            args = ["--symptom", "performance", "--scenario", "world", "--game-version", "3.0"]
            rep = json.loads(run_cli(*args)[1])
            summary = build_summary(rep)
            p = Path(td) / "Secret-Name.json"
            summary["diagnosed_at"] = "2026-11-04T00:00:00+00:00"
            summary["test"].update(test_at="2026-11-03T23:30:00+00:00", same_scene=True,
                                   minutes=15, runs=2, outcome="no_recurrence", changes=["overlay_off"])
            p.write_text(json.dumps(summary))
            q = Path(td) / "old.json"
            q.write_text(json.dumps(dict(summary, branch="launch_fail")))
            rc, raw = run_cli(*args, "--case-summary", str(p), "--case-summary", str(q))
            self.assertEqual(rc, 0)
            self.assertNotIn("Secret-Name", raw)
            r = json.loads(raw)
            self.assertNotIn("prior_rounds", r)
            self.assertNotIn("comparison", r)
            self.assertEqual(r["repair_plan"]["status"], "pending")
            self.assertEqual(len(r["knowledge"]["personal"]), 1)
            self.assertEqual(r["knowledge"]["personal"][0]["changes"], ["overlay_off"])
            self.assertNotIn("public", r["knowledge"])
            self.assertNotIn("test_at", str(r["knowledge"]))
            self.assertNotIn("personal", str(build_summary(r)))
            for fmt in ("markdown", "html"):
                text = run_cli(*args, "--case-summary", str(p), fmt=fmt)[1]
                self.assertIn("个人案例", text)
                self.assertNotIn("公开案例", text)
                self.assertIn("暂未复现", text)
            p.write_text(json.dumps(dict(summary, approval="Execute A1")))
            self.assertEqual(run_cli(*args, "--case-summary", str(p))[0], 2)
            self.assertEqual(run_cli(*args, "--case-summary", str(q), "--no-redact")[0], 2)

    def test_removed_catalog_is_never_loaded_or_requested(self):
        with patch("scripts.knowledge._catalog", wraps=_catalog) as catalog:
            base = json.loads(run_cli("--symptom", "crash_rt", "--game-version", "2.6")[1])
        self.assertEqual({call.args[0] for call in catalog.call_args_list}, {"driver_issues", "version_notes"})
        self.assertEqual(set(base["knowledge"]), {"drivers", "versions", "personal", "refresh"})
        self.assertFalse(any(reason.startswith("public_") for reason in base["knowledge"]["refresh"]))
        self.assertNotIn("steamcommunity.com", str(base))
        self.assertFalse(prepare_delivery(base, capabilities={})["repair_plan"]["agent"])
        self.assertNotIn("cache_clean", str(base["repair_plan"]))

    def test_old_report_cannot_display_removed_cases_or_prompt_a_refresh(self):
        from scripts.report_context import knowledge_sections, reference_lines
        base = {"knowledge": {"public": [{"outcome": "mixed", "zh": "旧案例", "en": "Legacy case",
                                          "published_at": "2026-12-20", "reviewed_on": "2026-12-25",
                                          "url": "https://steamcommunity.com/"}],
                              "refresh": ["public_stale", "public_unavailable"]}}
        for lang in ("zh-CN", "en"):
            self.assertEqual(list(knowledge_sections(base, lang)), [])
            self.assertEqual(list(reference_lines(base, lang)), [])

    def test_shipped_sources_have_independent_bilingual_records(self):
        from scripts.triage_symptom_branches import BRANCHES
        from scripts.scene_guidance import SCENES
        for key, minimum in (("driver_issues", 5), ("version_notes", 6)):
            data, items = _catalog(key)
            self.assertGreaterEqual(len(items), minimum)
            self.assertEqual(len(items), len({r["id"] for r in items}))
            for row in items:
                self.assertTrue(set(row["branches"]) <= set(BRANCHES))
                if row.get("scenario"):
                    self.assertIn(row["scenario"], SCENES)
                self.assertNotEqual(row["zh"], row["en"])
                self.assertLessEqual(date.fromisoformat(row["published_at"]), date.fromisoformat(data["reviewed_on"]))
                if row.get("vendor") == "AMD":
                    release, store = row["versions"]
                    self.assertEqual(AMD_RELEASES[store], release)

    def test_legacy_filter_preserves_player_history_and_does_not_modify_input(self):
        from scripts.knowledge import filter_legacy_references
        from test_references import SOURCE
        valid = dict(SOURCE, publisher="NVIDIA", state="matched")
        legacy = dict(valid, kind="community")
        forum = dict(valid, url="https://forums.developer.nvidia.com/t/example")
        personal = [{"scenario": "wardrobe", "runs": 2}]
        base = {
            "knowledge": {"public": [{"id": "old"}], "personal": personal,
                          "refresh": ["public_stale", "public_unavailable", "drivers_stale"]},
            "reference_review": {"sources": [legacy, forum, valid], "game_version": "3.0"},
        }
        before = json.dumps(base)
        result = filter_legacy_references(base)
        self.assertEqual(json.dumps(base), before)
        self.assertEqual(result["knowledge"], {"personal": personal, "refresh": ["drivers_stale"]})
        self.assertEqual(result["reference_review"], {"sources": [valid], "game_version": "3.0"})
        self.assertEqual(filter_legacy_references(result), result)
        self.assertEqual(filter_legacy_references({}), {})

    def test_legacy_advice_is_not_republished_or_allowed_to_override_log_evidence(self):
        from scripts.report_html_report import render_html_report
        from scripts.report_markdown_report import render_markdown_report
        old = json.loads(run_cli("--symptom", "crash_in_play", "--emit-actions")[1])
        old["knowledge"]["public"] = []
        old["top_reasons"] = [{"rule_id": "shader_cache_hypothesis", "title": "旧缓存推断"},
                              {"rule_id": "fallback_shader_pso", "title": "旧备选方向"}]
        level = "社区高频"
        old["guide_cards"] = [{"title": "旧引导卡", "evidence_level": level}]
        old["advice_summary"]["immediate"] = ["旧操作推荐"]
        old["actions"]["items"] = [{"title": "旧命令提示"}]
        old["triage"]["hypotheses"] = [{"verification": ["旧验证方法"]}]
        old["processes"]["items"] = [{"category": "OBS", "instance_count": 1,
                                      "evidence_level": level, "advice": "旧后台建议"}]
        old["game_config"] = {"available": True, "user_engine_ini": {"values": {"r.ScreenPercentage": 90}},
                              "warnings": [{"code": "engine_ini_override_detected",
                                            "message": "改名备份", "evidence_level": level}]}
        old["crash_evidence"]["signatures"] = [
            {"rule_id": "shader_compile_failure", "category": "cache_corruption", "evidence_level": level,
             "total_count": 1, "source_types": ["ue_log"], "excerpts": ["Shader compilation failed 223"]}]
        old["official_verification"]["user_confirmation_steps"] = ["旧确认建议"]
        old["official_verification"]["tier_source"]["evidence_level"] = "官方确认（内置资料）"
        old["quality_budget"]["gpu_tier_match"]["evidence_level"] = "官方确认"
        old["device_card"]["tier"]["reason"] = "历史资料【官方确认】"
        before = json.dumps(old)
        report = prepare_delivery(old, capabilities={})
        self.assertNotEqual(report["repair_plan"]["plan_id"], old["repair_plan"]["plan_id"])
        self.assertFalse(report["repair_plan"]["agent"])
        self.assertEqual(report["processes"]["items"][0]["category"], "OBS")
        self.assertEqual(report["game_config"]["user_engine_ini"], old["game_config"]["user_engine_ini"])
        self.assertEqual(report["crash_evidence"]["signatures"][0]["evidence_level"], "本机证据")
        for output in (str(report), render_markdown_report(old), render_html_report(old),
                       render_markdown_report(report), render_html_report(report)):
            self.assertIn("Shader compilation failed 223", output)
            for retired in (level, "官方确认", "旧引导卡", "旧操作推荐", "旧备选方向", "旧缓存推断", "旧命令提示",
                            "旧验证方法", "旧后台建议", "改名备份", "旧确认建议"):
                self.assertNotIn(retired, output)
        self.assertEqual(json.dumps(old), before)

    def test_legacy_markers_work_without_catalog_and_active_or_finished_operations_are_untouched(self):
        from scripts.knowledge import filter_legacy_references
        from scripts.actions_approval import approve_plan, start_next, record_result
        current = json.loads(run_cli("--symptom", "performance")[1])
        self.assertEqual(filter_legacy_references(current), current)
        fixture = dict(current, top_reasons=[{"title": "Custom", "evidence_level": "Unclassified"}])
        self.assertEqual(filter_legacy_references(fixture), fixture)
        old_pending = dict(current, knowledge=dict(current["knowledge"], public=[]))
        from scripts.report_decision import ensure_decision
        direct = ensure_decision(old_pending)
        self.assertFalse(direct["repair_plan"]["agent"])
        self.assertFalse(direct["repair_plan"]["approval_prompt"])
        self.assertFalse(prepare_delivery(old_pending, capabilities={})["repair_plan"]["agent"])
        plan = current["repair_plan"]
        pin = {"current_plan_id": plan["plan_id"]}
        active = start_next(approve_plan(plan, plan["approval_prompt"], **pin), **pin)
        done = record_result(active, "A1", "succeeded", "已完成采样", **pin)
        for marker in ({"rule_id": "overlay_monitor_rtss"}, {"is_fallback_assumption": True},
                       {"rule_id": "fallback_raytracing"}, {"evidence_level_tag": "【社区高频】"}):
            for protected in (active, done):
                old = dict(current, top_reasons=[marker], repair_plan=protected)
                cleaned = filter_legacy_references(old)
                self.assertFalse(cleaned.get("top_reasons"))
                self.assertEqual(cleaned["repair_plan"], protected)
                renewed = prepare_delivery(old, capabilities={})
                self.assertNotEqual(renewed["repair_plan"]["plan_id"], protected["plan_id"])
                self.assertFalse(renewed["repair_plan"]["agent"])

    def test_stale_missing_and_refreshed_sources(self):
        reviewed = datetime.fromisoformat(_catalog("version_notes")[0]["reviewed_on"]).replace(tzinfo=timezone.utc)
        base = json.loads(run_cli("--symptom", "crash_rt", "--game-version", "4.0")[1])
        def at(days):
            return (reviewed + timedelta(days=days)).isoformat()
        self.assertNotIn("versions_stale", knowledge_for(dict(base, generated_at_utc=at(30)))["refresh"])
        old = dict(base, generated_at_utc=at(31))
        self.assertIn("versions_stale", knowledge_for(old)["refresh"])
        fresh = {"category": "announcement", "applicable_version": "4.0",
                 "content_access": "full_text", "published_at": at(23)[:10], "retrieved_at": at(30)}
        old["official_verification"] = {"sources": [fresh]}
        self.assertNotIn("new_version", knowledge_for(old)["refresh"])
        fresh["content_access"] = "snippet_only"
        self.assertIn("new_version", knowledge_for(old)["refresh"])
        with tempfile.TemporaryDirectory() as folder, patch("scripts.knowledge._ASSETS", Path(folder)):
            damaged = knowledge_for(old)
            self.assertIn("drivers_unavailable", damaged["refresh"])
            self.assertIn("versions_unavailable", damaged["refresh"])
            self.assertNotIn("public_unavailable", damaged["refresh"])
            self.assertFalse(damaged["drivers"] or damaged["versions"])

    def test_fix_is_historical_and_bound_to_the_scenario(self):
        data = json.loads(run_cli("--symptom", "crash_scene", "--scenario", "wardrobe", "--game-version", "2.5.1")[1])
        self.assertEqual(data["knowledge"]["versions"][0]["fixed_in_version"], "2.5")
        updated = prepare_delivery(data, test={"scenario": "photo", "game_version": "2.5.1"})
        self.assertFalse(updated["knowledge"]["versions"])
        changed = prepare_delivery(data, test={"scenario": "wardrobe", "game_version": "3.0"})
        self.assertEqual([(r["game_version"], r["status"]) for r in changed["knowledge"]["versions"]],
                         [("3.0", "guidance")])
        self.assertNotIn("fixed_in_version", changed["knowledge"]["versions"][0])
        fixed = json.loads(run_cli("--symptom", "crash_rt",
                        collect_raw_cim=hw("NVIDIA RTX 5080", "32.0.15.7628"))[1])
        self.assertEqual(fixed["knowledge"]["drivers"][0]["state"], "listed_fixed")
        for conflict in ("adapter_mismatch", "historical", "driver_changed_since_log"):
            base = dict(fixed, analysis={"scope": {conflict: True}})
            self.assertFalse(knowledge_for(base)["drivers"])
        self.assertIsNone(compare_driver_versions(None, "25.6.1", "32.0.21013.1000")["driver_changed_since_log"])

    def test_damaged_catalogs_do_not_supply_claims_or_break_reports(self):
        from scripts.knowledge import _ASSETS
        for key, update in (("driver_issues", {"url": "https://steamcommunity.com/"}),
                            ("driver_issues", {"versions": [None]}),
                            ("version_notes", {"fixed_in_version": "4.2"})):
            catalog = json.loads((_ASSETS / (key + ".json")).read_text(encoding="utf-8"))
            catalog["items"][0].update(update)
            with (self.subTest(key=key, change=update), tempfile.TemporaryDirectory() as td,
                  patch("scripts.knowledge._ASSETS", Path(td))):
                (Path(td) / (key + ".json")).write_text(json.dumps(catalog), encoding="utf-8")
                (Path(td) / "official_links.json").write_bytes((_ASSETS / "official_links.json").read_bytes())
                self.assertEqual(_catalog(key), ({}, []))

    def test_no_version_inheritance_from_offline_or_changed_inputs(self):
        from scripts.parse_references import review_references
        for status in ("offline", "garbled"):
            snap = {"verification_status": status, "game_version_observed": "2.5"}
            self.assertIsNone(review_references(snap, {}, branch="crash_rt")["game_version"])
        base = json.loads(run_cli("--symptom", "crash_rt", "--game-version", "2.6")[1])
        base["reference_review"]["sources"] = [{"game_version": "2.6", "state": "matched"}]
        updated = prepare_delivery(base, test={"game_version": "3.0"})
        self.assertFalse(updated["reference_review"]["sources"])
        self.assertFalse(updated["reference_review"]["version_mismatch"])
        self.assertEqual(updated["reference_review"]["game_version"], "3.0")
        self.assertEqual(base["reference_review"]["game_version"], "2.6")

    def test_personal_import_is_explicit_bounded_and_not_a_permission(self):
        for arg in ("--no-triage", "--no-redact"):
            self.assertEqual(run_cli("--case-summary", "x.json", arg)[0], 2)
        with patch("scripts.run_diagnosis.load_summary") as loader:
            for paths in (["x.json"] * 2, [f"{n}.json" for n in range(9)]):
                self.assertEqual(run_cli(*(word for p in paths for word in ("--case-summary", p)))[0], 2)
            loader.assert_not_called()
        self.assertEqual(run_cli("--case-summary", "x.json", "--quality-goal", "smooth")[0], 2)
