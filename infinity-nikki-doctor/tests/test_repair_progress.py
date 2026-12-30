"""Public repair workflow. Only synthetic targets and an isolated local history."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import health_history as history
from scripts.actions_approval import ApprovalError
from scripts.repair_session import RepairSession
from scripts.report_html_report import render_html_report
from scripts.report_markdown_report import render_markdown_report
from scripts.validate import ValidationError
from test_repairs import report, apply


class ProgressTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.now = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
        env = patch.dict(os.environ, LOCALAPPDATA=folder.name)
        env.start()
        self.addCleanup(env.stop)
        for name in ("scripts.health_history.datetime", "scripts.repair_session.datetime"):
            ctx = patch(name, wraps=datetime)
            ctx.start().now.side_effect = lambda *args: self.now
            self.addCleanup(ctx.stop)
        self.facts = dict(verify_requested=True, space_checked=True, channel="steam")

    def test_assisted_progress_distinguishes_verification_from_retest(self):
        session = RepairSession(report(), "verify_client", facts=self.facts)
        pid = session.report["repair_plan"]["plan_id"]
        self.assertEqual(session.progress["phase"], "preview")
        self.assertIn("修复进度", render_markdown_report(session.report))
        self.assertNotIn('id="retest-editor"', render_html_report(session.report))
        with self.assertRaises(ApprovalError):
            session.begin_assisted("执行全部 A 项", current_plan_id=pid)
        self.assertEqual(session.progress["phase"], "preview")
        request = session.begin_assisted("执行 A1", current_plan_id=pid)
        self.assertEqual(request["progress"]["phase"], "running")
        self.assertEqual(session.progress["phase"], "running")
        done = session.finish_assisted(current_plan_id=pid, observed=dict(target_checked=True, integrity_ok=True))
        self.assertEqual(done["repair_progress"]["phase"], "verified")
        self.assertEqual(session.progress, done["repair_progress"])
        self.assertEqual(done["repair_outcome"]["retest"], "not_tested")
        self.assertIn('id="retest-editor"', render_html_report(done))
        self.assertNotIn('class="copy-recovery"', render_html_report(done))
        for text in (render_markdown_report(done), render_html_report(done)):
            self.assertIn("修复进度", text)
            self.assertIn("尚未复测", text)
            self.assertNotIn("执行 A1", text)
        self.assertEqual(history.status()["state"], "off")

    def test_only_current_recoverable_change_can_offer_a_preview(self):
        target = self.home / "X6Game/Saved/Config/Windows/GameUserSettings.ini"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"sg.TextureQuality=2")
        with patch("scripts.repair_local._closed"):
            session = RepairSession.requested("graphics_reset", facts={"reset_requested": True}, target=target)
            result = apply(session)
            self.assertEqual(session.report["repair_plan"]["status"], "completed")
            self.assertEqual(render_html_report(result).count('class="copy-recovery"'), 1)
            for text in (render_html_report(result), render_markdown_report(result)):
                self.assertIn("只预览恢复", text)
                self.assertNotIn(session.recovery_key, text)
                self.assertNotIn("执行 A1", text)
            restore = RepairSession.requested("graphics_reset", recovery=session.recovery_key, target=target)
            restored = apply(restore)
            self.assertNotIn('class="copy-recovery"', render_html_report(restored))
            self.assertNotIn('id="retest-editor"', render_html_report(restored))
            self.assertEqual(target.read_bytes(), b"sg.TextureQuality=2")

    def test_in_progress_and_declined_cards_cannot_prompt_again(self):
        for decline in (True, False):
            session = RepairSession.requested("verify_client", facts=self.facts)
            pid = session.report["repair_plan"]["plan_id"]
            if decline:
                session.decline(current_plan_id=pid)
            else:
                session.begin_assisted("执行 A1", current_plan_id=pid)
            self.assertNotIn("执行 A1", render_markdown_report(session.report))
            self.assertNotIn('class="copy-phrase"', render_html_report(session.report))
            self.assertNotIn('id="retest-editor"', render_html_report(session.report))

    def test_private_follow_up_appears_next_use_and_feedback_is_not_verification(self):
        from scripts.update_check import review_delivery
        history.enable()
        session = RepairSession.requested("verify_client", facts=self.facts)
        pid = session.report["repair_plan"]["plan_id"]
        session.begin_assisted("执行 A1", current_plan_id=pid)
        self.assertEqual(history.status()["count"], 0)
        result = session.finish_assisted(current_plan_id=pid, observed=dict(target_checked=True, integrity_ok=True))
        view = history.show()
        self.assertEqual(view["count"], 1)
        row = view["entries"][0]
        self.assertEqual(row["kind"], "repair")
        self.assertEqual(row["repair"], {"action": "verify_client", "state": "verified", "undo": False})
        self.assertEqual(row["test"]["outcome"], "not_tested")
        self.assertNotIn(pid, json.dumps(view))
        self.assertNotIn("Steam", json.dumps(view))
        self.assertEqual(view["crash_count"], 0)
        def revisit():
            data = dict(report(), generated_at_utc=self.now.isoformat())
            data["analysis"].update(basis=[], factors=[], limitations=[])
            return review_delivery(data, history.active_entries())
        reopened = revisit()
        self.assertEqual(reopened["reminders"][0]["state"], "verified")
        self.assertIn("上次操作待跟进", render_html_report(reopened))
        key = row["reminder"]["id"]
        history.respond(key, "defer")
        self.assertFalse(revisit().get("reminders"))
        self.now += timedelta(days=7)
        self.assertEqual(revisit()["reminders"][0]["id"], key)
        history.pause()
        self.assertFalse(revisit().get("reminders"))
        with self.assertRaises(ValidationError):
            history.respond(key, "done")
        history.resume()
        history.respond(key, "recurred")
        self.assertFalse(revisit().get("reminders"))
        self.assertEqual(history.record(result), "duplicate")
        self.assertEqual(history.show()["count"], 1)
        self.assertIn("玩家反馈仍复现", render_markdown_report(history.show()))
        self.assertEqual(history.show()["entries"][0]["repair"]["state"], "verified")
        with self.assertRaises(ValidationError):
            history.respond(key, "done")

    def test_read_only_reports_cannot_grant_actions_even_with_injected_plan(self):
        from scripts.report_decision import prepare_delivery
        for mode, schema in (("health_history", "health_view.v1"), ("quality_trial", "quality_trial.v1"),
                             ("update_check", "update_check.v1")):
            for variant in (dict(mode=mode), dict(schema_version=schema)):
                with self.subTest(variant=variant), self.assertRaises(ValueError):
                    prepare_delivery(dict(report(), **variant))
                with self.assertRaises(ApprovalError):
                    RepairSession(dict(report(), **variant), "verify_client", facts=self.facts)

    def test_reboot_pending_blocks_premature_feedback_and_recovery_supersedes_reminder(self):
        from scripts.update_check import review_delivery
        history.enable()
        data = report()
        data["system_policy"] = {"findings": [{"code": "pagefile_disabled"}]}
        data["analysis"]["rule_ids"] = ["out_of_memory_explicit"]
        state = {"paging": {"auto": False, "entries": []}, "admin": True}
        def invoke(action, target, commit=None):
            from copy import deepcopy
            if not commit:
                return deepcopy(state)
            state["paging"]["auto"] = commit["after"]
            return {"state": "reboot_pending"}
        with patch("scripts.repair_local._invoke", side_effect=invoke):
            session = RepairSession(data, "pagefile_auto", facts={"space_checked": True})
            pending = apply(session)
            self.assertNotIn('id="retest-editor"', render_html_report(pending))
            first = history.show()["entries"][0]
            self.assertEqual(first["repair"]["state"], "reboot_pending")
            for reply in ("done", "recurred"):
                with self.assertRaises(ValidationError):
                    history.respond(first["reminder"]["id"], reply)
            self.now += timedelta(hours=3)
            apply(RepairSession(data, "pagefile_auto", recovery=session.recovery_key))
        entries = history.active_entries()
        self.assertNotIn(session.recovery_key, str(entries))
        self.assertEqual(entries[0]["reminder"]["status"], "superseded")
        self.assertTrue(entries[1]["repair"]["undo"])
        self.assertEqual(len(history.due_reminders(entries)), 1)
        data["analysis"]["scope"]["system_stop"] = True
        self.assertNotIn("reminders", review_delivery(data, entries))
        history.respond(entries[1]["reminder"]["id"], "dismiss")
        self.assertFalse(history.due_reminders(history.active_entries()))

    def test_suppressed_and_cancelled_sessions_cannot_trigger_future_retest(self):
        history.enable()
        for use_history, observed in ((False, dict(target_checked=True, integrity_ok=True)),
                                      (True, {"failed": True}), (True, {"cancelled": True})):
            session = RepairSession.requested("verify_client", facts=self.facts, use_history=use_history)
            pid = session.report["repair_plan"]["plan_id"]
            session.begin_assisted("执行 A1", current_plan_id=pid)
            session.finish_assisted(current_plan_id=pid, observed=observed)
        entries = history.active_entries()
        self.assertEqual([e["repair"]["state"] for e in entries], ["failed", "cancelled"])
        self.assertFalse(history.due_reminders(entries))

    def test_feedback_import_cannot_skip_required_verification(self):
        from scripts.report_decision import retest_from_summary
        from scripts.diagnosis_summary import build_summary
        previous = build_summary(report())
        test = dict(scenario="home", test_at="2026-12-23T08:00:00Z", minutes=10, runs=2, outcome="no_recurrence")
        for state in ("unverified", "reboot_pending", "blocked", "failed", "cancelled"):
            prior = dict(previous, repair={"action":"vc_setup", "state":state, "undo":False})
            with self.subTest(state=state), self.assertRaises(ValidationError):
                retest_from_summary(prior, test=test)

    def test_timed_power_trial_reports_real_phases_while_preserving_automatic_restoration(self):
        from scripts import repair_local as local
        active = {"active": local.SAVER, "plans": [local.SAVER, local.BALANCED], "ac": True}
        seen = []
        def observe(action, target, commit=None):
            if not commit:
                return dict(active)
            seen.append(session.progress["phase"])
            active["active"] = commit["after"]
            return {"state": "verified"}
        def wait(seconds):
            self.assertEqual(seconds, 60)
            seen.append(session.progress["phase"])
        with patch.object(local, "_invoke", side_effect=observe), patch.object(local.time, "sleep", side_effect=wait):
            session = RepairSession(report(), "power_plan", facts={"on_ac": True}, minutes=1)
            result = apply(session)
        self.assertEqual(seen, ["applying", "trial", "restoring"])
        self.assertEqual(active["active"], local.SAVER)
        self.assertEqual(result["repair_progress"]["phase"], "restored")
        self.assertFalse(result["repair_outcome"]["recovery_available"])
        self.assertIn("限时对照", render_markdown_report(result))
        self.assertNotIn("只预览恢复", render_markdown_report(result))
