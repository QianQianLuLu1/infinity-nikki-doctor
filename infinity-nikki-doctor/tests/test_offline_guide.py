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
        self.assertEqual(link_errors(page), [])
        self.assertNotRegex(page, r'(?i)\b(fetch|XMLHttpRequest|WebSocket|localStorage|sessionStorage|eval|sendBeacon)\b|\bsrc=["\x27]https?')
        self.assertNotIn("执行 A1", page)

    def test_history_update_trial_and_follow_up_are_chat_requests_with_offline_fallbacks(self):
        guide = (Path(__file__).resolve().parents[1] / "assets" / "guide.html").read_text("utf-8")
        fallback = guide.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
        for label in ("健康档案", "更新体检", "显存", "恢复预览", "Health history", "Update check", "VRAM", "Recovery"):
            self.assertIn(label, fallback)
        self.assertNotIn("CLEAR-", guide)
        self.assertNotIn("Run A1", guide)
        self.assertNotIn("showOpenFilePicker", guide)
        self.assertNotIn('type="file"', guide)
