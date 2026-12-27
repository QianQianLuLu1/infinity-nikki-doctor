"""Branch decision and question selection for the adaptive triage (M4/T1).

An explicit symptom wins. Routing answers take precedence over text. In text,
distinguish the failed operation from earlier events (e.g. an update).
"""

from __future__ import annotations

import re
from typing import Any

from scripts.triage_symptom_branches import BRANCHES, branch_meta
from scripts.scene_guidance import corrected_hint, infer_scene

MAX_QUESTIONS = 2
MAX_ANSWERS = 4

_POST_UPDATE = re.compile(r"(?:更新|升级|维护|下载|安装)(?:完成|完|结束|版本)?(?:以|之)?后|更新完|after (?:the )?update", re.I)
_CRASH = re.compile(r"闪退|崩|退回了?桌面|异常退出|crash", re.I)
_PERF = re.compile(r"掉帧|跳帧|丢帧|低帧|帧数?(?:很低|低|骤降|不稳|波动)|帧率(?:很低|低|波动|不稳|下降|骤降)|"
                   r"帧时间|卡顿|顿挫|越玩越卡|卡一下|很卡|不流畅|不跟手|卡一卡|[0-9]+帧掉到|"
                   r"(?:低|掉|low\s*)fps|fps.{0,5}(?:低|drop|不稳)|stutter|frame.{0,3}(?:time|drop)", re.I)
_NEGATED = re.compile(r"(?:没(?:有)?|未|并非|不是|不会|并未|无)(?:出现|发生|再|提示|显示|遇到|过)*"
                      r"(?:闪退|崩溃?|退回了?桌面|退出|掉帧|卡顿|卡住|无响应|未响应|卡死|黑屏)|"
                      r"\b(?:no|without|never|not)\s+(?:crash\w*|stutter\w*|frame drops?)\b", re.I)
_UPDATE_FAILURE = re.compile(r"(?:更新|下载|校验|检查下载数据).{0,6}(?:失败|卡住|卡死|卡在|不动|报错|中断|出错)|无法(?:更新|下载)|(?:download|update) failed", re.I)


_NET_NEGATED = re.compile(r"(?:没(?:有)?|未|并非|不是|不会|无)(?:再|出现|发生|频繁)*(?:掉线|断线|登录失败|网络延迟|延迟高|高延迟)|"
                          r"(?:no|not|without)\s+(?:disconnect\w*|high latency|high ping)", re.I)
_DISCONNECT = re.compile(r"掉线|断线|(?:连接|网络)(?:已|被|意外)?(?:断开|中断|丢失)|断开(?:了)?连接|"
                         r"disconnect(?:ed|ions?)?|(?:lost|losing) connection|connection (?:lost|dropped)", re.I)
_LOGIN = re.compile(r"登[录陆](?:不了|失败|异常|超时|被拒|错误)|无法登[录陆]|登不(?:上|进去)|"
                    r"(?:连接|网络请求)(?:服务器)?(?:失败|超时)|sign[ -]?in fail|log[ -]?in fail|can['’]?t log in|connection timed out", re.I)
_LATENCY = re.compile(r"高延迟|丢包(?:率高|严重)?|(?:网络延迟|延迟|ping)\s*(?:值)?\s*(?:很高|太高|高|飙升|波动|突然上升|[=:：]?\s*\d+\s*(?:ms|毫秒))|"
                      r"high (?:latency|ping)|packet loss|rubber.?banding", re.I)

_LOAD_STAGE = re.compile(r"进图|传送|切换地图|切图|登录|登陆|进入?地图")
_LOAD = re.compile(r"加载|读条|loading|" + _LOAD_STAGE.pattern, re.I)
_STUCK = re.compile(r"卡(?:死|住|在|加载|读条|了)|不动|没动|不走|停在|停滞|一直|无限(?!\s*暖暖)|转圈|stuck|stall|(?:加载|读条)卡$", re.I)
_BLACK_RECOVERY = re.compile(r"黑(?:屏|了|一下).{0,12}(?:恢复|回来|正常)|black screen.{0,15}recover", re.I)
_SYSTEM_CRASH = re.compile(
    r"蓝屏|bsod|blue screen|(?:电脑|整机|系统|主机|机器|黑屏)[^，。！？,!?]{0,7}(?:重启|关机|断电)"
    r"|(?:自动|意外|突然|自己)(?:重启|断电|关机)|(?:pc|computer|windows) (?:restarted|rebooted|shut down)", re.I)
