"""CLI entry point for M1 safe general shader-cache cleaning (plan / apply / verify / rollback).

Exit codes:
  0 = success (clean done, idempotent noop, dry-run preview, or fully verified restore)
  2 = parameter / path / space / game-running / token / manifest validation failure (stdout empty, zero write)
  4 = execution-phase identified safety abort, auto-rollback triggered/completed, or partial incomplete restore/clean
  3 = unexpected internal code exception (after best-effort rollback if in deletion phase)

stdout NEVER prints unredacted private paths or real backup_root / manifest.json absolute paths;
real backup_root and manifest.json paths are printed to stderr ONLY with a "do not share" label.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(_SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(_SKILL_ROOT))

from scripts import SKILL_VERSION
from scripts import clean_backup as backup, clean_cleaner as cleaner, clean_report_clean as report_clean, clean_restore as restore, clean_safety as safety
from scripts.collect_storage_path import discover_game_path
from scripts.collect_win_cim import collect_raw_cim
from scripts.report_redact import Redactor
from scripts.report_writer import write_report_file
from scripts.validate import (
    DEFAULT_CLEAN_GROUPS,
    ValidationError,
    validate_backup_base_path,
    validate_format_and_redact,
    validate_game_path,
    validate_manifest_file_path,
    validate_output_target,
)

SCHEMA_VERSION = "m1.clean.v1"


def _load_links() -> dict:
    try:
        p = _SKILL_ROOT / "assets" / "official_links.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def build_parser() -> argparse.ArgumentParser:
    """Build argparse parser with required subcommands plan / apply / verify / rollback."""
    parser = argparse.ArgumentParser(
        prog="clean_cache.py",
        description=f"Nikki Doctor · 暖暖诊所 v{SKILL_VERSION}｜《无限暖暖》通用着色器缓存管理。先预览，确认并校验备份后才清理。恢复时只补回缺失文件。",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--game-path", default=None, help="游戏安装目录（仅用于禁写根与报告上下文，绝不写入）")
    common.add_argument("--format", choices=["markdown", "json"], default="markdown", help="stdout 输出格式（默认 markdown）")
    common.add_argument("--output", default=None, help="额外导出一份脱敏 Markdown 文件路径（不自动建父目录）")
    common.add_argument("--force", action="store_true", help="允许覆盖已存在的 --output Markdown 文件（不影响 manifest 排他写入）")
    common.add_argument("--no-redact", action="store_true", help="仅允许配合 --format json 且无 --output 的本机终端查看模式")
    scope = common.add_mutually_exclusive_group()
    scope.add_argument("--targets", help="选择确切的白名单目录编号，逗号分隔，例如 DirectX:D3DSCache,NVIDIA:DXCache")
    scope.add_argument(
        "--groups",
        default=None,
        help=f"要处理的缓存分组（逗号分隔，大小写不敏感），可选：{', '.join(DEFAULT_CLEAN_GROUPS)}",
    )

    p_plan = sub.add_parser("plan", parents=[common], help="只读扫描白名单缓存并输出 Dry-Run 计划与 CLEAN- 令牌（默认推荐）")

    p_apply = sub.add_parser("apply", parents=[common], help="在令牌匹配、游戏未运行、备份 SHA-256 校验通过后执行清理")
    p_apply.add_argument("--backup-dir", default=None, help="已存在的备份父目录（必填，不在游戏安装目录、Steam steamapps、缓存/Windows 目录或 %LOCALAPPDATA% 根内）")
    p_apply.add_argument("--confirm-token", default=None, help="最近一次 plan 输出的 CLEAN- 令牌（必填）")

    p_rb = sub.add_parser("rollback", parents=[common], help="按 manifest.json 纯增量恢复（不带 --confirm-token 时仅预览）")
    p_rb.add_argument("--manifest", default=None, help="名为 manifest.json 的备份清单路径（必填）")
    p_rb.add_argument("--confirm-token", default=None, help="预览输出的 RESTORE- 令牌（不提供则只做 Dry-Run 预览）")
    p_verify = sub.add_parser("verify", help="只检查现有备份，不生成恢复令牌或写入文件")
    p_verify.add_argument("--manifest", required=True, help="已验证备份内的 manifest.json")
    p_verify.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p_verify.set_defaults(output=None, force=False, no_redact=False)
    for _p in (p_plan, p_apply, p_rb, p_verify):
        _p.set_defaults(_is_clean_subparser=True)
    return parser


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_manifest_json(manifest_path: Path) -> dict:
    def unique_fields(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate manifest field")
        return dict(pairs)

    try:
        raw = manifest_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValidationError("--manifest 文件读取失败（需为 UTF-8 JSON 普通文件）") from exc
    try:
        data = json.loads(raw, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError) as exc:
        raise ValidationError("--manifest 文件不是合法的 JSON 文本") from exc
    if not isinstance(data, dict):
        raise ValidationError("--manifest 顶层不是 JSON 对象")
    return data


def _collect_context(args: argparse.Namespace, *, processes_only=False) -> dict[str, Any]:
    if processes_only:
        check = collect_raw_cim(timeout=10.0, processes_only=True)
        blocks = check.get("blocks") if check.get("ok") else None
        return {"game_proc": safety.check_game_not_running(blocks)}

    local_appdata = os.environ.get("LOCALAPPDATA") or ""
    if not local_appdata.strip():
        raise ValidationError("环境变量 LOCALAPPDATA 为空，无法确定通用缓存白名单根目录")
    if args.targets is not None:
        targets, groups = safety.selected_targets(args.targets)
    else:
        targets = None
        groups = safety.normalize_groups(args.groups if args.groups is not None else DEFAULT_CLEAN_GROUPS)

    explicit_game = None
    if args.game_path:
        explicit_game = str(validate_game_path(args.game_path))

    cim_res = collect_raw_cim(timeout=20.0)
    blocks = cim_res.get("blocks") if cim_res.get("ok") and isinstance(cim_res.get("blocks"), dict) else {}
    has_proc_block = isinstance(blocks, dict) and "processes" in blocks

    game_proc = safety.check_game_not_running(blocks if has_proc_block else None)
    discovery = discover_game_path(explicit_path=explicit_game, raw_blocks=blocks, local_appdata=local_appdata)

    return {
        "local_appdata": local_appdata,
        "groups": groups,
        "selected_targets": targets,
        "explicit_game": explicit_game,
        "cim_ok": bool(cim_res.get("ok")),
        "has_proc_block": has_proc_block,
        "game_proc": game_proc,
        "game_root": discovery.get("install_dir"),
        "steam_libraries": discovery.get("steam_libraries") or [],
        "x6game_dir": discovery.get("x6game_dir"),
    }


def _validate_output_if_given(args: argparse.Namespace, ctx: dict[str, Any]) -> Path | None:
    if not args.output:
        return None
    return validate_output_target(
        args.output,
        game_root=ctx.get("game_root"),
        steam_libraries=ctx.get("steam_libraries"),
        force=args.force,
        no_redact=False,
        local_appdata=ctx.get("local_appdata"),
    )


def _emit_result(
    args: argparse.Namespace,
    result_unredacted: dict[str, Any],
    ctx: dict[str, Any],
    exit_code: int,
    stderr_notes: list[str] | None = None,
) -> int:
    links = _load_links()
    out_obj = dict(result_unredacted)
    out_obj["exit_code"] = exit_code

    if args.no_redact:
        # validate_format_and_redact already guaranteed format==json and output is None.
        out_obj["redaction"] = {"applied": False, "policy": "显式 --no-redact，仅限本机终端 JSON 输出"}
        text = json.dumps(out_obj, ensure_ascii=False, indent=2)
    else:
        redactor = Redactor(
            game_root=ctx.get("game_root"),
            steam_libraries=ctx.get("steam_libraries"),
            local_appdata=ctx.get("local_appdata") or "",
        )
        out_obj = redactor.redact_data(out_obj)
        out_obj["redaction"] = {"applied": True, "policy": "默认脱敏（路径、用户名、ID 均已掩码）"}
        if args.format == "json":
            text = json.dumps(out_obj, ensure_ascii=False, indent=2)
        else:
            text = report_clean.render_clean_markdown(out_obj, links)

    if args.output:
        validated_target = _validate_output_if_given(args, ctx)
        # Exported file is always redacted Markdown regardless of stdout --format.
        redactor_md = Redactor(
            game_root=ctx.get("game_root"),
            steam_libraries=ctx.get("steam_libraries"),
            local_appdata=ctx.get("local_appdata") or "",
        )
        md_obj = redactor_md.redact_data(dict(result_unredacted))
        md_obj["exit_code"] = exit_code
        md_obj["redaction"] = {"applied": True, "policy": "默认脱敏"}
        md_text = report_clean.render_clean_markdown(md_obj, links)
        write_report_file(
            validated_target,
            md_text,
            force=args.force,
            game_root=ctx.get("game_root"),
            steam_libraries=ctx.get("steam_libraries"),
            local_appdata=ctx.get("local_appdata"),
        )
        print(f"已导出脱敏 Markdown 结果：{validated_target}", file=sys.stderr)

    if stderr_notes:
        for note in stderr_notes:
            print(note, file=sys.stderr)

    sys.stdout.write(text)
    if not text.endswith("\n"):
        sys.stdout.write("\n")
    sys.stdout.flush()
    return exit_code


def _cmd_plan(args: argparse.Namespace) -> int:
    ctx = _collect_context(args)
    _validate_output_if_given(args, ctx)

    scan = safety.scan_clean_candidates(ctx["local_appdata"], ctx["groups"], targets=ctx.get("selected_targets"))
    result = {
        "schema_version": SCHEMA_VERSION,
        "skill_version": SKILL_VERSION,
        "action": "plan",
        "generated_at_utc": _now_iso(),
        "dry_run": True,
        "write_performed": False,
        "local_appdata": scan["local_appdata"],
        "groups": scan["groups"],
        "selected_targets": ctx.get("selected_targets"),
        "targets": scan["targets"],
        "total_files": scan["total_files"],
        "total_bytes": scan["total_bytes"],
        "total_mb": scan["total_mb"],
        "total_gb": scan["total_gb"],
        "required_backup_space_bytes": scan["required_backup_space_bytes"],
        "skipped_links_total": scan["skipped_links_total"],
        "skipped_protected_total": scan["skipped_protected_total"],
        "scan_degraded": scan["scan_degraded"],
        "confirm_token": scan["confirm_token"],
        "game_process_check": ctx["game_proc"],
        "notes": [
            "只读预览不修改缓存或创建备份。显式指定 --output 时另存脱敏 Markdown 报告。",
            "Steam steamapps 下的 shadercache 不在清理白名单内，本工具永不清理。",
        ],
    }
    return _emit_result(args, result, ctx, 0)


def _check_saved_backup(result: dict, local: str) -> None:
    """Use the same path, parser and integrity checks as a later rollback, before any deletion."""
    root = Path(result["backup_root"])
    path = validate_manifest_file_path(str(root / "manifest.json"))
    saved = _read_manifest_json(path)
    if path.parent != root or saved != result["manifest"]:
        raise ValidationError("落盘清单与刚生成的备份记录不一致")
    for target in restore.validate_manifest(saved, local, root):
        for item in target["files"]:
            issue = restore.backup_issue(root, root / target["target_rel_posix"] / item["relpath"], item)
            if issue:
                raise ValidationError(issue)


def _cmd_apply(args: argparse.Namespace) -> int:
    if not args.backup_dir or not str(args.backup_dir).strip():
        raise ValidationError("apply 子命令必须显式指定 --backup-dir（已存在的安全备份父目录）")
    if not args.confirm_token or not str(args.confirm_token).strip():
        raise ValidationError("apply 子命令必须显式指定 --confirm-token（最近一次 plan 输出的 CLEAN- 令牌）")
    token_in = str(args.confirm_token).strip()
    if not token_in.startswith("CLEAN-"):
        raise ValidationError("apply 的 --confirm-token 必须是以 CLEAN- 开头的预览令牌")

    # 1. Static path validation of --backup-dir before any game discovery or cache scan.
    local_appdata = os.environ.get("LOCALAPPDATA") or ""
    validate_backup_base_path(args.backup_dir, local_appdata=local_appdata or None)

    # 2. Collect CIM & verify process precheck is available (fail closed on apply).
    ctx = _collect_context(args)
    _validate_output_if_given(args, ctx)

    if not ctx["has_proc_block"] or not ctx["game_proc"]["checked"]:
        raise ValidationError("无法确认游戏进程是否在运行（CIM 进程查询失败或超时）；按安全失败关闭原则拒绝执行 apply。")

    # 3. Full static backup-dir validation including game_root and steam_libraries (zero space requirement here).
    validate_backup_base_path(
        args.backup_dir,
        game_root=ctx.get("game_root"),
        steam_libraries=ctx.get("steam_libraries"),
        local_appdata=ctx.get("local_appdata"),
    )

    # 4. Re-scan live cache state and compare stateless token BEFORE any write.
    scan = safety.scan_clean_candidates(ctx["local_appdata"], ctx["groups"], targets=ctx.get("selected_targets"))
    live_token = scan["confirm_token"]
    if token_in != live_token:
        raise ValidationError(
            f"--confirm-token 与当前实时缓存状态不匹配（缓存文件数/体积/状态在预览后已变化）。"
            f"请先重新运行 clean_cache.py plan 查看最新计划。当前状态对应的预期令牌：{live_token}"
        )

    if scan["scan_degraded"] or any(t["status"] not in ("ok", "not_found") for t in scan["targets"]):
        raise ValidationError("本次目录扫描不完整，请缩小范围并重新预览")

    # 5. Game running precheck (still zero write if triggered).
    gc = ctx["game_proc"]
    if gc.get("is_running") is True:
        names = "、".join(gc.get("matched_process_names") or [])
        raise ValidationError(f"检测到游戏/官方启动器进程正在运行（{names}），拒绝清理。请先手动退出后重新运行 plan 与 apply。")

    # 5b. Idempotent noop when zero files to clean: return exit 0, create NO backup dir, write NOTHING.
    if scan["total_files"] == 0:
        result = {
            "schema_version": SCHEMA_VERSION,
            "skill_version": SKILL_VERSION,
            "action": "apply",
            "status": "noop",
            "generated_at_utc": _now_iso(),
            "reason": "预检通过，所选分组中没有待清理文件。未修改缓存或创建备份。",
            "backup_created": False,
            "manifest_created": False,
            "game_process_check": gc,
            "targets": scan["targets"],
            "total_files": 0,
            "total_bytes": 0,
            "clean_result": None,
        }
        return _emit_result(args, result, ctx, 0)

    # 6. Space check via shutil.disk_usage (raises ValidationError -> exit 2, zero write).
    backup_base = safety.validate_backup_target_dir(
        args.backup_dir,
        game_root=ctx.get("game_root"),
        steam_libraries=ctx.get("steam_libraries"),
        local_appdata=ctx.get("local_appdata"),
        required_bytes=scan["total_bytes"],
    )

    # 7. Verified backup. On ANY failure, cleaner is NEVER called.
    bres = backup.create_verified_backup(scan["targets"], backup_base, ctx["groups"], local_appdata=ctx["local_appdata"])
    stderr_notes: list[str] = []
    events = list(bres.get("events") or [])
    if bres.get("ok"):
        try:
            _check_saved_backup(bres, ctx["local_appdata"])
        except (ValidationError, OSError) as exc:
            bres["ok"] = False
            bres["error"] = "删除前未能通过清单回读或备份副本复核，请保留原缓存并重新预览。"
            events.append({"time_utc": _now_iso(), "event": "backup_recheck_failed", "reason_type": type(exc).__name__})

    if not bres.get("ok"):
        br_root = bres.get("backup_root")
        if br_root:
            try:
                backup.write_audit_log(br_root, events)
            except OSError:
                pass
            stderr_notes.append(
                f"【本机终端提示·请勿外发路径】本次未完成的备份目录：{br_root}（源缓存文件未被删除；如目录内有残留备份副本可自行检查删除）。"
            )
        result = {
            "schema_version": SCHEMA_VERSION,
            "skill_version": SKILL_VERSION,
            "action": "apply",
            "status": "backup_failed",
            "generated_at_utc": _now_iso(),
            "error": bres.get("error"),
            "summary_note": "备份或双向 SHA-256 校验未全部通过，已中止在删除之前；源缓存文件未被删除。",
            "backup_created": bool(bres.get("backup_root")),
            "manifest_created": bres.get("manifest") is not None,
            "game_process_check": gc,
            "targets": scan["targets"],
        }
        return _emit_result(args, result, ctx, 4, stderr_notes=stderr_notes)

    manifest = bres["manifest"]
    br_root_str = str(bres["backup_root"])
    br_root_path = Path(br_root_str)
    manifest_json_real = br_root_path / "manifest.json"

    stderr_notes.append(
        "【本机终端提示·请勿随报告外发以下含本地路径的信息】\n"
        f"  备份目录 backup_root：{br_root_str}\n"
        f"  回滚清单 manifest.json：{manifest_json_real}\n"
        f"  回滚预览命令：clean_cache.py rollback --manifest \"{manifest_json_real}\""
    )

    # 8. A large backup may take minutes. Recheck just process names before deletion.
    gc = _collect_context(args, processes_only=True)["game_proc"]
    if gc.get("is_running") is not False or not gc.get("checked"):
        cres = {
            "status": "process_recheck_failed", "exit_code_hint": 4, "aborted": True,
            "deleted_file_count": 0, "deleted_bytes": 0, "cache_roots_preserved": True,
            "summary_note": "备份已校验。删除前无法确认游戏和启动器均已退出，已保留所有源文件。确认退出后重新预览。",
        }
    else:
        cres = cleaner.execute_clean_after_backup(manifest, ctx["local_appdata"], br_root_path)
    events.append({
        "time_utc": _now_iso(),
        "event": "clean_finished",
        "status": cres.get("status"),
        "deleted_file_count": cres.get("deleted_file_count"),
        "deleted_bytes": cres.get("deleted_bytes"),
        "skipped_modified": cres.get("skipped_modified"),
        "aborted": cres.get("aborted"),
    })
    audit_written = True
    try:
        backup.write_audit_log(br_root_path, events)
    except OSError:
        audit_written = False

    exit_code = int(cres.get("exit_code_hint") or 0)
    post_scan = safety.scan_clean_candidates(ctx["local_appdata"], ctx["groups"], targets=ctx.get("selected_targets"))

    result = {
        "schema_version": SCHEMA_VERSION,
        "skill_version": SKILL_VERSION,
        "action": "apply",
        "status": cres.get("status"),
        "generated_at_utc": _now_iso(),
        "summary_note": cres.get("summary_note") or cres.get("error_note"),
        "backup_created": True,
        "manifest_created": True,
        "audit_log_written": audit_written,
        "backup_summary": {
            "backed_up_files": manifest.get("total_files", 0),
            "backed_up_bytes": manifest.get("total_bytes", 0),
            "status": "verified",
        },
        "game_process_check": gc,
        "clean_result": cres,
        "targets": post_scan["targets"],
        "remaining_total_files": post_scan["total_files"],
        "remaining_total_bytes": post_scan["total_bytes"],
        "freed_bytes": (None if cres.get("status") == "aborted_rollback_incomplete" else
                        0 if cres.get("aborted") else int(cres.get("deleted_bytes") or 0)),
    }
    return _emit_result(args, result, ctx, exit_code, stderr_notes=stderr_notes)


def _cmd_verify(args: argparse.Namespace) -> int:
    manifest_path = validate_manifest_file_path(args.manifest)
    local = os.environ.get("LOCALAPPDATA") or ""
    summary = restore.preview_restore(_read_manifest_json(manifest_path), local, manifest_path.parent, verify_only=True)
    result = {key: summary[key] for key in ("total_files", "would_restore", "already_ok", "conflict_count",
                                            "unavailable_count", "per_target")}
    intact = not result["unavailable_count"]
    result.update(schema_version=SCHEMA_VERSION, skill_version=SKILL_VERSION, action="verify",
                  status="verified" if intact else "unavailable", generated_at_utc=_now_iso(),
                  dry_run=True, write_performed=False)
    return _emit_result(args, result, {"local_appdata": local}, 0 if intact else 4)


def _cmd_rollback(args: argparse.Namespace) -> int:
    if args.targets is not None or args.groups is not None:
        raise ValidationError("恢复范围由备份清单决定，不能指定 --targets 或 --groups")
    if not args.manifest or not str(args.manifest).strip():
        raise ValidationError("rollback 子命令必须显式指定 --manifest <manifest.json 路径>")
    if args.confirm_token is not None and not str(args.confirm_token).strip():
        raise ValidationError("--confirm-token 不能是空字符串；如需预览请不要传该参数")

    manifest_path = validate_manifest_file_path(str(args.manifest))
    b_root = manifest_path.parent
    manifest = _read_manifest_json(manifest_path)

    local_appdata = os.environ.get("LOCALAPPDATA") or ""
    # Strict full-manifest validation BEFORE any further work (exit 2 on any tamper).
    restore.validate_manifest(manifest, local_appdata, b_root)

    ctx = _collect_context(args)
    _validate_output_if_given(args, ctx)

    pv = restore.preview_restore(manifest, local_appdata, b_root)
    token_in = args.confirm_token

    if token_in is None:
        # Preview mode: exit 0, zero write.
        result = {
            "schema_version": SCHEMA_VERSION,
            "skill_version": SKILL_VERSION,
            "action": "rollback",
            "generated_at_utc": _now_iso(),
            "dry_run": True,
            "write_performed": False,
            "mode": pv["mode"],
            "action_label": pv["action_label"],
            "restore_token": pv["restore_token"],
            "total_files": pv["total_files"],
            "would_restore": pv["would_restore"],
            "already_ok": pv["already_ok"],
            "conflict_count": pv["conflict_count"],
            "unavailable_count": pv["unavailable_count"],
            "per_target": pv["per_target"],
            "item_details": pv["item_details"],
            "item_details_truncated": pv["item_details_truncated"],
            "mtime_note": pv["mtime_note"],
            "can_execute": (pv["unavailable_count"] == 0 and ctx["game_proc"].get("is_running") is False),
            "game_process_check": ctx["game_proc"],
        }
        return _emit_result(args, result, ctx, 0)

    # Execution mode: token check + game not running precheck (both before any write).
    if token_in != pv["restore_token"]:
        raise ValidationError(
            f"--confirm-token 与当前恢复预览令牌不匹配（目标文件状态或 manifest 已变化）。"
            f"请重新运行不带 --confirm-token 的 rollback 预览获取最新令牌。当前预期令牌：{pv['restore_token']}"
        )
    if not ctx["has_proc_block"] or not ctx["game_proc"]["checked"]:
        raise ValidationError("无法确认游戏进程是否在运行（CIM 进程查询失败），拒绝执行回滚写入。")
    if ctx["game_proc"].get("is_running") is True:
        names = "、".join(ctx["game_proc"].get("matched_process_names") or [])
        raise ValidationError(f"检测到游戏/官方启动器进程正在运行（{names}），拒绝执行回滚。请先手动退出后重试。")

    rres = restore.restore_from_manifest(manifest, local_appdata, b_root, expected_token=token_in)
    exit_code = 0 if (rres.get("status") == "ok" and rres.get("failed_count", 0) == 0) else 4

    stderr_notes = [
        "【本机终端提示·请勿随报告外发以下含本地路径的信息】",
        f"  恢复来源 manifest.json：{manifest_path}",
        f"  恢复来源备份目录：{b_root}",
    ]

    result = {
        "schema_version": SCHEMA_VERSION,
        "skill_version": SKILL_VERSION,
        "action": "rollback",
        "generated_at_utc": _now_iso(),
        "dry_run": False,
        "write_performed": rres.get("restored_count", 0) > 0,
        "status": rres.get("status"),
        "mode": rres.get("mode"),
        "action_label": rres.get("action_label"),
        "restore_token": token_in,
        "total_files": rres.get("total_files"),
        "restored_count": rres.get("restored_count"),
        "restored_bytes": rres.get("restored_bytes"),
        "already_ok": rres.get("already_ok"),
        "conflict_count": rres.get("conflict_count"),
        "failed_count": rres.get("failed_count"),
        "conflicts": rres.get("conflicts"),
        "failures": rres.get("failures"),
        "mtime_note": rres.get("mtime_note"),
        "game_process_check": ctx["game_proc"],
    }
    return _emit_result(args, result, ctx, exit_code, stderr_notes=stderr_notes)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    try:
        validate_format_and_redact(args.format, args.output, args.no_redact)
        if args.subcommand == "plan":
            return _cmd_plan(args)
        if args.subcommand == "apply":
            return _cmd_apply(args)
        if args.subcommand == "verify":
            return _cmd_verify(args)
        if args.subcommand == "rollback":
            return _cmd_rollback(args)
        raise ValidationError("未知的子命令")
    except ValidationError as exc:
        print(f"参数校验失败：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        safe_msg = Redactor().redact(f"{type(exc).__name__}: {exc}")
        print(f"清理流程发生未预期异常（已保证不越出白名单）：{safe_msg}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
