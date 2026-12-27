"""Exercise the host contract in memory, with invented responses instead of live operations."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.actions_approval import (
    ApprovalError, approve_plan, confirm_preview, record_cache_result, record_preview,
    record_result, start_next, stop_plan,
)
from scripts.actions_plan import build_cache_plan, build_repair_plan
from scripts.clean_safety import CLEAN_WHITELIST
from scripts.report_redact import Redactor


def _case(*rules):
    return {
        "generated_at_utc": "2026-12-26T10:00:00Z",
        "analysis": {"status": "likely", "rule_ids": list(rules), "scope": {}},
        "crash_evidence": {"signatures": [{"rule_id": rule} for rule in rules]},
        "actions": {"items": [{"id": "install", "argv": ["untrusted"], "status": "approved"}]},
        "triage": {"branch": "launch_fail"},
        "runtime_libs": {
            "available": True, "missing_critical": [{"name": "dxgi.dll", "arch": "x64"}],
            "vc_runtime": {"x64": {"status": "not_installed"}},
        },
        "gpu": {"adapters": [{"gpu_kind": "discrete", "vendor": "nvidia", "name": "RTX 3060"}]},
        "system_policy": {"findings": [{"code": "pagefile_disabled"}, {"code": "tdr_delay_too_low"}]},
    }


def _ids(plan, side="agent"):
    return [a["id"] for a in plan[side]]


def _preview(restore=False, groups=("DirectX",)):
    data = dict(exit_code=0, dry_run=True, write_performed=False,
                game_process_check={"is_running": False, "checked": True})
    if restore:
        return dict(data, action="rollback", restore_token="RESTORE-0123456789ABCDEF",
                    can_execute=True, would_restore=3, conflict_count=2, unavailable_count=0,
                    per_target=[{"target_rel_posix": "D3DSCache"}])
    targets = [{"target_rel_posix": k, "file_count": 2, "total_bytes": 100, "status": "ok"}
               for k, meta in CLEAN_WHITELIST.items() if meta[1] in groups]
    return dict(data, action="plan", confirm_token="CLEAN-0123456789ABCDEF", scan_degraded=False,
                groups=list(groups), total_files=2 * len(targets), total_bytes=100 * len(targets),
                required_backup_space_bytes=67110000, targets=targets, local_appdata=r"C:\Users\Private")


class PlanTests(unittest.TestCase):
    def test_scope_rejects_old_flags_commands_and_unrelated_settings(self):
        report = _case("out_of_memory_explicit")
        report["crash_evidence"]["signatures"].append({"rule_id": "shader_compile_failure"})
        report["quality_budget"] = dict(budget_basis="local_budget", peak_used_mb=110, budget_mb=100, over_budget_ratio=1.1)
        original = deepcopy(report)
        plan = build_repair_plan(report)
        self.assertEqual(original, report)
        self.assertEqual(_ids(plan), ["deep_check", "diagnostics_compare"])
        self.assertEqual(_ids(plan, "manual"), ["background_apps_close", "pagefile_enable"])
        self.assertNotIn("argv", str(plan))
        self.assertNotIn("untrusted", str(plan))
        report["analysis"]["scope"]["quality_budget"] = report["quality_budget"]
        self.assertIn("quality_tier_adjust", _ids(build_repair_plan(report), "manual"))

    def test_capabilities_never_auto_elevate_or_install(self):
        case = _case("dll_not_found_or_missing_runtime")
        default = build_repair_plan(case)
        self.assertIn("sfc_scan", _ids(default, "manual"))
        self.assertIn("runtime_install", _ids(default, "manual"))
        elevated = build_repair_plan(case, capabilities={"sfc_verify": True})
        self.assertEqual(_ids(elevated), ["sfc_scan"])
        self.assertEqual(_ids(elevated, "manual"), ["runtime_install"])
        self.assertIn("sfc /verifyonly", str(elevated))
        self.assertNotIn("/scannow", str(elevated))
        self.assertEqual(build_repair_plan(case, capabilities={})["status"], "unavailable")

    def test_unknown_old_and_fatal_distinguished(self):
        case = _case("shader_compile_failure")
        case["analysis"]["status"] = "insufficient"
        self.assertEqual(_ids(build_repair_plan(case)), [])
        case["analysis"]["status"] = "historical"
        historical = build_repair_plan(case)
        self.assertEqual(_ids(historical), ["diagnostics_compare"])
        self.assertEqual(_ids(historical, "manual"), ["record_incident"])
        case["analysis"]["scope"]["fatal_hardware_error"] = True
        fatal = build_repair_plan(case)
        self.assertFalse(fatal["agent"])
        self.assertEqual(_ids(fatal, "manual"), ["system_support"])

    def test_matching_user_steps_even_without_local_install_or_runtime_evidence(self):
        for rule, expected in (
            ("pak_iostore_corruption", "launcher_repair"),
            ("login_init_failure_text", "check_service"),
            ("dll_not_found_or_missing_runtime", "identify_module"),
            ("shader_compile_failure", "prepare_cache"),
        ):
            case = _case(rule)
            case.pop("runtime_libs")
            plan = build_repair_plan(case)
            self.assertEqual(_ids(plan, "manual"), [expected])
            self.assertNotIn("runtime_install", _ids(plan, "manual"))
            if rule == "pak_iostore_corruption":
                self.assertNotIn("cache_clean", _ids(plan))
                self.assertIn("Steam", str(plan["manual"]))
            elif rule == "shader_compile_failure":
                self.assertNotIn("prepare_cache", _ids(build_repair_plan(case, exclude_ids=["cache_clean"]), "manual"))

    def test_english_and_redaction_keep_the_same_authorizable_plan(self):
        report = _case("dxgi_device_removed", "low_free_ram_pressure", "shader_compile_failure")
        report["processes"] = {"items": [{"process_name": "private.exe"}]}
        for lang in ("en", "zh-CN"):
            plan = build_repair_plan(report, lang)
            self.assertNotIn("private.exe", str(plan))
            self.assertIn("driver_install", _ids(plan, "manual"))
            self.assertTrue(plan["agent"] and plan["manual"])
            for row in plan["agent"] + plan["manual"]:
                for key in ("title", "steps", "why", "impact", "risk", "verify", "rollback"):
                    self.assertTrue(row[key])
                if lang == "en":
                    self.assertNotRegex(str(row), r"[\u4e00-\u9fff]")
            clean = Redactor().redact_data(plan)
            approved = approve_plan(clean, clean["approval_prompt"], current_plan_id=plan["plan_id"])
            self.assertTrue(all(row["status"] == "approved" for row in approved["agent"]))
            self.assertTrue(all(row["status"] == "pending" for row in approved["manual"]))

    def test_rebuild_excludes_and_renumbers(self):
        case = _case("dxgi_device_removed")
        first = build_repair_plan(case)
        second = build_repair_plan(case, exclude_ids=["deep_check", "driver_install"])
        self.assertNotEqual(first["plan_id"], second["plan_id"])
        self.assertEqual(second["agent"][0]["id"], "diagnostics_compare")
        self.assertEqual(second["agent"][0]["code"], "A1")
        self.assertEqual(_ids(second, "manual"), ["tdr_restore_default"])
        self.assertEqual(second["manual"][0]["code"], "U1")


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.plan = build_repair_plan(_case("dxgi_device_removed", "shader_compile_failure"))
        self.pin = {"current_plan_id": self.plan["plan_id"]}
        self.phrase = "执行全部 A 项"

    def test_no_transition_from_inexact_or_old_replies(self):
        for reply in ("开始执行 Agent 可执行方案", "开始执行 Agent 可执行方案 A1", "执行 A1、A1", "执行 U1", "执行 A3、U1", "执行 A1、A4", "执行 A0", "执行 A01", "不执行 A1", "执行 A1\n取消", None, "", "继续", "同意", "A1", "不要" + self.phrase, "“" + self.phrase + "”",
                      self.phrase + "？", self.phrase + "\n取消", self.phrase + " A1、U1",
                      self.phrase + " A1、A9", self.phrase + " A1、A1", self.phrase + " A0"):
            with self.subTest(reply=reply), self.assertRaises(ApprovalError):
                approve_plan(self.plan, reply, **self.pin)
        with self.assertRaises(ApprovalError):
            start_next(self.plan, **self.pin)
        with self.assertRaises(ApprovalError):
            approve_plan(self.plan, self.phrase, current_plan_id="previous")
        changed = deepcopy(self.plan)
        changed["agent"][0]["steps"].append("Do something else")
        with self.assertRaises(ApprovalError):
            approve_plan(changed, self.phrase, **self.pin)
        self.assertEqual(self.plan["status"], "pending")
        self.assertFalse(any("operation" in row for row in self.plan["agent"]))

    def test_subset_executes_once_in_display_order_and_waits_for_retest(self):
        plan = approve_plan(self.plan, "执行 A3、A1", **self.pin)
        self.assertEqual([r["status"] for r in plan["agent"]], ["approved", "skipped", "approved"])
        with self.assertRaises(ApprovalError):
            approve_plan(plan, self.phrase, **self.pin)
        fake = deepcopy(plan)
        fake["agent"][1]["status"] = "approved"
        with self.assertRaises(ApprovalError):
            start_next(fake, **self.pin)
        plan = start_next(plan, **self.pin)
        self.assertEqual(plan["agent"][0]["operation"], "deep_check")
        with self.assertRaises(ApprovalError):
            start_next(plan, **self.pin)
        with self.assertRaises(ApprovalError):
            record_result(plan, "A2", "succeeded", "wrong item", **self.pin)
        plan = record_result(plan, "A1", "succeeded", "样本 5 份", **self.pin)
        with self.assertRaises(ApprovalError):
            start_next(plan, **self.pin)
        blocked = record_result(plan, "A3", "blocked", "本次无法复测", **self.pin)
        self.assertEqual(blocked["status"], "stopped")
        self.assertEqual(blocked["agent"][2]["status"], "blocked")
        plan = start_next(plan, retest_ready=True, **self.pin)
        self.assertEqual(plan["agent"][2]["operation"], "diagnostics_compare")
        plan = record_result(plan, "A3", "succeeded", "未发现新记录", **self.pin)
        self.assertEqual(plan["status"], "completed")
        self.assertEqual(plan["agent"][1]["status"], "skipped")
        with self.assertRaises(ApprovalError):
            start_next(plan, **self.pin)

    def test_failure_and_cancellation_stop_remaining_actions(self):
        plan = start_next(approve_plan(self.plan, self.phrase, **self.pin), **self.pin)
        stopped = record_result(plan, "A1", "failed", r"失败CLEAN-9876543210ABCDEF D:\Private\test", **self.pin)
        self.assertEqual([a["status"] for a in stopped["agent"]], ["failed", "blocked", "blocked"])
        self.assertNotIn("Private", str(stopped))
        self.assertNotIn("CLEAN-", str(stopped))
        for final in (stopped, stop_plan(plan, **self.pin), stop_plan(self.plan, **self.pin)):
            self.assertEqual(final["status"], "stopped")
            with self.assertRaises(ApprovalError):
                start_next(final, **self.pin)


class CacheApprovalTests(unittest.TestCase):
    def _begin(self, restore=False):
        plan = build_cache_plan("request#1", restore=restore, groups=["DirectX"])
        self.pin = {"current_plan_id": plan["plan_id"]}
        return start_next(approve_plan(plan, plan["approval_prompt"], **self.pin), **self.pin)

    def test_cache_preview_is_not_cleanup_consent(self):
        plan = self._begin()
        preview = _preview()
        bound = dict(self.pin, local_target=r"D:\PrivateBackup")
        with self.assertRaises(ApprovalError):
            record_result(plan, "A1", "succeeded", "invented", **self.pin)
        for missing in (None, "", "   "):
            with self.assertRaises(ApprovalError):
                record_preview(plan, "A1", preview, local_target=missing, **self.pin)
        plan = record_preview(plan, "A1", preview, **bound)
        row = plan["agent"][0]
        self.assertEqual(row["status"], "waiting_confirmation")
        self.assertNotIn("operation", row)
        self.assertIn("D3DSCache", row["result"])
        self.assertIn("67110000", row["result"])
        for token in ("Private", "CLEAN-", "0123456789ABCDEF"):
            self.assertNotIn(token, json.dumps(plan))
        for reply in (plan["approval_prompt"], preview["confirm_token"], "确认恢复缓存 A1", "确认清理缓存 A2"):
            with self.assertRaises(ApprovalError):
                confirm_preview(plan, reply, preview, **bound)
        with self.assertRaises(ApprovalError):
            confirm_preview(plan, row["confirmation_prompt"], dict(preview, total_files=3), **bound)
        with self.assertRaises(ApprovalError):
            confirm_preview(plan, row["confirmation_prompt"], preview, local_target=r"D:\Changed", **self.pin)
        plan = confirm_preview(plan, row["confirmation_prompt"], preview, **bound)
        self.assertEqual(plan["agent"][0]["operation"], "cache_apply")
        with self.assertRaises(ApprovalError):
            confirm_preview(plan, row["confirmation_prompt"], preview, **bound)
        actual = {"action": "apply", "exit_code": 0, "status": "ok",
                  "backup_summary": {"status": "verified"}, "clean_result": {"deleted_file_count": 2}}
        final = record_cache_result(plan, "A1", actual, **self.pin)
        self.assertEqual(final["status"], "completed")
        self.assertNotIn("复测", final["agent"][0]["result"])
        self.assertTrue(final["agent"][0]["files_changed"])
        counted = dict(actual, clean_result={"deleted_file_count": 2, "deleted_bytes": 2097152, "skipped_missing": 1})
        result = record_cache_result(plan, "A1", counted, **self.pin)["agent"][0]["result"]
        self.assertIn("2.00 MiB", result)
        self.assertIn("跳过 1 个文件", result)
        failed = record_cache_result(plan, "A1", dict(actual, status="backup_failed", exit_code=4), **self.pin)
        self.assertEqual(failed["status"], "stopped")
        self.assertIn("未删除", failed["agent"][0]["result"])

    def test_wrong_group_and_unsafe_preview_cannot_advance(self):
        plan = self._begin()
        with self.assertRaises(ApprovalError):
            record_preview(plan, "A1", _preview(groups=["AMD"]), local_target=r"D:\PrivateBackup", **self.pin)
        for override in ({"scan_degraded": True}, {"game_process_check": {"is_running": True}},
                         {"game_process_check": {"checked": False}}):
            done = record_preview(plan, "A1", dict(_preview(), **override), **self.pin)
            self.assertEqual(done["agent"][0]["status"], "blocked")
            self.assertNotIn("confirmation_prompt", done["agent"][0])

    def test_preview_only_host_never_receives_apply(self):
        plan = build_repair_plan(_case("shader_compile_failure"), capabilities={"cache_preview": True})
        pin = {"current_plan_id": plan["plan_id"]}
        plan = start_next(approve_plan(plan, plan["approval_prompt"], **pin), **pin)
        preview = _preview(groups=["DirectX", "NVIDIA"])
        with self.assertRaises(ApprovalError):
            record_preview(plan, "A1", preview, **pin)
        preview["targets"] = [t for t in preview["targets"] if t["target_rel_posix"] in ("D3DSCache", "NVIDIA/DXCache")]
        preview.update(total_files=4, total_bytes=200)
        done = record_preview(plan, "A1", preview, **pin)
        self.assertIn("NVIDIA/DXCache", done["agent"][0]["result"])
        self.assertNotIn("GLCache", done["agent"][0]["result"])
        self.assertEqual(done["status"], "completed")
        with self.assertRaises(ApprovalError):
            confirm_preview(done, "确认清理缓存 A1", preview, **pin)

    def test_restore_has_distinct_confirmation_and_reports_conflicts(self):
        plan, preview = self._begin(restore=True), _preview(restore=True)
        bound = dict(self.pin, local_target=r"D:\PrivateBackup\manifest.json")
        with self.assertRaises(ApprovalError):
            record_preview(plan, "A1", preview, **self.pin)
        plan = record_preview(plan, "A1", preview, **bound)
        self.assertNotIn("RESTORE-", str(plan))
        self.assertNotIn("PrivateBackup", str(plan))
        with self.assertRaises(ApprovalError):
            confirm_preview(plan, "确认清理缓存 A1", preview, **bound)
        with self.assertRaises(ApprovalError):
            confirm_preview(plan, "确认恢复缓存 A1", preview, local_target=r"D:\Changed\manifest.json", **self.pin)
        plan = confirm_preview(plan, "确认恢复缓存 A1", preview, **bound)
        self.assertEqual(plan["agent"][0]["operation"], "cache_restore")
        output = dict(action="rollback", exit_code=0, status="ok", dry_run=False, restored_count=3,
                      conflict_count=2, failed_count=0, restore_token=preview["restore_token"])
        done = record_cache_result(plan, "A1", output, **self.pin)
        self.assertEqual(done["status"], "completed")
        self.assertIn("保留 2 个冲突项", done["agent"][0]["result"])
        self.assertNotIn("RESTORE-", str(done))


if __name__ == "__main__":
    unittest.main()