_NEGATED_STOP = re.compile(
    r"(?:没有|没|未|不会|并非|不是|无|手动|主动|我自行|no |without )"
    r"(?:(?:出现|发生|遇到|过|再|了|电脑|整机|系统|主机|机器|自动|意外|突然)){0,5}"
    r"(?:蓝屏|重启|关机|断电|bsod|blue screen|reboot|restart)", re.I)


def system_incident(hint, answers=None):
    """A system stop overrides any branch, even when the game left no log."""
    answer = (answers or {}).get("system_stop")
    if answer in ("bsod", "reboot", "power_loss"):
        return True
    if answer == "no":
        return False
    text = _NEGATED_STOP.sub("", hint or "")
    text = re.sub(r"(?:游戏|客户端|启动器)(?:自己|自行|突然|自动|意外)?重启", "", text)
    return bool(_SYSTEM_CRASH.search(text))


def after_update(hint: str | None) -> bool:
    return bool(_POST_UPDATE.search(corrected_hint(hint)))


def decide_branch(
    symptom: str | None,
    hint: str | None,
    answers: dict[str, str] | None = None,
    scenario: str | None = None,
) -> tuple[str, str, list[str]]:
    """Return `(branch, source, matched_keywords)`."""
    if symptom:
        return symptom, "explicit", []

    answer_map = answers or {}
    # The final outcome is more specific than the stage at which the symptom began.
    if answer_map.get("loading_progress") in ("unresponsive", "exit"):
        return ("app_hang" if answer_map["loading_progress"] == "unresponsive" else "crash_in_play"), "answer", []
    if answer_map.get("loading_stage") == "launcher":
        return "update_fail", "answer", []
    if answer_map.get("hang_outcome") in ("recovered", "stuck", "exit", "black"):
        return {"exit": "crash_in_play", "black": "gpu_timeout"}.get(answer_map["hang_outcome"], "app_hang"), "answer", []
    for meta in BRANCHES.values():
        for q in meta.get("questions") or []:
            value = answer_map.get(str(q.get("key")))
            if value and str(value) in (q.get("options") or {}):
                target = (q["options"][str(value)] or {}).get("branch")
                if target:
                    return str(target), "answer", []

    text = corrected_hint(hint).lower()
    if not text:
        return "unknown", "default", []

    # A completed download and an unresponsive game are different problems.
    text = re.sub(r"(?:下载|校验|更新)(?:都|很|是)?(?:正常|没问题|没有问题|成功)", "", text)
    text = re.sub(r"(?:没有|没|并非|不是)(?:出现|提示|显示)?(?:未响应|无响应|不响应|卡死|卡住)", "", text)
    text = _NEGATED.sub("", text)
    # "启动器更新失败" describes the patcher, not a launch failure.
    if _UPDATE_FAILURE.search(text) and not after_update(text):
        return "update_fail", "hint", [kw for kw in ("更新", "下载", "校验", "download", "update") if kw in text]

    if _BLACK_RECOVERY.search(text):
        return "gpu_timeout", "hint", ["黑屏后恢复"]
    # Treat a stalled load as such unless Windows reports a hang, or the game exits.
    if not _CRASH.search(text):
        if re.search(r"(?:未响应|无响应|不响应|not responding|apphang)", text):
            return "app_hang", "hint", ["无响应"]
        connection = _NET_NEGATED.sub("", text)
        for pattern, key in ((_DISCONNECT, "disconnect"), (_LOGIN, "login_fail"), (_LATENCY, "high_latency")):
            if pattern.search(connection):
                return key, "hint", [BRANCHES[key]["label"]]
        if _PERF.search(text) and not re.search(r"卡死|卡在|卡住不动|一直不动|进度不动|未响应|无响应|device.removed", text):
            return "performance", "hint", ["帧率或流畅度"]
        if _LOAD.search(text) and _STUCK.search(text):
            return "loading_stall", "hint", ["加载停滞"]
        hits = [word for word in BRANCHES["app_hang"]["keywords"] if word in text]
        if hits or re.search(r"卡住|卡了.{0,8}恢复|画面不动", text):
            return "app_hang", "hint", hits or ["卡住"]
    elif re.search("卡死|卡住|冻结|未响应|无响应", text) and not any(
        kw in text for k in ("crash_scene", "crash_rt", "launch_fail") for kw in BRANCHES[k]["keywords"]
    ):
        return "crash_in_play", "hint", ["退回桌面"]

    scene = scenario or infer_scene(hint)
    if (_CRASH.search(text) and scene in ("wardrobe", "photo", "home", "dungeon", "event", "map", "teleport", "cutscene")
            and not any(k in text for k in BRANCHES["crash_rt"]["keywords"])):
        return "crash_scene", "hint", ["特定场景"]
    # More specific triggers take precedence over generic terms such as “黑屏”.
    # Return only canonical keywords, never the user's unredacted sentence.
    for key in ("crash_rt", "crash_scene", "crash_on_exit", "gpu_timeout",
                "launch_fail", "crash_in_play", "update_fail"):
        hits = [kw for kw in BRANCHES[key]["keywords"] if kw.lower() in text]
        if not hits:
            continue
        if key in ("crash_in_play", "crash_scene", "crash_rt") and not _CRASH.search(text) and not re.search("黑屏|白屏|报错|自动退出", text):
            continue
        if key == "update_fail" and after_update(text) and _CRASH.search(text):
            break
        return key, "hint", hits
    if _CRASH.search(text) and _DISCONNECT.search(text):
        return "crash_in_play", "hint", ["掉线后退出"]
    if after_update(text) and _CRASH.search(text):
        return "crash_in_play", "hint", ["更新后"]
    if _LOAD.search(text) and _CRASH.search(text):
        return "crash_scene", "hint", ["加载时退出"]
    if _CRASH.search(text) and scenario and scenario != "unknown":
        return {"launcher": "launch_fail", "exit": "crash_on_exit", "world": "crash_in_play"}.get(
            scene, "crash_scene"), "hint", ["闪退"]
    return "unknown", "default", []


