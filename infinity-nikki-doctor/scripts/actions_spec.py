"""Action specification schema, catalog and validator (M4/T11 — candidate reference only).

This Skill does not "fix" anything by itself and does not pre-assign execution to an agent.
It emits *candidate reference* descriptions that the executing AI Agent and the user may
adopt, adapt, reject or supplement:

    kind: "command"  -> reference argv list (never run by this Skill; never via shell)
    kind: "gui"      -> reference URL / settings URI / UI steps for user or Agent guidance
    kind: "manual"   -> item requiring user decision / on-site physical confirmation

Rules enforced by `validate_action_spec`:
- `kind` is one of the three above; ids and titles are bounded;
- commands are argv lists of plain strings, no shell metacharacters, no `cmd /c`, no `powershell -e`;
- downloads may only point at allowlisted vendor/Microsoft/official domains;
- nothing may set `auto_restart: true` (restart always needs explicit human consent);
- `manual` actions must explain why they require on-site/user decision;
- every item is marked `candidate_only=True`, `status="pending_verification"`,
  `positioning="candidate_reference_only"`, `user_confirmation_required=True`.

Pure module: no I/O, no subprocess.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

ACTIONS_SCHEMA_VERSION = "m4.actions.v1"

KIND_COMMAND = "command"
KIND_GUI = "gui"
KIND_MANUAL = "manual"
ALLOWED_KINDS = (KIND_COMMAND, KIND_GUI, KIND_MANUAL)

RISK_LEVELS = ("low", "medium", "high")

# Only these hosts may appear in a download/open URL. Mirrors the approved P3 allowlist.
ALLOWED_DOMAINS = (
    "nvidia.cn", "nvidia.com", "amd.com", "intel.cn", "intel.com",
    "download.microsoft.com", "catalog.update.microsoft.com", "aka.ms",
    "infinitynikki.nuanpaper.com", "infoldgames.com", "steamstatic.com",
    "learn.microsoft.com", "support.microsoft.com",
)

_SHELL_META = re.compile(r"[|&;<>`$%^(){}\[\]\r\n]")
_FORBIDDEN_ARGV_HEADS = ("cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe", "wscript", "cscript", "mshta")
_ID_RE = re.compile(r"^[a-z][a-z0-9_]{2,48}$")
_URL_RE = re.compile(r"^https?://([^/\s:]+)", re.IGNORECASE)


class ActionSpecError(ValueError):
    """Raised when an action spec is malformed or violates a red line."""


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise ActionSpecError(message)


def url_domain(url: str) -> str | None:
    match = _URL_RE.match(str(url or "").strip())
    return match.group(1).lower() if match else None


def is_allowed_url(url: str) -> bool:
    domain = url_domain(url)
    if not domain:
        return False
    return any(domain == d or domain.endswith("." + d) for d in ALLOWED_DOMAINS)


def _validate_argv(argv: Any, label: str) -> list[str]:
    _require(isinstance(argv, list) and bool(argv), f"{label} 必须是非空 argv 列表（不允许 shell 字符串）")
    out: list[str] = []
    for part in argv:
        _require(isinstance(part, str) and part.strip(), f"{label} 的参数必须是非空字符串")
        _require(not _SHELL_META.search(part), f"{label} 的参数不能包含 shell 元字符：{part!r}")
        out.append(part)
    head = out[0].lower()
    base = head.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    _require(base not in _FORBIDDEN_ARGV_HEADS, f"{label} 不允许通过 shell/脚本宿主间接执行：{out[0]}")
    return out


def validate_action_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Return the normalized spec or raise `ActionSpecError`."""
    _require(isinstance(spec, dict), "动作规格必须是对象")
    action_id = str(spec.get("id") or "").strip()
    _require(bool(_ID_RE.match(action_id)), f"动作 id 不合法：{action_id!r}（小写字母开头，可含数字下划线）")
    kind = str(spec.get("kind") or "").strip()
    _require(kind in ALLOWED_KINDS, f"{action_id} 的 kind 必须是 {'/'.join(ALLOWED_KINDS)}")
    title = str(spec.get("title") or "").strip()
    _require(0 < len(title) <= 80, f"{action_id} 的 title 长度必须在 1-80 之间")
    _require(bool(spec.get("why")), f"{action_id} 必须说明为什么建议做（why）")

    risk = str(spec.get("risk") or "low")
    _require(risk in RISK_LEVELS, f"{action_id} 的 risk 必须是 {'/'.join(RISK_LEVELS)}")
    _require(isinstance(spec.get("requires_admin"), bool), f"{action_id} 必须显式声明 requires_admin")
    _require(isinstance(spec.get("restart_required"), bool), f"{action_id} 必须显式声明 restart_required")
    _require(spec.get("auto_restart") is not True, f"{action_id} 不允许自动重启（必须由用户确认）")

    out = {
        "id": action_id,
        "kind": kind,
        "title": title,
        "why": str(spec["why"]),
        "risk": risk,
        "requires_admin": bool(spec["requires_admin"]),
        "restart_required": bool(spec["restart_required"]),
        "auto_restart": False,
        "dry_run": spec.get("dry_run"),
        "argv": None,
        "gui": None,
        "manual_reason": None,
        "verify": list(spec.get("verify") or []),
        "rollback": list(spec.get("rollback") or []),
        "evidence_links": list(spec.get("evidence_links") or []),
        "notes": list(spec.get("notes") or []),
        "candidate_only": True,
        "status": "pending_verification",
        "positioning": "candidate_reference_only",
        "user_confirmation_required": True,
    }

    if kind == KIND_COMMAND:
        out["argv"] = _validate_argv(spec.get("argv"), f"{action_id}.argv")
        if spec.get("dry_run") is not None:
            _require(isinstance(spec.get("dry_run"), list), f"{action_id}.dry_run 必须是 argv 列表")
            out["dry_run"] = _validate_argv(spec.get("dry_run"), f"{action_id}.dry_run")
    elif kind == KIND_GUI:
        gui = spec.get("gui") if isinstance(spec.get("gui"), dict) else {}
        url = str(gui.get("url") or "").strip()
        uri = str(gui.get("uri") or "").strip()
        steps = [str(s) for s in (gui.get("steps") or []) if str(s).strip()]
        app_hint = str(gui.get("app_hint") or "").strip()
        # A GUI action either opens something (url / system uri) or drives an app the harness
        # already has open (launcher, Task Manager) — the latter needs steps + app_hint instead.
        _require(
            bool(url or uri or (steps and app_hint)),
            f"{action_id}.gui 必须提供 url / 系统 uri，或 steps + app_hint",
        )
        if url:
            _require(is_allowed_url(url), f"{action_id} 的下载/打开地址不在白名单域名内：{url}")
            _require(url.lower().startswith("https://"), f"{action_id} 的地址必须是 https")
        if uri:
            _require(uri.startswith(("ms-settings:", "ms-windows-store:", "steam:")), f"{action_id} 的系统 uri 不合法：{uri}")
        out["gui"] = {
            "url": url or None,
            "uri": uri or None,
            "steps": steps,
            "app_hint": app_hint or None,
        }
    else:
        reason = str(spec.get("manual_reason") or "").strip()
        _require(len(reason) >= 6, f"{action_id} 属于人工步骤，必须说明为什么不能自动化（manual_reason）")
        out["manual_reason"] = reason
        _require(not spec.get("argv"), f"{action_id} 是人工步骤，不应带 argv")

    for link in out["evidence_links"]:
        if str(link).startswith("http"):
            _require(is_allowed_url(str(link)), f"{action_id} 的证据链接不在白名单域名内：{link}")
    return out


def build_action_set(items: Iterable[dict[str, Any]], generated_for: str = "") -> dict[str, Any]:
    """Validate a batch of specs and wrap them in an execution envelope."""
    normalized = [validate_action_spec(item) for item in items]
    ids = [a["id"] for a in normalized]
    _require(len(ids) == len(set(ids)), "动作 id 不能重复")
    restart_ids = [a["id"] for a in normalized if a["restart_required"]]
    return {
        "schema_version": ACTIONS_SCHEMA_VERSION,
        "generated_for": generated_for or None,
        "execution_owner": "executing_agent_decides",
        "positioning": "candidate_reference_only",
        "skill_never_executes": True,
        "auto_restart_allowed": False,
        "count": len(normalized),
        "restart_required_actions": restart_ids,
        "items": normalized,
    }