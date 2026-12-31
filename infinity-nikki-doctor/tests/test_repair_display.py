"""Player, technical and text views share the same live preparation and result."""
import unittest

from scripts import actions_approval as gate
from scripts.actions_plan import build_repair_plan
from scripts.repair_session import RepairSession
from scripts.report_decision import cache_delivery
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from test_actions_approval import _case, _preview
from test_repairs import report


def views(data):
    player, technical = render_html_report(data).split('<div id="professional">')
    return player, technical, render_markdown_report(data)


class PreparationDisplayTests(unittest.TestCase):
    def test_windows_card_explains_preparation_before_approval_and_disappears_after_decline(self):
        for lang, duration, difficulty, restart in (
                ("zh-CN", "预计耗时", "难度", "重开游戏"), ("en", "Estimated time", "Difficulty", "reopen")):
            session = RepairSession.requested("verify_client", lang=lang, use_history=False,
                                              facts=dict(verify_requested=True, space_checked=True, channel="steam"))
            data = session.report
            plan = data["repair_plan"]
            player, technical, markdown = views(data)
            for text in (player, technical, markdown):
                self.assertEqual(text.count(duration), 1)
                self.assertIn(difficulty, text)
                self.assertIn(restart, text)
            for text in (player, markdown):
                self.assertLess(text.index(duration), text.index(plan["approval_prompt"]))
            self.assertEqual(player.count('class="copy-phrase"'), 1)
            self.assertNotIn('class="copy-phrase"', technical)
            self.assertNotIn("<li></li>", technical)
            session.decline(current_plan_id=plan["plan_id"])
            for text in views(session.report):
                self.assertNotIn(duration, text)
                self.assertNotIn(plan["approval_prompt"], text)

    def test_installer_restart_result_replaces_preview_in_all_views(self):
        facts = dict(arch="x64", module_matched=True, runtime_damage=True)
        for en in (False, True):
            for code in (1641, 3010):
                session = RepairSession(report(en), "vc_setup", facts=facts, use_history=False)
                plan = session.report["repair_plan"]
                session.begin_assisted(plan["approval_prompt"], current_plan_id=plan["plan_id"])
                data = session.finish_assisted(current_plan_id=plan["plan_id"], observed=dict(
                    target_checked=True, publisher_verified=True, official_source=True, exit_code=code))
                row = data["repair_plan"]["agent"][0]
                for text in views(data):
                    self.assertIn(data["follow_up"]["next_step"], text)
                    self.assertIn(row["target_summary"], text)
                    self.assertNotIn("Estimated time" if en else "预计耗时", text)
                    self.assertNotIn("You control setup and restart" if en else "安装确认与重启由你决定", text)
                    self.assertNotIn(row["impact"], text)
                    self.assertNotIn(plan["approval_prompt"], text)
                    self.assertNotIn('class="copy-phrase"', text)

    def test_cache_preparation_appears_before_each_confirmation_and_never_approves(self):
        for restore in (False, True):
            for lang, duration, preview, writing in (
                    ("zh-CN", "预计耗时", "预览无需退出", "写入期间保持"),
                    ("en", "Estimated time", "Preview while playing", "Keep the game and launcher closed")):
                data = cache_delivery("simulated", restore=restore, lang=lang)
                plan = data["repair_plan"]
                first = plan["approval_prompt"]
                player, technical, markdown = views(data)
                for text in (player, technical, markdown):
                    self.assertEqual(text.count(duration), 1)
                    self.assertIn(preview, text)
                for text in (player, markdown):
                    self.assertLess(text.index(duration), text.index(first))
                    self.assertNotIn("退出游戏和启动器。回到对话发送", text)
                pin = dict(current_plan_id=plan["plan_id"])
                running = gate.start_next(gate.approve_plan(plan, first, **pin), **pin)
                for text in views(dict(data, repair_plan=running)):
                    self.assertNotIn(first, text)
                bound = dict(pin, local_target="synthetic")
                original = _preview(restore)
                waiting = gate.record_preview(running, "A1", original, **bound)
                second = waiting["agent"][0]["confirmation_prompt"]
                player, technical, markdown = views(dict(data, repair_plan=waiting))
                for text in (player, markdown):
                    self.assertLess(text.index(writing), text.index(second))
                    self.assertLess(text.index(waiting["agent"][0]["result"]), text.index(second))
                    self.assertEqual(text.count(second), 1)
                self.assertNotIn("waiting_confirmation", markdown)
                self.assertEqual(player.count('class="copy-phrase"'), 1)
                for text in (player, technical, markdown):
                    self.assertIn(writing, text)
                    self.assertNotIn(first, text)
                    self.assertNotIn("RESTORE-", text)
                    self.assertNotIn("CLEAN-", text)
                self.assertEqual(waiting["agent"][0]["status"], "waiting_confirmation")
                confirmed = gate.confirm_preview(waiting, second, original, **bound)
                for text in views(dict(data, repair_plan=confirmed)):
                    self.assertIn(writing, text)
                    self.assertNotIn(second, text)
                    self.assertNotIn(first, text)

    def test_diagnosis_cache_step_has_an_identifiable_hint_before_bulk_approval(self):
        source = _case("shader_compile_failure")
        data = report()
        data["analysis"]["scope"] = {}
        data["repair_plan"] = build_repair_plan(source)
        plan = data["repair_plan"]
        cache = next(row for row in plan["agent"] if row["id"] == "cache_clean")
        player, technical, markdown = views(data)
        for text in (player, technical, markdown):
            self.assertEqual(text.count("预计耗时"), 1)
            self.assertIn(cache["code"], text)
            self.assertIn(cache["title"], text)
        for text in (player, markdown):
            self.assertLess(text.index("预计耗时"), text.index(plan["approval_prompt"]))
        cache.pop("preparation")
        for text in views(data):
            self.assertNotIn("预计耗时", text)

    def test_running_game_allows_a_list_but_writing_requires_a_fresh_closed_game_preview(self):
        for restore in (False, True):
            for lang, condition, retry in (
                    ("zh-CN", "以退出后的清单为准", "重新预览"),
                    ("en", "preview with the game and launcher closed", "new preview")):
                with self.subTest(restore=restore, lang=lang):
                    data = cache_delivery("simulated", restore=restore, lang=lang)
                    plan = data["repair_plan"]
                    for text in views(data):
                        self.assertIn(condition, text)
                    pin = dict(current_plan_id=plan["plan_id"])
                    active = gate.start_next(gate.approve_plan(plan, plan["approval_prompt"], **pin), **pin)
                    preview = dict(_preview(restore), game_process_check=dict(checked=True, is_running=True))
                    blocked = gate.record_preview(active, "A1", preview, **pin)
                    row, = blocked["agent"]
                    self.assertEqual(row["status"], "blocked")
                    self.assertNotIn("confirmation_prompt", row)
                    for text in views(dict(data, repair_plan=blocked)):
                        self.assertIn(retry, text)
                        self.assertNotIn(plan["approval_prompt"], text)
                        self.assertNotIn(condition, text)
