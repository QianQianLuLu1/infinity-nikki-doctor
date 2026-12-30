"""Official-tier baseline, online verification snapshot, and ini reading tests (T8).

Covers the three required scenario groups defined in the project plan:
- Normal:   N1 (RTX 5070 + verified snapshot -> ultra tier everywhere, no "当前档位未确认"),
            N2 (UTF-8 / UTF-16LE ini -> sg.* read and current_reading.available),
            N3 (10 triage branches + emit-actions -> pending_verification & candidate_only).
- Boundary: B1 (builtin baseline still gives ultra for RTX 5070),
            B2 (offline snapshot -> explicit offline_reason and user steps),
            B3 (snippet_only / missing dates / non-official host / empty tiers -> partial + no pollution),
            B4 (RTX 5070 over budget 1.29 -> official tier stays ultra, adjustments only candidates),
            B5 (RTX 2060 -> refined, GTX 1060 6GB -> balanced, Win11 23H2 partial, 15.6GB RAM ok).
- Abnormal: E1 (missing / directory / symlink / non-.json / >512KB / control chars -> rc=2, empty stdout),
            E2 (invalid JSON / non-dict top / wrong schema_version -> rc=2),
            E3 (XSS strings, fake host `nuanpaper.com.evil.com`, contradictory fixed_in_version),
            E4 (ini empty / >128KB / BOM-less UTF-16LE / GBK mixed -> structured status + diagnostics.read_note).
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

if __package__:
    from .html_checks import link_errors
else:
    from html_checks import link_errors

from scripts.collect_game_config import inspect_game_config
from scripts.collect_official_snapshot import load_official_snapshot
from scripts.collect_tier_map import load_tier_map
from scripts.parse_official_snapshot import build_official_verification, is_official_https_url
from scripts.parse_quality_budget import build_quality_budget, resolve_gpu_reference_tier
from scripts.report_device_card import build_device_card
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts import triage_planner
from scripts.triage_symptom_branches import BRANCH_KEYS

TIER_MAP = load_tier_map()
FIXTURES = SKILL_ROOT / "tests"


def _load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _rt_report(gpu_name: str = "NVIDIA GeForce RTX 5070", os_build: str = "26100", ram_gb: float = 15.62) -> dict:
    return {
        "schema_version": "m2.v1",
        "skill_version": "0.4.1",
        "system": {"os_caption": "Microsoft Windows 11 专业版", "os_build": os_build, "total_ram_gb": ram_gb},
        "cpu": {"name": "Intel Core i7-12700KF", "cores": 12, "logical": 20},
        "gpu": {"adapters": [{"name": gpu_name, "vendor": "NVIDIA", "gpu_kind": "discrete", "driver_version": "32.0.15.7698"}], "has_discrete_gpu": True},
        "storage": {"free_gb": 120.0, "media_type": "SSD", "meets_60gb_recommendation": True},
        "game_discovery": {"found": True, "install_dir": "D:/Games/InfinityNikki"},
        "game_config": {
            "read_only": True,
            "user_settings": {
                "exists": True,
                "status": "private_encoded",
                "values": {},
                "diagnostics": {
                    "format": "xyp_private_encoded",
                    "encoding": "xyp_private",
                    "read_note": "该配置文件为游戏 _XYP_ 私有编码格式，按红线不逆向解密；请到游戏内 设置 → 图像 核对。",
                },
            },
            "psoversion": {"values": {}, "status": "not_found"},
            "warnings": [],
        },
        "crash_evidence": {"signatures": [], "memory_budget": None, "adapter_runtime_info": None},
        "probes": [],
        "write_policy": {"game_dir_modified": False},
    }


def _full_report(snapshot_data: dict | None) -> dict:
    rep = _rt_report()
    ov = build_official_verification(snapshot_data, TIER_MAP, generated_at="2026-12-25T12:00:00+00:00")
    rep["official_verification"] = ov
    rep["quality_budget"] = build_quality_budget(rep, TIER_MAP)
    rep["device_card"] = build_device_card(rep, rep["quality_budget"], TIER_MAP)
    rep["official_known_issues"] = []
    rep["top_reasons"] = []
    rep["guide_cards"] = []
    return rep


def _run_cli(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(FIXTURES / "fixture_cli.py"), *args],
        cwd=str(SKILL_ROOT),
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


class TestNormalOfficialVerification(unittest.TestCase):
    def test_n1_rtx5070_verified_snapshot_ultra_and_citations_everywhere(self):
        snap = _load_fixture("official_snapshot_verified.json")
        rep = _full_report(snap)
        ov = rep["official_verification"]
        self.assertEqual("web_snapshot_verified", ov["mode"])
        self.assertTrue(ov["verified"])
        self.assertEqual("web_snapshot", ov["tier_source"]["origin"])
        self.assertEqual("2026-11-25", ov["tier_source"]["published_at"])
        self.assertEqual("3.0", ov["tier_source"]["applicable_version"])
        self.assertTrue(ov["tier_source"]["retrieved_at"])

        qb = rep["quality_budget"]
        self.assertEqual("ultra", qb["official_tier"])
        self.assertEqual("极致档", qb["official_tier_label"])
        self.assertEqual("极致档", qb["recommended_tier_label"])
        self.assertEqual("极致档", rep["device_card"]["tier"]["official_tier_label"])

        md = render_markdown_report(rep, lang="zh-CN")
        html = render_html_report(rep, lang="zh-CN")
        blob_json = json.dumps(rep, ensure_ascii=False)
        for text in (md, html, blob_json):
            self.assertIn("极致档", text)
            self.assertIn("https://infinitynikki.nuanpaper.com/news/1173", text)
            self.assertNotIn("当前档位未确认", text)
            self.assertNotIn("推荐档", text)
        self.assertIn("2026-11-25", html)
        self.assertIn("3.0", html)
        self.assertIn("_XYP_", html)
        self.assertIn('id="official-verification"', html)
        # Conclusion-first first screen: top3 -> device -> official sources (appendix right after the overview).
        self.assertLess(html.index('id="top3"'), html.index('id="device"'), "HTML 结论段应早于设备段")
        self.assertLess(html.index('id="device"'), html.index('id="official-verification"'))

    def test_n2_plaintext_utf8_and_utf16le_ini_readings(self):
        body = (
            "[/Script/Engine.UserSettings]\n"
            "sg.ShadowQuality=3\n"
            "sg.TextureQuality=2\n"
            "sg.GlobalIlluminationQuality=3\n"
            "sg.PostProcessQuality=3\n"
            "sg.ViewDistanceQuality=2\n"
            "SecretNonWhitelistKey=should_not_leak\n"
        ).encode("utf-8")
        variants = {
            "utf8": body,
            "utf16le_bom": b"\xff\xfe" + body.decode("utf-8").encode("utf-16-le"),
        }
        for label, raw in variants.items():
            with self.subTest(encoding=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ini_dir = root / "Saved" / "Config" / "Windows"
                ini_dir.mkdir(parents=True)
                (ini_dir / "GameUserSettings.ini").write_bytes(raw)
                cfg = inspect_game_config(root)
                us = cfg["user_settings"]
                self.assertEqual("ok", us["status"])
                self.assertNotIn("SecretNonWhitelistKey", us["values"])
                self.assertEqual("3", us["values"]["sg.PostProcessQuality"])
                self.assertIn("diagnostics", us)

                rep = _rt_report()
                rep["game_config"] = cfg
                qb = build_quality_budget(rep, TIER_MAP)
                self.assertTrue(qb["current_reading"]["available"], qb["current_reading"])
                self.assertIn("阴影", qb["current_reading"]["summary"] + qb["current_reading"]["detail"])
                self.assertEqual("极致档", qb["official_tier_label"])


class TestBoundaryOfficialVerification(unittest.TestCase):
    def test_discussions_on_a_publisher_site_are_not_official_announcements(self):
        for url in ("https://forum.infoldgames.com/thread/42",
                    "https://infinitynikki.nuanpaper.com/community/posts/42"):
            self.assertFalse(is_official_https_url(url))

    def test_external_steps_cannot_turn_a_post_into_an_instruction(self):
        for filename in ("official_snapshot_verified.json", "official_snapshot_offline.json"):
            data = _load_fixture(filename)
            data["user_confirmation_steps"] = ["修改 PSOVersion.ini 并置只读", "https://example.org/tip"]
            result = _full_report(data)["official_verification"]
            self.assertTrue(result["user_confirmation_steps"])
            self.assertNotIn("置只读", str(result))
            self.assertNotIn("example.org", str(result))

    def test_snapshot_must_not_invent_missing_or_duplicate_requirements(self):
        for field, value in (("cpu", ""), ("os", None), ("ram_gb", None),
                             ("ram_gb", True), ("ram_gb", -16), ("key", "balanced")):
            with self.subTest(field=field, value=value):
                snap = _load_fixture("official_snapshot_verified.json")
                snap["pc_tiers"][-1][field] = value
                ov = _full_report(snap)["official_verification"]
                self.assertEqual("web_snapshot_partial", ov["mode"])
                self.assertEqual("builtin_baseline", ov["tier_source"]["origin"])
                self.assertTrue(ov["uncertainty_reasons"])
        snap = _load_fixture("official_snapshot_verified.json")
        snap["pc_tiers"].append(snap["pc_tiers"][0].copy())
        self.assertFalse(_full_report(snap)["official_verification"]["verified"])

    def test_invalid_chronology_does_not_override_the_baseline(self):
        for field, value in (("published_at", "2099-01-01"), ("published_at", "2026-02-30"),
                             ("retrieved_at", "2020-01-01T10:00:00Z"),
                             ("retrieved_at", "2026-12-25T20:00:01+08:00"),
                             ("retrieved_at", "invalid")):
            with self.subTest(field=field, value=value):
                snap = _load_fixture("official_snapshot_verified.json")
                snap["sources"][0][field] = value
                ov = _full_report(snap)["official_verification"]
                self.assertFalse(ov["verified"])
                self.assertEqual("builtin_baseline", ov["tier_source"]["origin"])
        snap = _load_fixture("official_snapshot_verified.json")
        snap["tier_source_url"] += "/other"
        self.assertEqual("builtin_baseline", _full_report(snap)["official_verification"]["tier_source"]["origin"])

    def test_no_invented_full_text_or_version_claim(self):
        for case in ("missing", "snippet", "foreign", "wrong_version", "no_date", "wrong_category"):
            with self.subTest(case=case):
                snap = _load_fixture("official_snapshot_verified.json")
                source = snap["sources"][-1]
                if case == "missing":
                    snap["sources"].pop()
                elif case == "snippet":
                    source["content_access"] = "snippet_only"
                elif case == "foreign":
                    source["url"] = snap["online_known_issues"][0]["source_url"] = "https://example.org/update"
                elif case == "wrong_version":
                    source["applicable_version"] = "3.1"
                elif case == "no_date":
                    source.pop("published_at")
                else:
                    source["category"] = "customer_service"
                ov = _full_report(snap)["official_verification"]
                self.assertEqual([], ov["online_known_issues"])
                self.assertFalse(ov["verified"])
                self.assertTrue(any("剔除" in n for n in ov["notes"]))
                self.assertTrue(all(is_official_https_url(s["url"]) for s in ov["sources"]))
                if case == "missing":
                    self.assertEqual(1, len(ov["sources"]))
                if case == "snippet":
                    self.assertNotIn("官方资料", ov["sources"][-1]["evidence_level"])

    def test_observed_version_and_customer_service_have_separate_evidence(self):
        snap = _load_fixture("official_snapshot_verified.json")
        snap["game_version_observed"] = "3.1"
        snap["customer_service_notes"] = [
            {"summary": "伪链接", "source_url": "file:///c:/private"},
            {"summary": "仅作个案参考", "retrieved_at": snap["retrieved_at"]},
        ]
        ov = _full_report(snap)["official_verification"]
        self.assertNotIn("game_version_observed", ov)
        self.assertIn("3.1", str(ov["uncertainty_reasons"]))
        self.assertEqual(["仅作个案参考"], [n["summary"] for n in ov["customer_service_notes"]])
        self.assertEqual(2, len(ov["sources"]))

    def test_effective_tiers_drive_the_entire_comparison(self):
        snap = _load_fixture("official_snapshot_verified.json")
        snap["pc_tiers"][-1].update(gpu="RTX 5080", ram_gb=32, os="Windows 11 25H2 及以上")
        snap["pc_tiers"][1]["gpu"] += " / RTX 3060"
        ov = _full_report(snap)["official_verification"]
        self.assertTrue(ov["verified"])
        tiers = ov["effective_tiers"]
        self.assertEqual("refined", resolve_gpu_reference_tier("RTX 3060", TIER_MAP, tiers)["key"])
        self.assertIsNone(resolve_gpu_reference_tier("RTX 5070", TIER_MAP, tiers)["key"])
        report = _rt_report("NVIDIA GeForce RTX 5080")
        report["official_verification"] = ov
        qb = build_quality_budget(report, TIER_MAP)
        self.assertEqual("官方资料", qb["gpu_tier_match"]["evidence_level"])
        self.assertIn("5080", qb["recommended_anchor"])
        self.assertIn("32GB", str(qb["tier_gaps"]))
        self.assertIn("25H2", str(qb["tier_gaps"]))
        rows = {r["item"]: r for r in build_device_card(report, qb, TIER_MAP)["spec_rows"]}
        self.assertEqual("部分满足", rows["内存"]["verdict"])
        self.assertIn("16GB", rows["内存"]["official"])
        self.assertIn("32GB", rows["内存"]["official"])
        self.assertEqual("部分满足", rows["操作系统"]["verdict"])
        self.assertIn("24H2", rows["操作系统"]["official"])
        self.assertIn("25H2", rows["操作系统"]["official"])

    def test_official_fix_entries_require_first_party_release_notes(self):
        links = json.loads((SKILL_ROOT / "assets/official_links.json").read_text(encoding="utf-8"))
        issues = json.loads((SKILL_ROOT / "assets/official_known_issues.json").read_text(encoding="utf-8"))
        for item in issues["items"]:
            if item["status"] == "fixed_in_version_notes":
                source = links[item["source_link_key"]]
                self.assertTrue(is_official_https_url(source["url"]), item["issue_id"])
                self.assertEqual("官方资料", source["evidence_level"])

    def test_b1_builtin_baseline_still_ultra_for_rtx5070(self):
        rep = _full_report(None)
        ov = rep["official_verification"]
        self.assertEqual("builtin_baseline", ov["mode"])
        self.assertFalse(ov["verified"])
        self.assertTrue(ov["uncertainty_reasons"])
        self.assertTrue(ov["user_confirmation_steps"])
        self.assertEqual("2026-11-25", ov["tier_source"]["published_at"])
        self.assertEqual("极致档", rep["quality_budget"]["official_tier_label"])
        self.assertEqual("极致档", rep["device_card"]["tier"]["official_tier_label"])

    def test_b2_offline_snapshot_explains_reason_and_steps(self):
        snap = _load_fixture("official_snapshot_offline.json")
        rep = _full_report(snap)
        ov = rep["official_verification"]
        self.assertEqual("web_snapshot_offline", ov["mode"])
        self.assertFalse(ov["verified"])
        self.assertIn("未提供可用", ov["offline_reason"])
        self.assertTrue(ov["uncertainty_reasons"])
        self.assertTrue(any("离线" in s or "无法联网" in s or "检索" in s for s in ov["uncertainty_reasons"]))
        self.assertTrue(ov["user_confirmation_steps"])
        self.assertEqual("极致档", rep["quality_budget"]["official_tier_label"])
        html = render_html_report(rep, lang="zh-CN")
        self.assertIn("无法联网核验", html)
        self.assertIn("offline_reason", json.dumps(ov))

    def test_b3_partial_declared_verified_does_not_pollute_tiers(self):
        base = _load_fixture("official_snapshot_verified.json")
        cases = []

        s1 = copy.deepcopy(base)
        s1["sources"][0]["content_access"] = "snippet_only"
        cases.append(("snippet_only", s1))

        s2 = copy.deepcopy(base)
        del s2["sources"][0]["published_at"]
        cases.append(("missing_published_at", s2))

        s3 = copy.deepcopy(base)
        del s3["sources"][0]["retrieved_at"]
        s3["retrieved_at"] = None
        cases.append(("missing_retrieved_at", s3))

        s4 = copy.deepcopy(base)
        s4["sources"][0]["url"] = "https://nuanpaper.com.evil.com/news/1173"
        cases.append(("non_official_host", s4))

        s5 = copy.deepcopy(base)
        s5["pc_tiers"] = []
        cases.append(("empty_pc_tiers", s5))

        s6 = copy.deepcopy(base)
        s6["sources"][0]["applicable_version"] = ""
        cases.append(("missing_applicable_version", s6))

        for label, snap in cases:
            with self.subTest(case=label):
                ov = build_official_verification(snap, TIER_MAP)
                self.assertEqual("web_snapshot_partial", ov["mode"])
                self.assertFalse(ov["verified"])
                self.assertTrue(ov["uncertainty_reasons"])
                self.assertTrue(ov["user_confirmation_steps"])
                if label == "missing_applicable_version":
                    # can_use_web_tiers still holds (official full-text + complete tiers), but mode stays partial
                    # and the missing applicable_version is explicitly surfaced in uncertainty_reasons.
                    self.assertEqual("web_snapshot", ov["tier_source"]["origin"])
                    self.assertTrue(any("适用版本" in u or "applicable_version" in u for u in ov["uncertainty_reasons"]))
                    self.assertTrue(is_official_https_url(ov["tier_source"]["url"]))
                else:
                    self.assertEqual("builtin_baseline", ov["tier_source"]["origin"])
                self.assertNotIn("evil.com", ov["tier_source"]["url"])
                self.assertEqual(["balanced", "refined", "ultra"], [t["key"] for t in ov["effective_tiers"]])

    def test_b4_over_budget_keeps_official_ultra_and_candidates_only(self):
        rep = _rt_report()
        rep["crash_evidence"] = {
            "adapter_runtime_info": {"dedicated_vram_mb": 12288},
            "memory_budget": {"local_used_mb": 14200, "local_budget_mb": 11000},
            "signatures": [],
        }
        rep["official_verification"] = build_official_verification(_load_fixture("official_snapshot_verified.json"), TIER_MAP)
        qb = build_quality_budget(rep, TIER_MAP)
        self.assertAlmostEqual(1.29, qb["over_budget_ratio"], places=2)
        self.assertEqual("ultra", qb["official_tier"])
        self.assertEqual("极致档", qb["official_tier_label"])
        self.assertEqual("极致档", qb["recommended_tier_label"])
        self.assertTrue(qb["candidate_stability_options"])
        for opt in qb["candidate_stability_options"]:
            self.assertEqual("待验证假设", opt["status"])
        # _XYP_ private ini -> unknown current levels, never fabricate from-level downgrades:
        self.assertEqual([], qb["suggested_downgrade"])

        # With plaintext readable sg.* values at 极致, concrete from->to candidates do appear (still reference-only):
        rep_plain = copy.deepcopy(rep)
        rep_plain["game_config"]["user_settings"] = {
            "status": "ok",
            "values": {"sg.ShadowQuality": "3", "sg.TextureQuality": "3", "sg.PostProcessQuality": "3"},
        }
        qb_plain = build_quality_budget(rep_plain, TIER_MAP)
        self.assertEqual("极致档", qb_plain["official_tier_label"])
        self.assertTrue(qb_plain["suggested_downgrade"])
        self.assertEqual("极致", qb_plain["suggested_downgrade"][0]["from"])

    def test_b5_other_gpus_and_os_ram_thresholds(self):
        for gpu_name, expected_key, expected_label in (
            ("NVIDIA GeForce RTX 2060", "refined", "精致档"),
            ("NVIDIA GeForce GTX 1060 6GB", "balanced", "平衡档"),
        ):
            rep = _rt_report(gpu_name=gpu_name, ram_gb=15.62)
            rep["official_verification"] = build_official_verification(None, TIER_MAP)
            qb = build_quality_budget(rep, TIER_MAP)
            card = build_device_card(rep, qb, TIER_MAP)
            self.assertEqual(expected_key, qb["official_tier"])
            self.assertEqual(expected_label, qb["official_tier_label"])
            rows = {r["item"]: r for r in card["spec_rows"]}
            self.assertEqual("满足", rows["内存"]["verdict"])

        win23 = _rt_report(gpu_name="NVIDIA GeForce RTX 2060", os_build="22631")
        card23 = build_device_card(win23, build_quality_budget(win23, TIER_MAP), TIER_MAP)
        rows23 = {r["item"]: r for r in card23["spec_rows"]}
        self.assertEqual("部分满足", rows23["操作系统"]["verdict"])


class TestAbnormalOfficialVerification(unittest.TestCase):
    def _assert_rc2(self, bad_arg: str) -> None:
        proc = _run_cli(["--official-snapshot", bad_arg, "--format", "json"])
        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertEqual("", proc.stdout, "参数校验失败必须在探针输出前拒绝，stdout 必须为空")
        self.assertTrue(proc.stderr.startswith("参数校验失败"), proc.stderr[:200])

    def test_e1_path_validation_rejects_before_probes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._assert_rc2(str(root / "does_not_exist.json"))
            self._assert_rc2(str(root))  # directory

            txt_file = root / "snapshot.txt"
            txt_file.write_text("{}", encoding="utf-8")
            self._assert_rc2(str(txt_file))  # not .json

            big_file = root / "big.json"
            big_file.write_bytes(b"{" + b" " * (513 * 1024) + b"}")
            self._assert_rc2(str(big_file))

            empty_file = root / "empty.json"
            empty_file.write_bytes(b"")
            self._assert_rc2(str(empty_file))

            self._assert_rc2(str(root / "bad\nname.json"))

            target = root / "real.json"
            target.write_text("{}", encoding="utf-8")
            link_path = root / "link.json"
            try:
                link_path.symlink_to(target)
            except OSError:
                link_path = None
            if link_path is not None and link_path.exists():
                self._assert_rc2(str(link_path))

    def test_e2_invalid_json_schema_or_non_dict_rejected_with_rc2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, content in (
                ("broken.json", "{not valid json"),
                ("array.json", "[1, 2, 3]"),
                ("wrong_schema.json", json.dumps({"schema_version": "wrong.v9"})),
            ):
                p = root / name
                p.write_text(content, encoding="utf-8")
                with self.subTest(name=name):
                    self._assert_rc2(str(p))

    def test_e3_xss_fake_domain_and_contradictory_known_issues(self):
        for url in ("https://nuanpaper.com:443@other.example/", "https://nuanpaper.com:8888/",
                    "https://nuanpaper.com example.org/", "https://a..nuanpaper.com/"):
            self.assertFalse(is_official_https_url(url), url)
        self.assertFalse(is_official_https_url("https://nuanpaper.com.evil.com/news/1173"))
        self.assertFalse(is_official_https_url("https://evil@nuanpaper.com/news/1173"))
        self.assertFalse(is_official_https_url("http://infinitynikki.nuanpaper.com/news/1173"))
        self.assertTrue(is_official_https_url("https://infinitynikki.nuanpaper.com/news/1173"))
        self.assertTrue(is_official_https_url("https://www.infoldgames.com/news/1"))

        snap = _load_fixture("official_snapshot_offline.json")
        snap["offline_reason"] = '<script>alert("xss")</script> 环境无网络 href="http://evil"'
        snap["online_known_issues"] = [
            {
                "title": "缺修复版本的假修复 <b>x</b>",
                "status": "fixed_in_version_notes",
                "fixed_in_version": None,
                "source_url": "https://infinitynikki.nuanpaper.com/news/1",
            },
            {
                "title": "官方提及却被写了修复版本",
                "status": "acknowledged_in_statement",
                "fixed_in_version": "3.0",
                "source_url": "https://infinitynikki.nuanpaper.com/news/1",
            },
            {
                "title": "非官方域却声称版本说明修复",
                "status": "fixed_in_version_notes",
                "fixed_in_version": "3.0",
                "source_url": "https://nuanpaper.com.evil.com/news/1",
            },
        ]
        rep = _full_report(snap)
        rep["top_reasons"] = [{
            "rank": 1,
            "rule_id": "xss_fixture",
            "title": '候选签名 <script>alert(1)</script>',
            "score": 42,
            "confidence": "low",
            "confidence_label": "弱",
            "evidence_level": "技术推断",
            "primary_category": "gpu_crash",
            "actions": [],
            "evidence": ['伪属性文本 href="http://evil.example"'],
        }]
        ov = rep["official_verification"]
        self.assertEqual([], ov["online_known_issues"], "矛盾或不合法的已知问题条目必须全部剔除")
        self.assertTrue(any("剔除" in n for n in ov["notes"]))

        html = render_html_report(rep, lang="zh-CN")
        self.assertNotIn('<script>alert("xss")</script>', html)
        self.assertIn("&lt;script&gt;", html)
        self.assertEqual(link_errors(html), [])
        for forbidden in ('src="http', "<link ", "<script src", "url(http"):
            self.assertNotIn(forbidden, html)
        self.assertEqual(html.count('<button type="button" data-dim='), 7)  # "all" + the six canonical dimensions


class TestCandidateHypothesesAndActionsAllBranches(unittest.TestCase):
    def test_n3_all_branches_pending_verification_and_candidate_actions(self):
        self.assertCountEqual(BRANCH_KEYS, (
            "launch_fail", "update_fail", "crash_in_play", "crash_rt", "crash_scene", "crash_on_exit",
            "app_hang", "loading_stall", "gpu_timeout", "performance", "unknown",
            "login_fail", "disconnect", "high_latency",
        ))
        for branch in BRANCH_KEYS:
            with self.subTest(branch=branch):
                pre = triage_planner.plan(symptom=branch, hint=None, answers=None, deep_enabled=False)
                self.assertEqual(branch, pre["branch"])
                hyps = triage_planner.refine(pre, {"gpu": {"adapters": []}, "crash_evidence": {}})["hypotheses"]
                self.assertEqual(hyps, [])
                sample = {"crash_evidence": {"signatures": [{"rule_id": "dxgi_device_removed"},
                                                             {"rule_id": "shader_compile_failure"}]}}
                for h in triage_planner.refine(pre, sample)["hypotheses"]:
                    self.assertTrue(h["matched_evidence"])
                    self.assertEqual("pending_verification", h["status"])
                    self.assertEqual("待验证假设", h["status_label"])
                    self.assertGreaterEqual(len(h["verification"]), 2)

        # Verify actions candidate contract end-to-end via in-process build_actions on rich flags.
        from scripts.actions_catalog import build_actions
        rich_triage = {
            "branch": "crash_rt",
            "actions_planned": [
                "runtime_install", "cache_clean", "launcher_repair", "driver_install",
                "quality_tier_adjust", "engine_ini_backup", "system_policy_review",
            ],
            "evidence_flags": {
                "missing_runtime": True, "gpu_signature": True, "engine_ini": True,
                "cache_signature": True, "client_repair_needed": True, "vram_over": True,
                "tdr": True, "overlay_running": True,
            },
        }
        snap = _rt_report()
        snap["crash_evidence"]["signatures"] = [{"rule_id": "dxgi_device_removed"}, {"rule_id": "shader_compile_failure"}]
        snap["game_discovery"]["install_dir"] = "D:/Games/InfinityNikki"
        snap["game_config"]["user_engine_ini"] = {"exists": True, "overridden_keys": ["r.ScreenPercentage"]}
        snap["system_policy"] = {"findings": [{"code": "pagefile_disabled"}]}
        snap["gpu_usage"] = {"contention_detected": True, "background_consumers": [{"process": "chrome.exe"}]}
        snap["quality_budget"] = build_quality_budget(snap, TIER_MAP)
        acts = build_actions(snap, rich_triage)
        self.assertEqual("executing_agent_decides", acts["execution_owner"])
        self.assertEqual("candidate_reference_only", acts["positioning"])
        self.assertTrue(acts["skill_never_executes"])
        self.assertGreater(acts["count"], 3)
        for item in acts["items"]:
            self.assertTrue(item["candidate_only"])
            self.assertEqual("pending_verification", item["status"])
            self.assertTrue(item["user_confirmation_required"])
            self.assertEqual("candidate_reference_only", item["positioning"])

    def test_real_cli_json_with_offline_fixture_snapshot(self):
        proc = _run_cli(["--official-snapshot", str(FIXTURES / "official_snapshot_offline.json"), "--format", "json"])
        self.assertEqual(0, proc.returncode, proc.stderr[:400])
        data = json.loads(proc.stdout)
        self.assertEqual("0.12.0", data["skill_version"])
        self.assertEqual("m2.v1", data["schema_version"])
        self.assertTrue(data["input"]["official_snapshot_supplied"])
        self.assertEqual("web_snapshot_offline", data["official_verification"]["mode"])
        # Exercise the budget contract without reading a real device.
        budget = data["quality_budget"]
        self.assertEqual("builtin_baseline", budget["tier_source"]["origin"])
        self.assertEqual(data["device_card"]["tier"]["official_tier_label"], budget["official_tier_label"])
        self.assertEqual(build_quality_budget(data, TIER_MAP)["official_tier"], budget["official_tier"])


if __name__ == "__main__":
    unittest.main()
