"""Offline evidence and bounded, public status values. No network client here."""
from __future__ import annotations

from scripts.player_context import timestamp
from scripts.triage_symptom_branches import NETWORK_BRANCHES

SITES = {"cn": "infinitynikki.nuanpaper.com", "global": "infinitynikki.infoldgames.com"}


def local_network(events, region, incident_at):
    """Keep counts, not messages, SSIDs, IP addresses or account identifiers."""
    target = timestamp(incident_at)
    near = {}
    rows = events.get("network")
    allowed = {"wifi"}
    if region in SITES:
        allowed.add("dns_" + region)
    if target and isinstance(rows, list):
        for row in rows[:80]:
            if not isinstance(row, dict) or row.get("kind") not in allowed:
                continue
            at = timestamp(row.get("at"))
            if at and abs((at - target).total_seconds()) <= 600:
                kind = row["kind"]
                near[kind] = near.get(kind, 0) + 1
    return {"region": region, "near": near, "events_available": isinstance(rows, list),
            "incomplete": events.get("network_partial") is True}


def public_check(data, region):
    failed = {"region": region, "dns": "unavailable", "tcp": "skipped", "elapsed_ms": None}
    if not isinstance(data, dict) or data.get("region") != region or region not in SITES:
        return failed
    dns, tcp, ms = (data.get(k) for k in ("dns", "tcp", "elapsed_ms"))
    if dns == "ok" and tcp in ("ok", "timeout", "failed"):
        if tcp == "ok" and (type(ms) is not int or not 0 <= ms <= 10000):
            return failed
        return dict(failed, dns=dns, tcp=tcp, elapsed_ms=ms if tcp == "ok" else None)
    if dns in ("failed", "timeout", "blocked") and tcp == "skipped":
        return dict(failed, dns=dns)
    return failed


def check_text(check, en):
    result = {
        "ok": (f"官网 TCP 443 连接成功，耗时 {check['elapsed_ms']} 毫秒。",
               f"Official website TCP 443 connected in {check['elapsed_ms']} ms."),
        "failed": ("官网 TCP 443 连接失败。", "The official website TCP 443 connection failed."),
        "timeout": ("官网 TCP 443 连接超时。", "The official website TCP 443 connection timed out."),
    }.get(check["tcp"])
    if result:
        return ("Official website DNS succeeded. " if en else "官网域名解析成功。") + result[int(en)]
    return {
        "blocked": ("官网解析结果不符合公网地址要求，未连接。", "The address was outside the permitted public range. No connection made."),
        "timeout": ("官网域名解析超时，未连接。", "Official website DNS timed out. No connection made."),
        "failed": ("无法解析官网域名，未连接。", "Could not resolve the official website. No connection made."),
    }.get(check["dns"], ("官网连接检查未完成。", "Official website check unavailable."))[int(en)]


def assess_network(result, report, target, en):
    def t(zh, eng):
        return eng if en else zh

    details = report.get("network") or {}
    branch = report["triage"]["branch"]
    region = details.get("region")
    answers = report["triage"].get("answers") or {}
    label = NETWORK_BRANCHES[branch][int(en)]
    result["scope"].update(network=branch, corrected_hardware_error=False)
    result.update(cause=t(f"你遇到的是{label}，还需要核对当时的网络和服务状态。",
                          f"{label}. Check the connection and service status at the time."),
                  incident_at=target.isoformat(timespec="seconds") if target else None)
    result["direction"] = {
        "login_fail": t("先核对登录错误码和对应区服的维护公告。保留错误码即可，隐去账号和验证码。",
                        "Check the sign-in error code and maintenance notices for your region. Hide account details and sign-in codes."),
        "disconnect": t("记录掉线时间和返回的界面，核对同一时刻其他应用是否也断网。",
                        "Note the time and screen after disconnection. Check whether other apps lost access too."),
        "high_latency": t("先在同一场景记下游戏内延迟（毫秒）和帧率，分清网络波动与画面卡顿。",
                          "Compare in-game latency (ms) and FPS in the same scene to separate network lag from stutter."),
    }[branch]
    if region not in SITES:
        result["limitations"].append(t("尚未确认国服或国际服，暂不检查官网连接。", "Confirm the server region before any website check."))
    if not target:
        result["limitations"].append(t("缺少带时区的故障时间，无法对应本机事件。", "No incident time with time zone to match local events."))
    if not details.get("events_available") or details.get("incomplete"):
        result["limitations"].append(t("部分本机网络记录无法读取。", "Some local network records were unavailable."))
    near = details.get("near") or {}
    if near.get("wifi"):
        n = near["wifi"]
        result["basis"].append(t(f"前后 10 分钟内有 {n} 条无线连接断开记录，需确认当时是否使用 Wi-Fi。",
                                 f"{n} Wi-Fi disconnect events within ten minutes. Check whether Wi-Fi was in use."))
    if region in SITES and near.get("dns_" + region):
        result["basis"].append(t("同一时段有对应官网的 DNS 超时记录。", "A DNS timeout for this region's website was recorded around that time."))
    if target and not near and details.get("events_available") and not details.get("incomplete"):
        result["limitations"].append(t("已读取的记录中没有同期无线断开或对应官网解析超时，仍可能有短时波动。",
                                       "No matching Wi-Fi disconnect or website DNS timeout in the available events. Brief interruptions remain possible."))
    if answers.get("connection_scope") == "all":
        result["factors"].append(t("多个应用同时异常，优先核对本机和接入网络。", "Several apps were affected. Check the local connection first."))
    if answers.get("network_env") == "on":
        result["factors"].append(t("你确认当时使用了代理或加速器。记下所选线路，只改变一个条件再比较。",
                                   "A proxy or accelerator was in use. Note the route and compare one change at a time."))
    if details.get("check"):
        result["basis"].append(check_text(public_check(details["check"], region), en))
    result["limitations"].append(t("官网连接只能反映检查时的可达性，不能测出游戏内延迟或判定区服故障。",
                                   "Website reachability at check time cannot measure in-game latency or establish a server outage."))
    return result
