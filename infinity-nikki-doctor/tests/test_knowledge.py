"""Compatibility facts and case references never provide approval or a diagnosis."""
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
                                       ("global", "2026-11-27T02:00:00+08:00", 0),
                                       ("cn", "2026-11-27T11:00:00+08:00", 0)):
            data = json.loads(run_cli(*args, "--region", region, "--incident-at", when)[1])
            self.assertEqual(len(data["knowledge"]["versions"]), expected)
        data = json.loads(run_cli("--symptom", "crash_rt", "--game-version", "4.0")[1])
        self.assertTrue(data["knowledge"]["refresh"])
        self.assertFalse(data["knowledge"]["versions"])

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
            self.assertTrue(r["knowledge"]["public"])
            self.assertNotIn("test_at", str(r["knowledge"]))
            self.assertNotIn("personal", str(build_summary(r)))
            for fmt in ("markdown", "html"):
                text = run_cli(*args, "--case-summary", str(p), fmt=fmt)[1]
                self.assertIn("个人案例", text)
                self.assertIn("公开案例", text)
                self.assertIn("暂未复现", text)
            p.write_text(json.dumps(dict(summary, approval="Execute A1")))
            self.assertEqual(run_cli(*args, "--case-summary", str(p))[0], 2)
            self.assertEqual(run_cli(*args, "--case-summary", str(q), "--no-redact")[0], 2)

    def test_public_data_is_non_authoritative(self):
        base = json.loads(run_cli("--symptom", "crash_rt", "--game-version", "2.6")[1])
        matched = base["knowledge"]["public"]
        self.assertEqual(matched[0]["outcome"], "mixed")
        self.assertTrue(matched[0]["url"].startswith("https://steamcommunity.com/"))
        self.assertFalse(prepare_delivery(base, capabilities={})["repair_plan"]["agent"])
        self.assertNotIn("cache_clean", str(base["repair_plan"]))

    def test_shipped_sources_have_independent_bilingual_records(self):
        from scripts.triage_symptom_branches import BRANCHES
        from scripts.scene_guidance import SCENES
        for key, minimum in (("driver_issues", 5), ("public_cases", 7), ("version_notes", 4)):
            data, items = _catalog(key)
            self.assertGreaterEqual(len(items), minimum)
            self.assertEqual(len(items), len({r["id"] for r in items}))
            for row in items:
                self.assertTrue(set(row["branches"]) <= set(BRANCHES))
                if row.get("scenario"):
                    self.assertIn(row["scenario"], SCENES)
                self.assertNotEqual(row["zh"], row["en"])
                self.assertLessEqual(date.fromisoformat(row["published_at"]), date.fromisoformat(data["reviewed_on"]))
                if key == "public_cases":
                    self.assertRegex(row["url"], r"^https://steamcommunity\.com/app/3164330/discussions/0/\d+/$")
                    self.assertIn(row["outcome"], ["mixed", "recurred", "inconclusive"])
                if row.get("vendor") == "AMD":
                    release, store = row["versions"]
                    self.assertEqual(AMD_RELEASES[store], release)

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
            self.assertIn("public_unavailable", damaged["refresh"])
            self.assertFalse(damaged["public"])

    def test_fix_is_historical_and_bound_to_the_scenario(self):
        data = json.loads(run_cli("--symptom", "crash_scene", "--scenario", "wardrobe", "--game-version", "2.5.1")[1])
        self.assertEqual(data["knowledge"]["versions"][0]["fixed_in_version"], "2.5")
        updated = prepare_delivery(data, test={"scenario": "photo", "game_version": "2.5.1"})
        self.assertFalse(updated["knowledge"]["versions"])
        changed = prepare_delivery(data, test={"scenario": "wardrobe", "game_version": "3.0"})
        self.assertFalse(changed["knowledge"]["versions"])
        fixed = json.loads(run_cli("--symptom", "crash_rt",
                        collect_raw_cim=hw("NVIDIA RTX 5080", "32.0.15.7628"))[1])
        self.assertEqual(fixed["knowledge"]["drivers"][0]["state"], "listed_fixed")
        for conflict in ("adapter_mismatch", "historical", "driver_changed_since_log"):
            base = dict(fixed, analysis={"scope": {conflict: True}})
            self.assertFalse(knowledge_for(base)["drivers"])
        self.assertIsNone(compare_driver_versions(None, "25.6.1", "32.0.21013.1000")["driver_changed_since_log"])

    def test_damaged_catalogs_do_not_supply_claims_or_break_reports(self):
        from scripts.knowledge import _ASSETS
        for key, update in (("public_cases", {"outcome": "success"}),
                            ("public_cases", {"url": "https://steamcommunity.com/"}),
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