def pick_questions(branch: str, answers: dict[str, str] | None = None, hint: str | None = None) -> list[dict[str, Any]]:
    """Unanswered questions for this branch, capped at `MAX_QUESTIONS`."""
    answers = answers or {}
    meta = branch_meta(branch)
    picked: list[dict[str, Any]] = []
    for q in meta.get("questions") or []:
        key = str(q.get("key"))
        if branch == "loading_stall" and key == "loading_stage" and _LOAD_STAGE.search(corrected_hint(hint)):
            continue
        if key in answers:
            continue
        picked.append({
            "key": key,
            "text": q.get("text"),
            "options": [
                {"value": value, "label": (opt or {}).get("label")}
                for value, opt in (q.get("options") or {}).items()
            ],
        })
        if len(picked) >= MAX_QUESTIONS:
            break
    return picked


def normalize_answers(raw: str | None) -> dict[str, str]:
    """Parse `--answer k=v,k=v` into a dict. Raises ValueError on malformed input."""
    if not raw:
        return {}
    out: dict[str, str] = {}
    for chunk in str(raw).split(","):
        piece = chunk.strip()
        if not piece:
            continue
        if "=" not in piece:
            raise ValueError(f"回答格式应为 键=值，实际收到：{piece}")
        key, value = piece.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key or not value:
            raise ValueError(f"回答的键和值都不能为空：{piece}")
        if len(key) > 32 or len(value) > 64:
            raise ValueError("回答的键最长 32 字符、值最长 64 字符")
        out[key] = value
    if len(out) > MAX_ANSWERS:
        raise ValueError(f"一次最多提交 {MAX_ANSWERS} 个回答")
    return out
