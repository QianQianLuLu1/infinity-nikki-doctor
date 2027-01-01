"""The offline page must be usable without Python, accounts or a service."""
import json
from pathlib import Path
import re
import unittest

if __package__:
    from .html_checks import link_errors
else:
    from html_checks import link_errors

from scripts import SKILL_VERSION
from scripts.monitor_metrics import MAX_SAMPLES
from scripts.player_context import SOURCES
from scripts.report_telemetry import _SOURCES as TRACE_SOURCES
from scripts.scene_guidance import SCENES
from scripts.triage_questionnaire import pick_questions
from scripts.triage_symptom_branches import BRANCHES, branch_label


class OfflineGuideTests(unittest.TestCase):
    def test_static_catalog_matches_live_questions_and_has_no_external_dependencies(self):
        guide = Path(__file__).resolve().parents[1] / "assets" / "guide.html"
        page = guide.read_text("utf-8")
        data = json.loads(re.search(r'<script id="catalog" type="application/json">(.*?)</script>', page, re.S)[1])
        self.assertEqual(SKILL_VERSION, data["version"])
        self.assertEqual(data["scenes"], {key: list(names) for key, names in SCENES.items()})
        self.assertEqual(set(data["issues"]), set(BRANCHES))
        for branch, meta in data["issues"].items():
            self.assertEqual(meta["name"], [branch_label(branch), branch_label(branch, True)])
            expected = pick_questions(branch)
            self.assertEqual(len(expected), len(meta["questions"]))
            for q, entry in zip(expected, meta["questions"]):
                self.assertEqual((q["key"], q["text"]), (entry["key"], entry["prompt"][0]))
                self.assertEqual({v["value"]: v["label"] for v in q["options"]},
                                 {k: v[0] for k,v in entry["options"].items()})
                self.assertTrue(all(v[1] for v in entry["options"].values()))
        self.assertIn("<noscript>", page)
        for label in ("三步开始", "支持范围与隐私", "现象、场景和大概时间", "健康档案默认关闭", "不代表授权执行", "Three steps", "Scope and privacy", "symptom, scene and approximate time", "Health history is off by default", "does not authorize an action"):
            self.assertIn(label, page)
        for route in ("排查故障", "优化画质", "管理缓存", "更新体检", "健康档案", "修复与复测", "Troubleshoot", "Graphics settings", "Shader cache", "Update check", "Health history", "Repair and retest"):
            self.assertIn(route, page)
        self.assertEqual(link_errors(page), [])
        self.assertNotRegex(page, r'(?i)\b(fetch|XMLHttpRequest|WebSocket|localStorage|sessionStorage|eval|sendBeacon)\b|\bsrc=["\x27]https?')
        self.assertNotIn("执行 A1", page)

    def test_graphics_test_uses_supported_sources_and_optional_bilingual_windows(self):
        page = (Path(__file__).resolve().parents[1] / "assets" / "guide.html").read_text("utf-8")
        data = json.loads(re.search(r'<script id="catalog" type="application/json">(.*?)</script>', page, re.S)[1])
        expected = {*SOURCES, "table", "hwinfo", "presentmon", "lhm_csv"}
        self.assertEqual(data["trialSources"], {key: list(TRACE_SOURCES[key]) for key in expected})
        self.assertEqual(data["trialMaxSamples"], MAX_SAMPLES)
        fallback = page.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
        for stage in ("调整前", "调整后"):
            self.assertRegex(fallback, rf"{stage}[^<]+来源[^<]+秒[^<]+样本数")
        for stage in ("Before", "After"):
            self.assertRegex(fallback, rf"{stage}[^<]+source[^<]+seconds[^<]+samples")
        for label in ("驱动", "帧生成", "driver", "frame generation", "单次读数", "Single readings"):
            self.assertIn(label, fallback)

    def test_history_update_trial_and_follow_up_are_chat_requests_with_offline_fallbacks(self):
        guide = (Path(__file__).resolve().parents[1] / "assets" / "guide.html").read_text("utf-8")
        fallback = guide.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
        for label in ("健康档案", "更新体检", "显存", "恢复预览", "Health history", "Update check", "VRAM", "Recovery"):
            self.assertIn(label, fallback)
        self.assertNotIn("CLEAR-", guide)
        self.assertNotIn("Run A1", guide)
        self.assertNotIn("showOpenFilePicker", guide)
        self.assertNotIn('type="file"', guide)
