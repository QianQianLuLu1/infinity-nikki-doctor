"""M3 real-machine capability matrix runner (read-only).

Why this exists: M3 adds eight capabilities that behave differently per machine (registry
layout, WER policy, dump availability, GPU stack). Instead of eyeballing one report at a time,
this script runs the *same* read-only diagnosis pipeline in-process and prints a compact
matrix: one row per capability, its status, and which report field proves it.

Design reuse: it composes existing modules only (`build_parser` + `run_diagnostic` from
`run_diagnosis`, `write_report_file` from the report writer, `catalog_completeness` from
i18n). No new collection logic, no new PowerShell call, no subprocess, no network.

Red lines are inherited unchanged: the diagnosis pipeline is read-only, this script never
writes anything except an optional Markdown/JSON file the user explicitly asks for with
`--output` (validated by the same suffix/privacy rules as the main CLI).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts import SKILL_VERSION
from scripts.report_i18n import DEFAULT_LANG, SUPPORTED_LANGS, catalog_completeness
from scripts.validate import ValidationError, validate_output_target

_PASS = ("ok", "found", "classified", "installed")
_SOFT = ("not_found", "partial", "unavailable", "insufficient_evidence", "skipped", "not_installed", "unknown")

_CAPABILITIES: tuple[tuple[str, str], ...] = (
    ("game_path_discovery", "游戏路径 / Steam 多库发现"),
    ("storage_media", "磁盘空间与介质类型"),
    ("gpu_driver", "显卡分类与驱动版本"),
    ("memory_pagefile", "物理内存与页面文件策略"),
    ("overlay_processes", "覆盖层进程 / 窗口标题匹配"),
    ("runtime_libraries", "运行库与系统组件在位（M3）"),
    ("shader_cache_list", "通用着色器缓存只读清单"),
    ("private_cache_meta", "游戏私有缓存元数据"),
    ("config_ini_readonly", "PSOVersion.ini / GameUserSettings.ini 只读键（M3）"),
    ("ue_log_scan", "Saved/Logs 有界只读扫描"),
    ("crash_context", "CrashContext 白名单解析"),
    ("wer_scan", "WER Report.wer 只读筛选"),
    ("event_log", "事件日志只读查询"),
    ("dump_structure", "崩溃转储结构级解析（M3）"),
    ("deep_sampling", "--deep 短时采样（M3）"),
    ("html_report", "HTML 交互报告渲染（M3）"),
    ("i18n_catalogs", "中英双语目录完整性（M3）"),
)


def _d(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _probe_status(report: dict, name: str) -> str:
    for probe in report.get("probes") or []:
        item = _d(probe)
        if item.get("name") == name:
            return str(item.get("status") or "unknown")
    return "unknown"


def _classify(status: str) -> str:
    if status in _PASS:
        return "ok"
    if status in _SOFT:
        return "degraded"
    return "fail"


def _row(report: dict, key: str, label: str) -> dict[str, str]:
    """Fold one capability into {key,label,status,evidence,note} using report fields only."""
    ce = _d(report.get("crash_evidence"))
    structure = _d(_d(ce.get("dumps_metadata")).get("structure"))
    processes = _d(report.get("processes"))
    runtime = _d(report.get("runtime_libs"))
    config = _d(report.get("game_config"))
    deep = _d(report.get("deep_profile"))
    discovery = _d(report.get("game_discovery"))

    if key == "game_path_discovery":
        found = bool(discovery.get("found"))
        return _mk(key, label, "found" if found else "not_found", "game_discovery.found", str(discovery.get("source") or ""))
    if key == "storage_media":
        storage = _d(report.get("storage"))
        return _mk(key, label, "ok" if storage.get("free_gb") is not None else "unknown", "storage.free_gb", str(storage.get("drive") or ""))
    if key == "gpu_driver":
        gpu = _d(report.get("gpu"))
        return _mk(key, label, "ok" if gpu.get("adapters") else "unknown", "gpu.adapters", f"discrete={gpu.get('has_discrete_gpu')}")
    if key == "memory_pagefile":
        sysd = _d(report.get("system"))
        policy = _d(sysd.get("pagefile")).get("policy")
        has_ram = sysd.get("total_ram_gb") is not None
        known = policy in ("auto", "manual", "disabled")
        status = "ok" if has_ram and known else ("partial" if has_ram or known else "unknown")
        return _mk(key, label, status, "system.total_ram_gb", str(policy or "unknown"))
    if key == "overlay_processes":
        scan = _d(processes.get("window_scan"))
        status = str(scan.get("status") or "unknown")
        return _mk(key, label, status, "processes.window_scan.status", f"items={len(processes.get('items') or [])}")
    if key == "runtime_libraries":
        missing = runtime.get("missing_critical")
        status = str(runtime.get("status") or "unknown")
        if runtime.get("available") is False:
            status = "unavailable"
        elif missing:
            status = "partial"
        note = f"missing={len(missing)}" if isinstance(missing, list) and runtime.get("system_dlls") else ""
        return _mk(key, label, status, "runtime_libs.missing_critical", note)
    if key == "shader_cache_list":
        rows = report.get("shader_caches")
        rows = rows if isinstance(rows, list) else []
        present = sum(1 for r in rows if _d(r).get("exists"))
        return _mk(key, label, "ok" if rows else "unknown", "shader_caches[].exists", f"present={present}/{len(rows)}")
    if key == "private_cache_meta":
        layout = _d(report.get("game_layout"))
        return _mk(key, label, "ok" if layout.get("available") else "unknown", "game_layout", f"saved_dirs={len(layout.get('saved_dirs') or [])}")
    if key == "config_ini_readonly":
        pso = _d(config.get("psoversion"))
        uset = _d(config.get("user_settings"))
        statuses = {str(pso.get("status") or "unknown"), str(uset.get("status") or "unknown")}
        status = "ok" if "ok" in statuses else ("not_found" if statuses == {"not_found"} else "partial")
        return _mk(key, label, status, "game_config.*.status", f"psoversion={pso.get('status')} user_settings={uset.get('status')}")
    if key == "ue_log_scan":
        st = _probe_status(report, "game_logs_and_crashes")
        return _mk(key, label, st, "probes[game_logs_and_crashes]", "")
    if key == "crash_context":
        return _mk(key, label, _probe_status(report, "crash_context_parse"), "probes[crash_context_parse]", "")
    if key == "wer_scan":
        return _mk(key, label, _probe_status(report, "wer_report_scan"), "probes[wer_report_scan]", "")
    if key == "event_log":
        return _mk(key, label, _probe_status(report, "event_log_parse"), "probes[event_log_parse]", "")
    if key == "dump_structure":
        items = structure.get("items") or []
        st = _probe_status(report, "dump_structure_parse")
        return _mk(key, label, st, "crash_evidence.dumps_metadata.structure.items", f"parsed={len(items)}")
    if key == "deep_sampling":
        if not deep or not deep.get("enabled"):
            return _mk(key, label, "skipped", "deep_profile.enabled", "未启用 --deep")
        return _mk(key, label, str(deep.get("status") or "unknown"), "deep_profile.status", f"samples={deep.get('sample_count')}")
    if key == "html_report":
        try:
            from scripts.report_html_report import render_html_report

            out = render_html_report(report, lang=report.get("lang") or DEFAULT_LANG)
            status = "ok" if out.startswith("<!DOCTYPE html>") and len(out) > 500 else "partial"
            note = f"bytes={len(out.encode('utf-8'))}"
        except Exception as exc:  # pragma: no cover - defensive
            status, note = "fail", f"{type(exc).__name__}"
        return _mk(key, label, status, "render_html_report()", note)
    if key == "i18n_catalogs":
        bad = []
        for lang in SUPPORTED_LANGS:
            comp = catalog_completeness(lang)
            if comp["missing"] or comp["extra"]:
                bad.append(lang)
        return _mk(key, label, "ok" if not bad else "partial", "catalog_completeness()", f"unbalanced={bad or 'none'}")
    return _mk(key, label, "unknown", "", "")


def _mk(key: str, label: str, status: str, evidence: str, note: str) -> dict[str, str]:
    return {"key": key, "label": label, "status": status, "grade": _classify(status), "evidence": evidence, "note": note}


def build_matrix(report: dict | None) -> dict[str, Any]:
    """Build the capability matrix from one (already redacted) diagnosis report."""
    rep = _d(report)
    gpu = _d(rep.get("gpu"))
    sysd = _d(rep.get("system"))
    adapters = [_d(a) for a in (gpu.get("adapters") or []) if isinstance(a, dict)]
    physical = [a for a in adapters if str(a.get("gpu_kind") or "") == "discrete"] or adapters
    top_gpu = physical[0] if physical else {}

    rows = [_row(rep, key, label) for key, label in _CAPABILITIES]
    ok = sum(1 for r in rows if r["grade"] == "ok")
    degraded = sum(1 for r in rows if r["grade"] == "degraded")
    failed = sum(1 for r in rows if r["grade"] == "fail")
    return {
        "generated_at_utc": rep.get("generated_at_utc"),
        "skill_version": rep.get("skill_version"),
        "schema_version": rep.get("schema_version"),
        "machine": {
            "os_caption": sysd.get("os_caption"),
            "os_build": sysd.get("os_build"),
            "gpu": top_gpu.get("name"),
            "driver_version": top_gpu.get("driver_version"),
            "total_ram_gb": sysd.get("total_ram_gb"),
            "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        },
        "rows": rows,
        "summary": {"total": len(rows), "ok": ok, "degraded": degraded, "fail": failed, "coverage_pct": round(ok * 100 / len(rows), 1) if rows else 0.0},
    }


def render_matrix_markdown(matrix: dict) -> str:
    """Render one matrix into a compact Markdown table (paste-ready for references/m3_matrix.md)."""
    m = _d(matrix)
    mach = _d(m.get("machine"))
    summary = _d(m.get("summary"))
    lines = [
        "# M3 真机能力矩阵 · Nikki Doctor · 暖暖诊所",
        "",
        f"- 生成时间（UTC）：{m.get('generated_at_utc') or '—'}",
        f"- Skill / schema 版本：{m.get('skill_version') or '—'} / {m.get('schema_version') or '—'}",
        f"- 机器：{mach.get('os_caption') or '—'}（Build {mach.get('os_build') or '—'}） · GPU {mach.get('gpu') or '—'} · 驱动 {mach.get('driver_version') or '—'} · 内存 {mach.get('total_ram_gb') or '—'} GB · Python {mach.get('python') or '—'}",
        f"- 覆盖：{summary.get('ok') or 0}/{summary.get('total') or 0} 项正常（{summary.get('coverage_pct') or 0}%），降级 {summary.get('degraded') or 0} 项，失败 {summary.get('fail') or 0} 项",
        "",
        "| 能力项 | 状态 | 判定 | 证据字段 | 备注 |",
        "|---|---|---|---|---|",
    ]
    for row in _d_rows(m):
        lines.append(
            f"| {row.get('label')} | `{row.get('status')}` | {row.get('grade')} | `{row.get('evidence')}` | {row.get('note') or '—'} |"
        )
    lines.append("")
    lines.append("> 状态 `not_found` / `skipped` 表示该能力在本机无对应证据（如未崩溃、未启用 `--deep`），不代表工具缺陷；`fail` 才需要排查。")
    return "\n".join(lines) + "\n"


def _d_rows(matrix: dict) -> list[dict]:
    rows = matrix.get("rows")
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="matrix_run.py",
        description=f"Nikki Doctor · 暖暖诊所 v{SKILL_VERSION}｜运行一次只读诊断并输出 M3 真机能力矩阵（默认 Markdown 到 stdout）。",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON 矩阵而非 Markdown")
    parser.add_argument("--output", default=None, help="可选：导出矩阵到 .md 文件（父目录须已存在）")
    parser.add_argument("--force", action="store_true", help="允许覆盖已存在的 --output 文件")
    parser.add_argument("--deep-seconds", dest="deep_seconds", default=3, help="采样时长 1-15 秒，默认 3")
    parser.add_argument("--no-deep", dest="no_deep", action="store_true", help="跳过 --deep 采样（更快）")
    parser.add_argument("--game-path", dest="game_path", default=None, help="可选：显式指定游戏安装根")
    parser.add_argument("--crash-days", dest="crash_days", default="7", help="崩溃证据时间窗天数 1-90，默认 7")
    parser.add_argument("--lang", default=DEFAULT_LANG, help="报告语言 zh-CN / en")
    return parser


def _diagnosis_argv(args: argparse.Namespace) -> list[str]:
    argv = ["--crash-days", str(args.crash_days), "--lang", str(args.lang)]
    if args.game_path:
        argv += ["--game-path", str(args.game_path)]
    if not args.no_deep:
        argv += ["--deep", "--deep-seconds", str(args.deep_seconds)]
    return argv


def main(argv: list[str] | None = None) -> int:
    from scripts.run_diagnosis import build_parser as build_diag_parser
    from scripts.run_diagnosis import run_diagnostic

    args = build_parser().parse_args(argv)
    diag_args = build_diag_parser().parse_args(_diagnosis_argv(args))

    try:
        report = run_diagnostic(diag_args)
    except ValidationError as exc:
        print(f"参数校验失败：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # pragma: no cover - defensive
        print(f"诊断流程异常：{type(exc).__name__}", file=sys.stderr)
        return 3

    matrix = build_matrix(report)
    text = json.dumps(matrix, ensure_ascii=False, indent=2) if args.json else render_matrix_markdown(matrix)

    if args.output:
        from scripts.report_writer import write_report_file

        try:
            target = validate_output_target(args.output, force=args.force, fmt="markdown")
            written = write_report_file(target, text, force=args.force, fmt="markdown")
            print(f"已导出能力矩阵：{written}", file=sys.stderr)
        except ValidationError as exc:
            print(f"参数校验失败：{exc}", file=sys.stderr)
            return 2

    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
