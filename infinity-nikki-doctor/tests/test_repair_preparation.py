"""Exercise the approval boundary and preparation labels with simulated targets only."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from scripts import actions_approval as gate, repair_local
from scripts.actions_plan import build_cache_plan
from scripts.repair_actions import REVERSIBLE
from scripts.repair_preparation import preparation_text
from scripts.repair_session import RepairSession, _card
from test_actions_approval import _preview
from test_repairs import report


class PreparationTests(unittest.TestCase):
    def test_windows_preparation_precedes_approval_and_is_sealed_with_the_plan(self):
        for key in sorted(gate.REPAIRS):
            for undo in ((False, True) if key in REVERSIBLE else (False,)):
                with self.subTest(key=key, undo=undo):
                    plan = _card(report(), key, "Synthetic target", "a" * 20, undo, minutes=9)
                    row, = plan["agent"]
                    hints = row["preparation"]
                    self.assertEqual(set(hints) - {"minutes"}, {"duration", "difficulty", "restart"})
                    self.assertEqual("minutes" in hints, key == "power_plan" and not undo)
                    for lang, title in (("zh-CN", "预计耗时"), ("en", "Estimated time")):
                        text = preparation_text(row, lang)
                        self.assertIn(title, text)
                        self.assertIn("Difficulty" if lang == "en" else "难度", text)
                        self.assertNotIn("Synthetic target", text)
                        self.assertNotIn("\n", text)
                    wording = preparation_text(row, "zh-CN")
                    if key in ("gpu_preference", "graphics_reset", "verify_client"):
                        self.assertIn("重开游戏", wording)
                        self.assertNotIn("重启电脑", wording)
                    elif key == "pagefile_auto":
                        self.assertIn("重启电脑后核验", wording)
                    elif key in ("dism_repair", "sfc_repair", "vc_setup", "gpu_setup"):
                        self.assertIn("可能需要重启电脑", wording)
                    else:
                        self.assertIn("无需重启电脑", wording)
                    changed = deepcopy(plan)
                    changed["agent"][0]["preparation"]["duration"] = "unknown"
                    with self.assertRaises(gate.ApprovalError):
                        gate.approve_plan(changed, "执行 A1", current_plan_id=plan["plan_id"])
                    self.assertEqual(preparation_text(changed["agent"][0], "zh-CN"), "")
                    self.assertEqual(preparation_text(dict(row, status="cancelled"), "zh-CN"), "")
        self.assertEqual(preparation_text({"id": "quit_app"}, "zh-CN"), "")

    def test_power_timer_uses_the_checked_duration_and_never_reuses_it_for_undo(self):
        snapshot = {"active": repair_local.SAVER, "plans": [repair_local.SAVER, repair_local.BALANCED], "ac": True}
        with patch.object(repair_local, "_invoke", return_value=snapshot):
            for minutes in (1, 17, 60):
                session = RepairSession(report(), "power_plan", minutes=minutes, facts={"on_ac": True}, use_history=False)
                row, = session.report["repair_plan"]["agent"]
                self.assertEqual(row["preparation"]["minutes"], minutes)
                self.assertIn(f"{minutes} 分钟", preparation_text(row, "zh-CN"))
                self.assertIn(f"{minutes} min", preparation_text(row, "en"))
            snapshot["active"] = repair_local.BALANCED
            prior = {"before": repair_local.SAVER, "after": repair_local.BALANCED}
            with patch.object(repair_local, "_load", return_value=prior):
                undo = RepairSession.requested("power_plan", recovery="synthetic", use_history=False)
                row, = undo.report["repair_plan"]["agent"]
                self.assertNotIn("minutes", row["preparation"])
                self.assertNotIn("试用", preparation_text(row, "zh-CN"))

    def test_cache_preparation_distinguishes_preview_and_confirmed_scope(self):
        for restore in (False, True):
            preview = _preview(restore=restore)
            for write in (False, True):
                plan = build_cache_plan("synthetic", restore=restore, allow_write=write)
                pin = dict(current_plan_id=plan["plan_id"])
                row, = plan["agent"]
                label = preparation_text(row, "zh-CN")
                self.assertIn("无需重启电脑", label)
                self.assertIn("文件量和磁盘速度", label)
                self.assertIn("写入前须退出" if write else "无需退出游戏", label)
                self.assertIn("No PC restart", preparation_text(row, "en"))
                running = gate.start_next(gate.approve_plan(plan, "执行 A1", **pin), **pin)
                bound = dict(pin, local_target="synthetic")
                approved = gate.record_preview(running, "A1", preview, **bound)
                item, = approved["agent"]
                if write:
                    self.assertIn("写入期间", preparation_text(item, "zh-CN"))
                    with self.assertRaises(gate.ApprovalError):
                        gate.confirm_preview(approved, "执行 A1", preview, **bound)
                    altered = deepcopy(approved)
                    altered["agent"][0]["preparation"]["difficulty"] = "easy"
                    with self.assertRaises(gate.ApprovalError):
                        gate.confirm_preview(altered, item["confirmation_prompt"], preview, **bound)
                    confirmed = gate.confirm_preview(approved, item["confirmation_prompt"], preview, **bound)
                    self.assertIn("写入期间", preparation_text(confirmed["agent"][0], "zh-CN"))
                else:
                    self.assertNotIn("confirmation_prompt", item)
                    self.assertEqual(preparation_text(item, "zh-CN"), "")

    def test_assisted_restart_distinguishes_request_from_already_initiated(self):
        for en in (True, False):
            for code in (1641, 3010):
                data = dict(report(en), recurrence=[{"count": 2}])
                facts = {"arch": "x64", "module_matched": True, "runtime_damage": True}
                session = RepairSession(data, "vc_setup", facts=facts, use_history=False)
                self.assertNotIn("recurrence", session.report)
                pid = session.report["repair_plan"]["plan_id"]
                session.begin_assisted("Run A1" if en else "执行 A1", current_plan_id=pid)
                observed = dict(target_checked=True, official_source=True, publisher_verified=True, exit_code=code)
                done = session.finish_assisted(current_plan_id=pid, observed=observed)
                self.assertEqual(done["repair_outcome"]["state"], "reboot_pending")
                self.assertEqual(done["repair_progress"], session.progress)
                self.assertEqual(preparation_text(done["repair_plan"]["agent"][0], done["lang"]), "")
                direction = done["follow_up"]["next_step"]
                self.assertEqual(("Do not restart again" if en else "请勿重复重启") in direction, code == 1641)
                self.assertEqual(("choose when" if en else "自行决定") in direction, code == 3010)
                self.assertEqual(("initiated" if en else "已发起") in session.progress["label"], code == 1641)
