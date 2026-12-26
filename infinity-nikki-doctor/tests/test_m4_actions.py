"""M4/T11–T16: action specs, catalog, restart gate and their report wiring."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.actions_catalog import build_actions
from scripts.actions_plan import build_repair_plan
from scripts.actions_restart_gate import PENDING_REBOOT_FILENAME, build_restart_gate
from scripts.actions_spec import (
    ACTIONS_SCHEMA_VERSION,
    ActionSpecError,
    build_action_set,
    is_allowed_url,
    validate_action_spec,
)
from scripts.report_markdown_report import render_markdown_report
from scripts.report_support_bundle import build_support_bundle

FORBIDDEN_WORDS = ("换硬件", "该换电脑", "显卡太弱", "带不动", "建议更换硬件", "硬件淘汰")


def _snapshot() -> dict:
    return {
        "gpu": {"adapters": [{"vendor": "NVIDIA", "gpu_kind": "discrete",
                              "name": "NVIDIA GeForce RTX 3060", "driver_version": "560.94"}]},
        "crash_evidence": {"signatures": [{"rule_id": "shader_compile_failure"},
                                            {"rule_id": "pak_iostore_corruption"},
                                            {"rule_id": "dxgi_device_removed"}]},
        "runtime_libs": {"vc_runtime": {"x64": {"status": "not_installed"}}},
        "game_discovery": {"install_dir": "D:/Games/Nikki"},
        "game_config": {"user_engine_ini": {"exists": True, "overridden_keys": ["r.ScreenPercentage"]}},
        "system_policy": {"findings": [{"code": "pagefile_max_too_small"}, {"code": "gpu_preference_not_set"}]},
        "gpu_usage": {"contention_detected": True, "background_consumers": [{"process": "chrome.exe", "utilization": 22.5}]},
        "quality_budget": {
            "budget_basis": "local_budget", "budget_mb": 1000, "peak_used_mb": 1280,
            "over_budget_ratio": 1.28,
            "official_tier": "ultra",
            "official_tier_label": "极致档",
            "recommended_tier": "ultra",
            "recommended_tier_label": "极致档",
            "suggested_downgrade": [{"key": "sg.ShadowQuality", "label": "阴影质量", "from": "极致", "to": "高"}],
        },
        "processes": {"items": []},
    }


def _triage() -> dict:
    return {
        "branch": "crash_in_play",
        "actions_planned": ["runtime_install", "cache_clean", "launcher_repair", "driver_install", "quality_tier_adjust"],
        "evidence_flags": {"missing_runtime": True, "gpu_signature": True},
    }


class TestActionSpecValidation(unittest.TestCase):
    def _spec(self, **over):
        base = {
            "id": "runtime_install",
            "kind": "command",
            "title": "安装运行库",
            "why": "缺少运行库",
            "risk": "low",
            "requires_admin": True,
            "restart_required": False,
            "argv": ["C:/tmp/vc_redist.x64.exe", "/install", "/quiet"],
        }
        base.update(over)
        return base

    def test_accepts_minimal_command(self):
        out = validate_action_spec(self._spec())
        self.assertEqual(out["kind"], "command")
        self.assertFalse(out["auto_restart"])
        self.assertEqual(out["argv"][0], "C:/tmp/vc_redist.x64.exe")

    def test_rejects_shell_metacharacters(self):
        for bad in ("a&b", "a|b", "a;b", "a>b", "%TEMP%", "a\nb"):
            with self.subTest(bad=bad), self.assertRaises(ActionSpecError):
                validate_action_spec(self._spec(argv=["tool.exe", bad]))

    def test_rejects_shell_hosts(self):
        for head in ("cmd", "cmd.exe", "powershell.exe", "pwsh", "wscript"):
            with self.subTest(head=head), self.assertRaises(ActionSpecError):
                validate_action_spec(self._spec(argv=[head, "/c", "dir"]))

    def test_auto_restart_is_forbidden(self):
        with self.assertRaises(ActionSpecError):
            validate_action_spec(self._spec(auto_restart=True))

    def test_gui_url_must_be_https_and_allowlisted(self):
        gui = {"url": "https://www.nvidia.cn/Download/index.aspx", "steps": ["下载"], "app_hint": "驱动安装器"}
        out = validate_action_spec(self._spec(kind="gui", argv=None, gui=gui))
        self.assertEqual(out["gui"]["url"], gui["url"])
        with self.assertRaises(ActionSpecError):
            validate_action_spec(self._spec(kind="gui", argv=None, gui={"url": "http://example.com/x"}))
        with self.assertRaises(ActionSpecError):
            validate_action_spec(self._spec(kind="gui", argv=None, gui={"url": "https://mirror.example.com/x"}))

    def test_gui_can_target_an_app_without_url(self):
        gui = {"steps": ["打开启动器", "点修复"], "app_hint": "官方启动器"}
        out = validate_action_spec(self._spec(kind="gui", argv=None, gui=gui))
        self.assertIsNone(out["gui"]["url"])
        self.assertEqual(out["gui"]["app_hint"], "官方启动器")

    def test_manual_requires_reason_and_no_argv(self):
        with self.assertRaises(ActionSpecError):
            validate_action_spec(self._spec(kind="manual", argv=None))
        with self.assertRaises(ActionSpecError):
            validate_action_spec(self._spec(kind="manual", manual_reason="游戏内设置只能你来"))
        out = validate_action_spec(self._spec(
            id="quality_tier_adjust", kind="manual", argv=None,
            manual_reason="游戏内画面设置没有可脚本化接口，属于个人偏好",
        ))
        self.assertIsNone(out["argv"])

    def test_bad_kind_and_bad_id(self):
        with self.assertRaises(ActionSpecError):
            validate_action_spec(self._spec(kind="script"))
        with self.assertRaises(ActionSpecError):
            validate_action_spec(self._spec(id="Bad-ID"))

    def test_action_set_envelope(self):
        env = build_action_set([self._spec()], generated_for="crash_in_play")
        self.assertEqual(env["schema_version"], ACTIONS_SCHEMA_VERSION)
        self.assertEqual(env["execution_owner"], "executing_agent_decides")
        self.assertEqual(env["positioning"], "candidate_reference_only")
        self.assertTrue(env["skill_never_executes"])
        self.assertTrue(all(i["candidate_only"] and i["status"] == "pending_verification" for i in env["items"]))
        self.assertFalse(env["auto_restart_allowed"])
        self.assertEqual(env["count"], 1)
        with self.assertRaises(ActionSpecError):
            build_action_set([self._spec(), self._spec()])

    def test_allowlisted_url_helper(self):
        self.assertTrue(is_allowed_url("https://aka.ms/vs/17/release/vc_redist.x64.exe"))
        self.assertTrue(is_allowed_url("https://www.amd.com/zh-cn/support/download/drivers.html"))
        self.assertFalse(is_allowed_url("https://evil-aka.ms/x"))


class TestActionCatalog(unittest.TestCase):
    def setUp(self):
        self.actions = build_actions(_snapshot(), _triage())
        self.by_id = {a["id"]: a for a in self.actions["items"]}

    def test_core_actions_are_planned(self):
        for expected in ("runtime_install", "driver_install", "cache_clean", "launcher_repair",
                         "quality_tier_adjust", "background_apps_close"):
            self.assertIn(expected, self.by_id, f"缺少动作 {expected}")

    def test_executor_is_independent_of_reference_kind(self):
        snap = _snapshot()
        snap["triage"] = _triage()
        snap["crash_evidence"]["signatures"].append({"rule_id": "dll_not_found_or_missing_runtime"})
        snap["analysis"] = {
            "status": "likely",
            "rule_ids": [s["rule_id"] for s in snap["crash_evidence"]["signatures"]],
            "scope": {"quality_budget": snap["quality_budget"]},
        }
        plan = build_repair_plan(snap)
        self.assertIn("cache_clean", {item["id"] for item in plan["agent"]})
        manual = {item["id"] for item in plan["manual"]}
        self.assertTrue({"driver_install", "runtime_install", "launcher_repair", "quality_tier_adjust"} <= manual)
        self.assertTrue(all(item["manual_reason"] for item in plan["manual"]))
        self.assertTrue(manual.isdisjoint({item["id"] for item in plan["agent"]}))

    def test_driver_install_candidate_reference_no_silent_flags(self):
        driver = self.by_id["driver_install"]
        self.assertEqual(driver["kind"], "gui")
        self.assertIn("nvidia.cn", driver["gui"]["url"])
        self.assertTrue(driver["restart_required"])
        self.assertTrue(driver["candidate_only"])
        self.assertEqual(driver["positioning"], "candidate_reference_only")
        for step in driver["gui"]["steps"] + driver["verify"] + driver["rollback"]:
            for silent in ("-s", "-clean", "-noreboot", "--silent"):
                self.assertNotIn(silent, step)
            self.assertNotIn("harness", step.lower())

    def test_driver_why_uses_driver_comparison(self):
        snap = _snapshot()
        snap["gpu"]["adapters"] = [{
            "name": "NVIDIA GeForce RTX 5070", "vendor": "NVIDIA",
            "gpu_kind": "discrete", "driver_version": "32.0.15.7698",
        }]
        snap["crash_evidence"] = {
            "signatures": [{"rule_id": "dxgi_device_removed"}],
            "driver_comparison": {
                "driver_changed_since_log": True,
                "log_driver_version": "32.0.15.6624",
                "current_wmi_driver_version": "32.0.15.7698",
            }
        }
        acts = build_actions(snap, {"actions_planned": ["driver_install"], "evidence_flags": {"gpu_signature": True}})
        drv = next(i for i in acts["items"] if i["id"] == "driver_install")
        self.assertIn("32.0.15.7698", drv["why"])
        self.assertIn("32.0.15.6624", drv["why"])
        self.assertIn("日志生成后已经换过驱动", drv["why"])
        self.assertNotIn("driver_changed_since_log", drv["why"])
        self.assertIn("RTX 5070", drv["why"])

    def test_driver_skipped_on_multi_driver_recurrence(self):
        snap = _snapshot()
        snap["crash_evidence"]["crash_context_insights"] = {"rhi_summary": {"multi_driver_recurrence": True}}
        acts = build_actions(snap, {"actions_planned": ["driver_install"], "evidence_flags": {"gpu_signature": True}})
        self.assertNotIn("driver_install", {i["id"] for i in acts["items"]})

    def test_physical_discrete_gpu_preferred_over_integrated_for_vendor(self):
        snap = _snapshot()
        snap["gpu"]["adapters"] = [
            {"name": "Intel(R) UHD Graphics 770", "vendor": "Intel", "gpu_kind": "integrated", "driver_version": "31.0.101.1"},
            {"name": "NVIDIA GeForce RTX 5070", "vendor": "NVIDIA", "gpu_kind": "discrete", "driver_version": "32.0.15.7698"},
        ]
        acts = build_actions(snap, {"actions_planned": ["driver_install"], "evidence_flags": {"gpu_signature": True}})
        drv = next(i for i in acts["items"] if i["id"] == "driver_install")
        self.assertIn("nvidia.cn", drv["gui"]["url"])
        self.assertIn("RTX 5070", drv["why"])

    def test_system_policy_actions_follow_findings(self):
        self.assertIn("pagefile_enable", self.by_id)
        self.assertIn("gpu_preference_high_performance", self.by_id)
        self.assertNotIn("tdr_restore_default", self.by_id, "没有 TDR 发现时不应该建议改 TDR")

    def test_no_hardware_replacement_language(self):
        blob = str(self.actions)
        for word in FORBIDDEN_WORDS:
            self.assertNotIn(word, blob, f"动作清单出现禁用措辞：{word}")

    def test_every_action_has_verify_or_manual_reason(self):
        for action in self.actions["items"]:
            self.assertTrue(action["verify"] or action["manual_reason"], f"{action['id']} 缺少验证方式")

    def test_no_restart_is_automatic(self):
        for action in self.actions["items"]:
            self.assertFalse(action["auto_restart"])
        self.assertFalse(self.actions["auto_restart_allowed"])

    def test_unknown_branch_does_not_force_irrelevant_actions(self):
        acts = build_actions({}, None)
        self.assertEqual(acts["count"], 0)
        self.assertEqual(acts["items"], [])
        self.assertEqual(acts["execution_owner"], "executing_agent_decides")
        self.assertEqual(acts["positioning"], "candidate_reference_only")
        self.assertIn("不强行", acts["note"])

    def test_no_triage_snapshot_derived_candidates(self):
        snap = {
            "quality_budget": {
                "official_tier_label": "极致档",
                "budget_basis": "local_budget", "budget_mb": 1000, "peak_used_mb": 1280,
                "over_budget_ratio": 1.28,
                "candidate_stability_options": [{"label": "纹理", "to": "高", "note": "试验"}],
            },
            "gpu_usage": {
                "contention_detected": True,
                "background_consumers": [{"process": "some_overlay.exe"}],
            },
            "crash_evidence": {"signatures": [{"category": "gpu_crash", "rule_id": "dxgi_device_removed"}]},
        }
        acts = build_actions(snap, None)
        ids = [a["id"] for a in acts["items"]]
        self.assertIn("quality_tier_adjust", ids)
        self.assertIn("background_apps_close", ids)
        qt = next(a for a in acts["items"] if a["id"] == "quality_tier_adjust")
        self.assertTrue(any("极致档" in n for n in qt["notes"]))
        for a in acts["items"]:
            self.assertTrue(a["candidate_only"])
            self.assertEqual(a["status"], "pending_verification")
            self.assertEqual(a["positioning"], "candidate_reference_only")
        # 不推导多驱动重装载荷：无多驱动复现时也不从 tier 推断必须重装驱动
        self.assertNotIn("driver_install", ids)


class TestRestartGate(unittest.TestCase):
    def test_gate_blocks_auto_restart(self):
        actions = build_actions(_snapshot(), _triage())["items"]
        gate = build_restart_gate(actions)
        self.assertTrue(gate["restart_required"])
        self.assertFalse(gate["auto_restart_allowed"])
        self.assertIn("driver_install", gate["action_ids"])
        payload = gate["pending_reboot_payload"]
        self.assertEqual(payload["file"], PENDING_REBOOT_FILENAME)
        self.assertFalse(payload["auto_restart"])
        self.assertTrue(payload["user_decision_required"])

    def test_installer_exit_code_triggers_pending(self):
        gate = build_restart_gate([], exit_code=3010)
        self.assertTrue(gate["restart_required"])
        self.assertEqual(gate["pending_reboot_payload"]["installer_exit_code"], 3010)
        self.assertTrue(build_restart_gate([], exit_code=0)["restart_required"] is False)

    def test_clean_run_has_no_gate(self):
        gate = build_restart_gate([{"id": "cache_clean", "restart_required": False}])
        self.assertFalse(gate["restart_required"])
        self.assertIsNone(gate["pending_reboot_payload"])
        self.assertEqual(gate["gate_message"], "")


class TestActionReportWiring(unittest.TestCase):
    def test_markdown_section_lists_owner_and_gate(self):
        actions = build_actions(_snapshot(), _triage())
        gate = build_restart_gate(actions["items"])
        report = {
            "schema_version": "m2.v1",
            "skill_version": "0.4.1",
            "actions": actions,
            "restart_gate": gate,
            "probes": [],
            "write_policy": {},
        }
        md = render_markdown_report(report, links=None, lang="zh-CN")
        self.assertIn("其他可参考的处理方法", md)
        self.assertIn("命令参考", md)
        self.assertIn("需用户决策", md)
        self.assertIn("显卡对应的配置档位为极致档", md)
        self.assertIn("pending_reboot.json", md)
        for forbidden in ("我直接执行", "只有你能做的", "我在界面上替你操作", "换硬件", "推荐档"):
            self.assertNotIn(forbidden, md)
        # The optional-advice section stays just before the probe audit table.
        self.assertLess(md.index("其他可参考的处理方法"), md.index("探针执行审计表"))

    def test_markdown_skips_section_without_actions(self):
        md = render_markdown_report({"schema_version": "m2.v1", "probes": [], "write_policy": {}}, links=None, lang="zh-CN")
        self.assertNotIn("其他可参考的处理方法", md)


class TestSupportBundle(unittest.TestCase):
    def _report(self) -> dict:
        return {
            "schema_version": "m2.v1",
            "game_discovery": {"install_dir": "D:/Games/Nikki", "x6game_dir": "D:/Games/Nikki/X6Game"},
            "system": {"os_caption": "Windows 11", "os_build": "26100", "total_ram_gb": 16},
            "gpu": {"adapters": [{"name": "RTX 3060", "driver_version": "560.94"}]},
            "triage": {"branch_label": "游玩中随机闪退"},
            "crash_classification": {"leading_dimension": "gpu_crash"},
            "redaction": {"applied": True},
            "top_reasons": [{"rule_id": "dxgi_device_removed"}],
            "crash_evidence": {"dumps_present": True, "signatures": [{"rule_id": "dxgi_device_removed"}]},
        }

    def test_ticket_has_title_body_and_attachments(self):
        bundle = build_support_bundle(self._report())
        self.assertEqual(bundle["packaging_owner"], "agent_draft_user_confirm")
        self.assertTrue(bundle["skill_performs_no_write"])
        self.assertIn("DXGI_ERROR_DEVICE_REMOVED", bundle["ticket_title"])
        self.assertIn("RTX 3060", bundle["ticket_body"])
        labels = [a["label"] for a in bundle["attachments"]]
        self.assertTrue(any("诊断报告" in l for l in labels))
        self.assertTrue(any(".dmp" in l for l in labels))
        self.assertTrue(bundle["privacy_notes"])

    def test_no_hardware_verdict_language(self):
        blob = str(build_support_bundle(self._report()))
        for word in FORBIDDEN_WORDS:
            self.assertNotIn(word, blob)


if __name__ == "__main__":
    unittest.main()
