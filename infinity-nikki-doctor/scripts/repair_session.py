"""Live host API for one scoped Windows operation. No report can be resumed as a session."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from scripts import actions_approval as gate
from scripts.actions_plan import _item
from scripts.repair_actions import (ADMIN, CARDS, CHANGES, ONLINE, REASONS, REVERSIBLE, assisted_target,
                                    check_context, require)
from scripts.repair_preparation import action_preparation
from scripts.report_decision import _claim_dispatch, result_delivery
from scripts.validate import ValidationError


def _public_change(change, en):
    def t(zh, english):
        return english if en else zh

    action, before, after = change["action"], change["before"], change["after"]
    if action == "power_plan":
        from scripts.repair_local import BALANCED, PERFORMANCE, SAVER
        names = {BALANCED: t("平衡", "Balanced"), PERFORMANCE: t("高性能", "High performance"),
                 SAVER: t("节能", "Power saver")}
        desc = " → ".join(names.get(key, t("自定义计划", "Custom plan")) for key in (before, after))
        if not change["undo"]:
            desc += " · " + str(change["guard"]["minutes"]) + t(" 分钟", " minutes")
        return desc
    if action == "gpu_preference":
        from scripts.repair_local import _GPU_PREF
        labels = {None: t("未指定", "Not set"), "0": t("由系统选择", "Windows decides"),
                  "1": t("节能", "Power saving"), "2": t("高性能", "High performance")}
        def label(value):
            match = _GPU_PREF.search(value or "")
            return labels[match[1] if match else None]
        return f"{Path(change['target']).name} · {label(before)} → {label(after)}"
    if action == "graphics_reset":
        if change["undo"]:
            return t("恢复原配置，先保留新文件。" if before else "补回原配置。",
                     "Keep the new file and restore the original." if before else "Restore the missing original.")
        return t("GameUserSettings.ini · 只保留备份，让游戏重新生成。", "GameUserSettings.ini · Rename for regeneration.")
    if action == "pagefile_auto":
        entries = ", ".join(f"{e['drive']} · {e['min']}–{e['max']} MB" for e in before["entries"])
        saved = entries or t("未配置", "Not configured")
        auto = t("自动管理", "Automatic")
        return f"{saved} → {auto}" if after else f"{auto} → {saved}"
    return ("DISM · RestoreHealth" if action == "dism_repair" else "SFC · ScanNow") + t(
        " · 按 Windows 完整性检查结果修复", " · Repair after confirmed Windows integrity findings")


def _card(report, action, detail, binding, undo, *, minutes=None):
    lang = report.get("lang", "zh-CN")
    en = lang == "en"
    def t(zh, english):
        return english if en else zh
    title, impact, verify, rollback = (pair[int(en)] for pair in CARDS[action])
    why = REASONS[action][int(en)]
    if undo:
        title = t("恢复原设置", "Restore original settings")
        why = t("撤销上次改动，恢复该目标的原值。", "Undo the prior change and restore the original value for this target.")
        impact = t("将恢复本机记录中的原值。若当前值变化则停止。", "Restore the recorded value. Stop on any change.")
        if action == "pagefile_auto":
            impact += t("需要管理员权限，重启电脑后核验。", " Requires admin rights. Verify after restarting the PC.")
        verify = t("核对本次恢复的原值和实际生效状态。", "Check the restored value and effective state.")
        rollback = t("如需重新应用，重新预览并确认目标。", "To reapply, review the target in a new preview.")
    steps = [detail, impact]
    if action in ("vc_setup", "gpu_setup"):
        steps.append(t("核对官网来源、数字签名及版本。安装确认与重启由你决定。",
                       "Check the official source, publisher signature and version. You control setup and restart."))
    item = _item(action, title, why, steps, impact, verify, rollback, risk="high" if action in ADMIN else "medium",
                 kind="repair", target_summary=detail, individual=True, binding=binding, undo=undo, requires_admin=action in ADMIN,
                 may_connect=action in ONLINE, change="restore" if undo else CHANGES[action],
                 preparation=action_preparation(action, undo=undo, minutes=minutes))
    return gate.new_plan([item], [], lang, [binding, report.get("generated_at_utc")], purpose="windows_repair")


class RepairSession:
    """Keep this object private in the live host. Show only its report to the player.

    'facts' are current checks by the host, never flags supplied by a diagnosis, a webpage
    or a pasted log. The host must supply the user's new direct response to the shown card.
    """

    @classmethod
    def requested(cls, action, *, facts=None, target=None, recovery=None, lang="zh-CN", use_history=True):
        """A standalone player request for verification, settings reset or recovery. No crash scan."""
        from scripts import SKILL_VERSION
        require(lang in ("zh-CN", "en") and (action in ("graphics_reset", "verify_client") or
                (recovery is not None and action in REVERSIBLE)), "Start from a reviewed diagnosis for this action")
        en = lang == "en"
        source = {"schema_version": "repair_request.v1", "skill_version": SKILL_VERSION, "lang": lang,
                  "mode": "request", "redaction": {"applied": True},
                  "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "analysis": {"cause": "Individual request. No fault diagnosis." if en else "按需处理单项请求，未进行故障诊断。",
                               "scope": {}, "basis": [], "limitations": [], "rule_ids": []},
                  "repair_plan": gate.new_plan([], [], lang, uuid4().hex)}
        if recovery is None:
            require((facts or {}).get("reset_requested" if action == "graphics_reset" else "verify_requested") is True,
                    "Confirm the requested operation")
        return cls(source, action, facts=facts, target=target, recovery=recovery, use_history=use_history)

    def __init__(self, report, action, *, facts=None, target=None, recovery=None, minutes=10, use_history=True):
        self._use_history = use_history is True
        self._source = deepcopy(report)
        self._action, self._facts = action, deepcopy(facts) if facts is not None else {}
        self._key = uuid4().hex
        self._preview_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._phase = "preview"
        self._stages = []
        self._result = None
        self._running = None
        self._done = False
        self._restart_started = False
        self._change = None
        self.recovery_key = None
        self._en = report.get("lang") == "en"
        check_context(report, action, self._facts, restore=recovery is not None)
        if action in gate.LOCAL_REPAIRS:
            from scripts import repair_local
            self._change = repair_local.inspect(action, target=target, recovery=recovery, minutes=minutes)
            require(self._change["guard"].get("admin", True),
                    "Use an administrator-capable host for this step. No changes made.")
            detail = _public_change(self._change, self._en)
        else:
            require(target is None and recovery is None, "No local target allowed for an assisted operation")
            detail = assisted_target(report, action, self._facts, self._en)
        trial_minutes = self._change["guard"].get("minutes") if action == "power_plan" else None
        self._plan = _card(report, action, detail, self._binding(), recovery is not None, minutes=trial_minutes)
        self._id = self._plan["plan_id"]

    def _binding(self):
        return gate._digest([self._key, self._action, self._facts, self._change, self._source["repair_plan"]["plan_id"]])

    def _advance(self, phase):
        self._phase = phase
        self._stages.append(phase)

    @property
    def progress(self):
        """Safe for live status updates. No handle, credentials, percentages or new approval."""
        from scripts.diagnosis_summary import REPAIR_STATES
        labels = {"preview": ("等待单项确认", "Awaiting individual confirmation"),
                  "running": ("本次操作进行中", "Operation in progress"),
                  "rechecking": ("复核当前状态", "Recheck preconditions"),
                  "recorded": ("已保存恢复记录", "Recovery record saved"),
                  "applying": ("执行已确认的操作", "Apply approved change"),
                  "trial": ("限时对照", "Timed trial"),
                  "restoring": ("核对并恢复原值", "Check and restore"),
                  "checking": ("核对恢复记录", "Check recovery record"), **REPAIR_STATES}
        if self._restart_started:
            labels["reboot_pending"] = ("安装器已发起重启，待核验", "Installer initiated restart. Verification pending.")
        return {"phase": self._phase, "label": labels[self._phase][self._en], "confirmed": self._running is not None,
                "steps": [labels[phase][self._en] for phase in self._stages]}

    @property
    def report(self):
        """Return the current public state without replaying a consumed approval."""
        if self._result is not None:
            return deepcopy(self._result)
        data = self._preview()
        if self._phase != "preview":
            plan = data["repair_plan"]
            plan.update(status="stopped" if self._done else "running", approval_prompt="", approval_example="")
            plan["agent"][0].update(status="cancelled" if self._done else "running", result=self.progress["label"])
            if self._done:
                plan["agent"][0]["repair_state"] = "cancelled"
                data["follow_up"] = {"summary": self.progress["label"],
                                     "next_step": "No changes made." if self._en else "未执行，无需继续。"}
        return data

    def _preview(self):
        """Produce a redacted proposal. Never include the private backup handle."""
        data = deepcopy(self._source)
        data["repair_plan"] = deepcopy(self._plan)
        data["mode"] = "windows_repair"
        data["repair_progress"] = self.progress
        data.pop("write_policy", None)
        data.pop("scope_notice", None)
        data["generated_at_utc"] = self._preview_at
        # A repair proposal is not a new test. Keep the scenario without inheriting old results.
        if "test_info" in data:
            from scripts.diagnosis_summary import test_info
            prior = data["test_info"]
            data["test_info"] = test_info(scenario=prior["scenario"], game_version=prior["game_version"])
        item = self._plan["agent"][0]
        data["analysis"]["direction"] = item["title"] + " · " + item["target_summary"]
        for key in ("actions", "restart_gate", "support_bundle", "follow_up", "comparison", "repair_outcome",
                    "reminders", "checkup", "quality_advice", "recurrence"):
            data.pop(key, None)
        data["guide_cards"] = []
        return data

    def _start(self, reply, current_plan_id):
        require(not self._done and self._running is None and current_plan_id == self._id
                and self._plan["agent"][0]["binding"] == self._binding(), "Stale, changed or consumed repair")
        approved = gate.approve_plan(self._plan, reply, current_plan_id=current_plan_id)
        running = gate.start_next(approved, current_plan_id=current_plan_id)
        _claim_dispatch(current_plan_id)
        self._running = running
        self._phase = "running"

    def decline(self, *, current_plan_id):
        """Discard an unstarted offer. An explicit refusal must not leave a usable session."""
        require(not self._done and self._running is None and current_plan_id == self._id, "No pending preview")
        _claim_dispatch(self._id)
        self._done = True
        self._phase = "cancelled"

    def execute(self, reply, *, current_plan_id):
        """Perform one local action after a single explicit approval. Never run GUI actions here."""
        require(self._action in gate.LOCAL_REPAIRS, "This step needs an interactive agent")
        self._start(reply, current_plan_id)
        from scripts import repair_local
        try:
            state = repair_local.commit(self._change, self._key, self._advance)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, ValidationError, KeyboardInterrupt):
            # A write might already have occurred. Never retry or claim success after a lost result.
            state = "unverified"
        if self._action in REVERSIBLE and not self._change["undo"] and state not in ("blocked", "restored"):
            try:
                self._advance("checking")
                repair_local._load(self._key, self._action, self._change["target"])
                self.recovery_key = self._key
            except (OSError, ValueError, TypeError, RuntimeError, ValidationError):
                if state in ("verified", "restored", "reboot_pending"):
                    state = "unverified"
        return self._finish(state)

    def begin_assisted(self, reply, *, current_plan_id):
        """The host may now operate only the exact app/installer shown in this single card."""
        require(self._action in gate.ASSISTED_REPAIRS, "Use the local adapter")
        self._start(reply, current_plan_id)
        row = self._running["agent"][0]
        return {"action": self._action, "target": row["target_summary"], "plan_id": self._id, "progress": self.progress}

    def check_installer(self, file, *, current_plan_id):
        """After approval, check a single package. The host still verifies the source, model and version."""
        require(self._action in ("vc_setup", "gpu_setup") and not self._done and self._running is not None
                and current_plan_id == self._id, "No approved installation")
        from scripts.repair_local import installer_info
        publisher = "microsoft"
        if self._action == "gpu_setup":
            from scripts.triage_evidence import driver_target
            runtime = self._source["analysis"]["scope"].get("adapter_runtime_info") or {}
            _, publisher = driver_target(dict(self._source, crash_evidence={"adapter_runtime_info": runtime}))
        return installer_info(file, publisher)

    def finish_assisted(self, *, current_plan_id, observed):
        require(self._action in gate.ASSISTED_REPAIRS and not self._done and self._running is not None
                and current_plan_id == self._id and isinstance(observed, dict), "No matching interactive operation")
        state = "unverified"
        if observed.get("cancelled") is True:
            state = "cancelled"
        elif observed.get("failed") is True:
            state = "failed"
        elif observed.get("target_checked") is True:
            if self._action in ("vc_setup", "gpu_setup"):
                if observed.get("publisher_verified") is True and observed.get("official_source") is True:
                    code = observed.get("exit_code")
                    if type(code) is int and code in (3010, 1641):
                        state = "reboot_pending"
                        self._restart_started = code == 1641
                    elif (type(code) is int and code == 0 or code is None and observed.get("setup_complete") is True):
                        if observed.get("version_checked") is True:
                            state = "verified"
                    elif type(code) is int:
                        state = "failed"
            elif self._action == "verify_client" and observed.get("integrity_ok") is True:
                state = "verified"
            elif self._action == "quit_app" and observed.get("exited_normally") is True:
                state = "verified"
        return self._finish(state)

    def _finish(self, state):
        self._done = True
        self._phase = state
        summary, next_step = {
            "verified": (("操作已核验，游戏效果待复测。", "Operation verified. Game outcome pending."),
                         ("保持其他条件不变，在同一场景复测。", "Retest the same scene with other conditions unchanged.")),
            "restored": (("已核对原设置已恢复。", "Original setting restored and checked."),
                         ("记录对照结果，暂不继续修改。", "Record the comparison before making other changes.")),
            "reboot_pending": (("操作已提交，等待重启后核验。", "Pending verification after restart."),
                               ("保存工作，自行决定重启时间。重启后先复核实际状态。", "Save work and choose when to restart. Recheck effective state afterwards.")),
            "blocked": (("复核时条件已变化或无法确认，未执行。", "Preconditions changed or could not be checked. Not run."),
                        ("核对当前值和权限，若仍需操作请重新预览。", "Check the current value and permissions before previewing again.")),
            "failed": (("操作失败，已停止。", "Operation failed. Stopped."), ("核对实际状态和恢复选项。", "Check current state and recovery options.")),
            "cancelled": (("已取消。", "Cancelled."), ("先核对已完成的部分。", "Review any work already done.")),
            "unverified": (("未能核实操作结果。", "Operation outcome unverified."),
                           ("暂停后续操作，核对当前值和本机记录，不要直接重试。", "Pause. Check current state and local records before retrying.")),
        }[state]
        text, direction = summary[int(self._en)], next_step[int(self._en)]
        if self._restart_started:
            text = ("The installer initiated a PC restart. Verification is pending." if self._en else
                    "安装器已发起重启，等待核验。")
            direction = ("Do not restart again. Check the PC and verify the installed version after restart." if self._en else
                         "请勿重复重启。先确认电脑状态，重启完成后核对安装版本。")
        if self._action == "graphics_reset" and state == "verified":
            text = ("Backup verified. Check regeneration on next launch." if self._en else
                    "原配置已备份并核验，下次启动后检查是否重新生成。")
        finished = gate.record_repair_result(self._running, current_plan_id=self._id, state=state, result=text)
        result = result_delivery(self._preview(), finished, follow_up={"summary": text, "next_step": direction})
        result["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if self._source.get("prior_rounds"):
            result["prior_rounds"] = deepcopy(self._source["prior_rounds"])
        result["analysis"]["direction"] = direction
        result["repair_outcome"] = {"action": self._action, "state": state, "retest": "not_tested",
                                    "recovery_available": self.recovery_key is not None and state != "restored"}
        if self._use_history:
            from scripts.health_history import save_completed
            notice = save_completed(result)
            if notice:
                result["history_notice"] = notice
        self._result = deepcopy(result)
        return result


def interactive(session):
    """Small terminal bridge for a host that keeps a single process alive across chat messages.

    Never pipe a prepared reply, resume an old report or feed terminal text from a log.
    The terminal and any recovery ID stay on the player's machine.
    """
    import json
    import sys
    require(sys.stdin.isatty(), "Use a live terminal for the interactive preview")
    card = session.report["repair_plan"]
    print(json.dumps(card, ensure_ascii=False), flush=True)
    reply = input()
    pid = card["plan_id"]
    if reply.strip() in ("暂不执行", "取消", "Cancel", "Not now"):
        session.decline(current_plan_id=pid)
        print("Cancelled. No changes made." if session._en else "已取消，未执行。", flush=True)
        return None
    if session._action in gate.LOCAL_REPAIRS:
        result = session.execute(reply, current_plan_id=pid)
    else:
        request = session.begin_assisted(reply, current_plan_id=pid)
        print(json.dumps(request, ensure_ascii=False), flush=True)
        while True:
            observation = json.loads(input())
            if isinstance(observation, dict) and set(observation) == {"check_installer"}:
                info = session.check_installer(observation["check_installer"], current_plan_id=pid)
                print(json.dumps(info), flush=True)
                continue
            result = session.finish_assisted(current_plan_id=pid, observed=observation)
            break
    if session.recovery_key:
        print("LOCAL_RECOVERY_ID=" + session.recovery_key, file=sys.stderr, flush=True)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return result
