#!/usr/bin/env python3
"""Nikki Doctor CLI for read-only Infinity Nikki diagnostics and graphics advice.

Run with: python -B <skill_root>/scripts/run_diagnosis.py [options]
Default behavior: writes NOTHING to disk (emits redacted Markdown to stdout only).
Never invokes clean_cache.py; M1 cleaning is a separate explicit CLI requiring tokens.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts import SKILL_VERSION
from scripts.actions_catalog import build_actions
from scripts.actions_restart_gate import build_restart_gate
from scripts.collect_cpu_info import build_cpu_info
from scripts.collect_summary import load_summary
from scripts.knowledge import knowledge_for
from scripts.diagnosis_summary import test_info, compare_saved
from scripts.collect_deep_sampler import collect_deep_profile
from scripts.player_context import STABILITY, stability_history
from scripts.error_guidance import ATTEMPTS, FREQUENCY, GUIDES, single_code
from scripts.network_advice import local_network, NETWORK_BRANCHES
from scripts.collect_monitor import collect_live, collect_sensors, load_monitors, validate_duration, validate_monitor_options
from scripts.parse_analysis import build_analysis
from scripts.collect_dump_structure import summarize_dump_files
from scripts.collect_game_config import inspect_game_config, inspect_quality_settings
from scripts.collect_game_layout import inspect_game_layout
from scripts.collect_gpu_driver import build_gpu_info
from scripts.collect_gpu_usage import collect_gpu_usage
from scripts.collect_log_source_scan import collect_log_sources
from scripts.collect_official_snapshot import load_official_snapshot
from scripts.collect_processes import match_overlay_processes
from scripts.collect_runtime_libs import build_runtime_report
from scripts.collect_shader_cache import scan_shader_caches
from scripts.collect_storage_path import (
    discover_game_path,
    inspect_path_and_storage,
)
from scripts.collect_system_info import build_system_info
from scripts.collect_system_policy import build_system_policy
from scripts.collect_tier_map import load_tier_map, load_official_links
from scripts.collect_wer_files import collect_wer_files
from scripts.collect_win_cim import collect_crash_events, collect_raw_cim, collect_quality_hardware
from scripts.quality_advice import quality_delivery, quality_preferences
from scripts.parse_blame_ranker import classify_crash_dimensions, rank_top_reasons
from scripts.parse_crash_context_parser import parse_crash_contexts
from scripts.parse_crash_correlator import correlate_evidence
from scripts.parse_event_log_parser import parse_crash_events
from scripts.parse_ue_log_parser import parse_ue_logs
from scripts.parse_wer_parser import parse_wer_reports
from scripts.parse_quality_budget import build_quality_budget, primary_gpu_adapter
from scripts.parse_references import review_references
from scripts.parse_official_snapshot import build_official_verification
from scripts.report_device_card import build_device_card
from scripts.triage_questionnaire import system_incident
from scripts.report_decision import align_graphics_advice, ensure_decision, safety_context, prioritize_retest
from scripts.report_guide_cards import build_guide_cards
from scripts.report_html_report import render_html_report
from scripts.report_i18n import DEFAULT_LANG, SUPPORTED_LANGS, catalog_completeness, load_catalog
from scripts.report_markdown_report import render_markdown_report
from scripts.report_support_bundle import build_support_bundle
from scripts.report_redact import Redactor
from scripts.report_writer import export_summary, write_report_file
from scripts import triage_planner
from scripts.validate import (
    ValidationError,
    validate_answers,
    validate_crash_days,
    validate_deep_seconds,
    validate_format_and_redact,
    validate_game_path,
    validate_incident_at,
    validate_lang,
    validate_log_path,
    validate_official_snapshot_path,
    validate_output_target,
    validate_symptom,
    validate_symptom_hint,
)

SCHEMA_VERSION = "m2.v1"
MODE = "M2_READ_ONLY"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        prog="run_diagnosis.py",
        description=f"Nikki Doctor · 暖暖诊所 v{SKILL_VERSION}｜《无限暖暖》Windows PC 只读故障诊断与画质建议。默认不写入文件。清理缓存需另行确认并运行 clean_cache.py。",
    )
    parser.add_argument("--error-code", action="append", metavar="CODE", help="已核实的报错标签，可重复，最多三项")
    parser.add_argument("--frequency", choices=tuple(FREQUENCY), help="故障频率")
    parser.add_argument("--tried", choices=tuple(ATTEMPTS), action="append", help="此前已尝试的操作，可重复指定")
    parser.add_argument("--choose-incident", action="store_true", help="时间不明时列出近期游戏故障候选，等待玩家选择")
    parser.add_argument("--case-summary", action="append", metavar="FILE",
                        help="只读参考玩家点选的脱敏摘要，可重复指定至多 8 份，与连续复测分开")
    parser.add_argument("--no-history", action="store_true", help="本次不读取或写入已开启的本机健康档案")
    parser.add_argument("--summary-out", help="仅本次另存脱敏摘要，指定新的 .json 文件，不覆盖")
    parser.add_argument("--compare-with", help="只对比你指定的一份脱敏 JSON 摘要")
    parser.add_argument("--feedback-for", metavar="FILE",
                        help="仅把本次复测反馈与指定的脱敏摘要对比，不读取设备或日志")
    parser.add_argument("--compare-summaries", nargs=2, metavar=("OLD", "NEW"),
                        help="仅对比指定的两份脱敏摘要，按先后顺序传入，不读取设备或游戏日志")
    parser.add_argument("--scenario", default=None, help="场景，如 home、map、event、dungeon、teleport、photo、wardrobe")
    parser.add_argument("--stability", help="仅填写确认的稳定性线索，逗号分隔，例如 xmp,undervolt 或 power_loss")
    parser.add_argument("--region", choices=("cn", "global"), help="网络排查或更新体检的区服。只核对已有记录，不启动联网检查")
    parser.add_argument("--monitor-source", choices=("windows", "lhm", "ohm"),
                        help="随 --monitor-seconds 主动选择一种来源，windows 系统计数器、lhm 或 ohm 已运行的传感器")
    parser.add_argument("--monitor-seconds", type=int, nargs="?", const=120,
                        help="主动开始本轮只读系统监测，默认 120 秒，可选 2–600 秒")
    parser.add_argument("--monitor-file", action="append", help="导入指定 CSV 或 JSON，可重复指定，最多 3 份")
    parser.add_argument("--monitor-offset", help="本地监测日期时间的 UTC 偏移量，如 +08:00")
    parser.add_argument("--monitor-start", help="相对时间 0 对应的起点，日期时间需带时区")
    parser.add_argument("--monitor-gpu-index", type=int, help="若有多列同名显卡读数，选择从 1 开始的列序号")
    parser.add_argument("--update-check", action="store_true", help="只读核对版本、硬件、驱动、画质、官方公告和可比的历史表现")
    parser.add_argument("--game-version", help="已核实的游戏版本，如 3.0.1")
    parser.add_argument("--test-at", help="复测开始时间（带时区）")
    parser.add_argument("--test-minutes", type=int, help="实际复测分钟数")
    parser.add_argument("--test-runs", type=int, help="实际复测次数")
    parser.add_argument("--test-result", choices=("recurred", "no_recurrence", "inconclusive", "not_tested"))
    scene_match = parser.add_mutually_exclusive_group()
    scene_match.add_argument("--same-scene", action="store_true", help="玩家已确认和上次测试场景相同")
    scene_match.add_argument("--different-scene", action="store_true", help="玩家已确认和上次测试场景不同")
    parser.add_argument("--changes", help="实际改动，多个用逗号隔开，如 rt_off,texture_down")
    from scripts.quality_trial import CHANGES as QUALITY_CHANGES
    parser.add_argument("--quality-compare", nargs=2, metavar=("BEFORE", "AFTER"), help="只读比较画质调整前后的监测文件")
    parser.add_argument("--quality-change", choices=tuple(QUALITY_CHANGES), help="本轮实际调整的画质选项")
    parser.add_argument("--same-conditions", action="store_true", help="已确认设备、版本、驱动及除本次改动外的设置一致")
    parser.add_argument("--quality-goal", help="画质偏好 visuals、smooth、balanced 或 stable（稳定性优先），可配合 --scenario")
    parser.add_argument("--resolution", help="画质或性能诊断的分辨率，如 2560x1440")
    parser.add_argument("--target-fps", help="画质或性能诊断的目标帧率，如 60")
    parser.add_argument("--vram-mb", help="画质咨询或更新体检使用的独立显存容量，单位 MB")
    parser.add_argument(
        "--game-path",
        default=None,
        help="可选：游戏安装根目录（或 X6Game 目录的完整路径）。不指定时仅做有界自动发现，不全盘扫描。",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json", "html"),
        default="markdown",
        help="stdout 默认输出脱敏 Markdown，可选 JSON 或普通/专业双模式离线 HTML",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="额外导出脱敏报告，父目录须已存在。HTML 用 .html，Markdown 和兼容 JSON 导出用 .md。禁止写入游戏目录",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="与 --output 配合时，显式允许覆盖已存在的同名报告（默认拒绝覆盖）",
    )
    parser.add_argument(
        "--no-redact",
        action="store_true",
        help="仅限本地调试：仅允许与 --format json 且不带 --output 组合使用；Markdown 报告始终强制脱敏",
    )
    parser.add_argument(
        "--crash-days",
        default="7",
        help="M2 Windows 事件日志只读查询天数（1-90 整数，默认 7）",
    )
    parser.add_argument(
        "--incident-at",
        help="发生闪退或卡顿的时间，含时区，例如 2026-12-24T20:07:12+08:00。性能诊断不使用旧闪退时间。",
    )
    parser.add_argument(
        "--log-path",
        default=None,
        help="可选：额外读取的日志目录（需已存在的普通目录、非 Windows 系统目录、非反作弊目录，不跟随链接）",
    )
    parser.add_argument(
        "--symptom-hint",
        default=None,
        help="可选：症状提示短句（1-200 字单行；仅映射为预置标签辅助对照，原文绝不写入报告）",
    )
    parser.add_argument(
        "--symptom",
        default=None,
        help="症状分支（launch_fail 打不开/update_fail 更新失败/crash_in_play 游玩中闪退/crash_rt 开光追闪退/crash_scene 特定场景闪退/crash_on_exit 退出时闪退/gpu_timeout 黑屏掉驱动/app_hang 游戏无响应/loading_stall 加载停滞/performance 掉帧或卡顿/login_fail 登录失败/disconnect 掉线/high_latency 高延迟/unknown 说不清）。填 auto 或省略可自动判断。",
    )
    parser.add_argument(
        "--answer",
        default=None,
        help="可选 M4：回答分诊问题，格式 键=值,键=值（最多 4 组，用于细化分支与取证方向）",
    )
    parser.add_argument(
        "--no-triage",
        action="store_true",
        help="可选 M4：关闭自适应分诊，按固定流水线取证（保留当前版本字段，省略 triage 段）",
    )
    parser.add_argument(
        "--emit-actions",
        action="store_true",
        help="附加原始候选动作、重启边界和客服草稿。默认已含原因判断与两类修复方案。诊断不会执行方案。",
    )
    parser.add_argument(
        "--deep",
        action="store_true",
        help="可选：启用无管理员深挖采样（Win32_PerfFormattedData_* 计数器，1-15 秒；不做内核 ETW 追踪、不落盘）",
    )
    parser.add_argument(
        "--deep-seconds",
        default="5",
        help="深挖采样时长（整数 1-15 秒，默认 5；仅在 --deep 时生效）",
    )
    parser.add_argument(
        "--lang",
        default="zh-CN",
        help="报告语言：zh-CN（默认）或 en；只影响报告骨架与标签，证据原文保持原样",
    )
    parser.add_argument(
        "--official-snapshot",
        default=None,
        help="可选：执行 Agent 联网检索官方资料后生成的 official_snapshot.v1 JSON 路径（脚本只读校验并在报告中引用来源；不传则使用内置官方基线并标注未联网复核）",
    )
    return parser


def load_official_known_issues() -> list[dict[str, Any]]:
    path = SKILL_ROOT / "assets" / "official_known_issues.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(doc, dict) and isinstance(doc.get("items"), list):
        return [it for it in doc["items"] if isinstance(it, dict)]
    if isinstance(doc, list):
        return [it for it in doc if isinstance(it, dict)]
    return []


def _dedup_keep_order(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for s in items:
        key = s.strip()
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def build_advice_summary(top_reasons: list[dict], links: dict) -> dict[str, list[str]]:
    immediate: list[str] = []
    needs_confirmation: list[str] = []
    official: list[str] = []

    for r in top_reasons:
        if r.get("is_fallback_assumption"):
            continue
        tier = r.get("advice_tier")
        bucket = {"immediate": immediate, "needs_confirmation": needs_confirmation, "official": official}.get(tier)
        if bucket is not None:
            bucket.extend(r.get("actions") or [])

    if not (immediate or needs_confirmation or official):
        immediate.append("请补充最近一次闪退的时间、当时的操作和报错文字，以便查找对应记录。")

    help_url = (links.get("game_help_official") or {}).get("url")
    if help_url:
        official.append(f"如遇登录初始化失败、特定版本集中爆发或与已知问题一致，请查阅官方帮助页与客服入口：{help_url}")

    return {
        "immediate": _dedup_keep_order(immediate),
        "needs_confirmation": _dedup_keep_order(needs_confirmation),
        "official": _dedup_keep_order(official),
    }


def run_diagnostic(args: argparse.Namespace) -> dict[str, Any]:
    """Execute read-only collection, scanning, ranking and report assembly."""
    probes: list[dict[str, Any]] = []
    if getattr(args, "update_check", False):
        from scripts.update_check import update_delivery
        allowed = {"update_check", "game_version", "game_path", "official_snapshot", "region", "compare_with",
                   "vram_mb", "lang", "format", "output", "no_history"}
        defaults = vars(build_parser().parse_args([]))
        if any(k not in allowed and v != defaults.get(k) for k, v in vars(args).items()):
            raise ValidationError("更新体检与故障扫描、主动监测和修复操作需分开进行。")
        test_info(game_version=args.game_version)
        quality_preferences("balanced", vram_mb=args.vram_mb)
        lang = validate_lang(args.lang)
        root = str(validate_game_path(args.game_path)) if args.game_path else None
        snapshot = (load_official_snapshot(validate_official_snapshot_path(args.official_snapshot))
                    if args.official_snapshot else None)
        previous = load_summary(args.compare_with, game_root=root) if args.compare_with else None
        data = quality_delivery("balanced", hardware=collect_quality_hardware(), game_version=args.game_version,
                                settings=inspect_quality_settings(root, os.environ.get("LOCALAPPDATA")),
                                official_snapshot=snapshot, lang=lang, vram_mb=args.vram_mb)
        from scripts.health_history import active_entries
        entries = [] if args.no_history or previous else active_entries()
        return update_delivery(data, region=args.region, previous=previous, entries=entries)
    if getattr(args, "quality_compare", None):
        from scripts.quality_trial import compare_quality
        allowed = {"quality_compare", "quality_change", "same_conditions", "scenario", "same_scene", "different_scene",
                   "target_fps", "resolution", "game_version", "monitor_offset", "monitor_gpu_index",
                   "format", "lang", "output", "no_history"}
        defaults = vars(build_parser().parse_args([]))
        if any(k not in allowed and v != defaults.get(k) for k, v in vars(args).items()):
            raise ValidationError("画质实测对比只读取指定的两份记录，不能同时采集或进行诊断。")
        return compare_quality(*args.quality_compare, change=args.quality_change, same_conditions=args.same_conditions,
                               same_scene=True if args.same_scene else False if args.different_scene else None,
                               resolution=args.resolution, scenario=args.scenario, game_version=args.game_version,
                               target_fps=args.target_fps, lang=args.lang, offset=args.monitor_offset, gpu_index=args.monitor_gpu_index)
    if getattr(args, "quality_change", None) or getattr(args, "same_conditions", False):
        raise ValidationError("请配合 --quality-compare 指定调整项和对比条件。")
    if getattr(args, "compare_summaries", None):
        allowed = {"compare_summaries", "format", "lang", "output", "no_history"}
        defaults = vars(build_parser().parse_args([]))
        if any(k not in allowed and v != defaults.get(k) for k, v in vars(args).items()):
            raise ValidationError("比较两份摘要时只可额外指定 --format、--lang 和新文件 --output")
        before, after = args.compare_summaries
        return compare_saved(load_summary(before), load_summary(after), validate_lang(args.lang))

    summary_out = getattr(args, "summary_out", None)
    compare_with = getattr(args, "compare_with", None)
    case_paths = getattr(args, "case_summary", None) or []
    if case_paths and (getattr(args, "no_redact", False) or getattr(args, "no_triage", False)
                       or getattr(args, "quality_goal", None) is not None or len(case_paths) > 8
                       or len({os.path.normcase(os.path.abspath(os.path.expanduser(f))) for f in case_paths}) != len(case_paths)):
        raise ValidationError("个人案例只用于分诊开启的脱敏故障报告，每次可点选 1 至 8 份不同的摘要")
    if (summary_out is not None or compare_with is not None) and getattr(args, "no_redact", False):
        raise ValidationError("摘要和对比只能用于脱敏报告")
    raw_test = {k: getattr(args, key, None) for k, key in (
        ("scenario", "scenario"), ("game_version", "game_version"), ("test_at", "test_at"),
        ("minutes", "test_minutes"), ("runs", "test_runs"), ("outcome", "test_result"), ("changes", "changes"))}
    goal = getattr(args, "quality_goal", None)
    case = {}
    labels = getattr(args, "error_code", None) or []
    if labels:
        if len(labels) > 3 or any(not single_code(v) for v in labels):
            raise ValidationError("请只填写 1–3 个可识别的报错标签，未知错误请在对话中核对")
        codes = list(dict.fromkeys(single_code(value) for value in labels))
        if len(codes) != len(labels) or any(k not in GUIDES for k in codes):
            raise ValidationError("每个参数只填写一个不重复的错误码")
        case.update(codes=codes, source="text")
    if getattr(args, "frequency", None):
        case["frequency"] = args.frequency
    if getattr(args, "tried", None):
        case["tried"] = list(dict.fromkeys(args.tried))
    if case and (goal is not None or args.no_redact or getattr(args, "no_triage", False)):
        raise ValidationError("报错和已尝试项目仅用于已脱敏的故障诊断")
    if goal is not None:
        raw_test.pop("scenario")
        if raw_test.get("game_version") is not None:
            test_info(game_version=raw_test.pop("game_version"))
    raw_test = {k: v for k, v in raw_test.items() if v is not None}
    if getattr(args, "same_scene", False):
        raw_test["same_scene"] = True
    elif getattr(args, "different_scene", False):
        raw_test["same_scene"] = False
    if "changes" in raw_test:
        raw_test["changes"] = raw_test["changes"].split(",")
    test = test_info(**raw_test) if raw_test else None
    if getattr(args, "feedback_for", None) is not None:
        from scripts.report_decision import retest_from_summary
        allowed = {"feedback_for", "scenario", "game_version", "test_at", "test_minutes", "test_runs",
                   "test_result", "changes", "same_scene", "different_scene", "format", "lang", "output", "summary_out", "no_history"}
        defaults = vars(build_parser().parse_args([]))
        if any(k not in allowed and v != defaults.get(k) for k, v in vars(args).items()):
            raise ValidationError("仅反馈复测时只接受复测信息和另存新文件，不能同时采集、操作或导入其他资料")
        if not test or not test["minutes"] or not test["runs"]:
            raise ValidationError("请填写实际复测时间、分钟数、次数和结果")
        return retest_from_summary(load_summary(args.feedback_for), test=test, lang=validate_lang(args.lang))
    stability = getattr(args, "stability", None)
    flags = [] if stability is None else stability.split(",")
    if flags and (not set(flags) <= STABILITY or len(flags) != len(set(flags)) or goal or args.no_redact):
        raise ValidationError("--stability 请填写已确认且不重复的稳定性标签，仅用于脱敏诊断")
    files = getattr(args, "monitor_file", None) or []
    seconds = getattr(args, "monitor_seconds", None)
    monitor_source = getattr(args, "monitor_source", None)
    if monitor_source and seconds is None:
        raise ValidationError("选择监测来源时需同时指定 --monitor-seconds")
    options = dict(start_at=getattr(args, "monitor_start", None), offset=getattr(args, "monitor_offset", None),
                   gpu_index=getattr(args, "monitor_gpu_index", None))
    if not files and any(v is not None for v in options.values()):
        raise ValidationError("监测日期和列序号仅与 --monitor-file 一起使用")
    if len(files) > 3 or len({os.path.normcase(os.path.abspath(os.path.expanduser(f))) for f in files}) != len(files):
        raise ValidationError("每次可指定 1 至 3 份不同的监测记录")
    if files:
        validate_monitor_options(**options)
        if any(not file.lower().endswith((".csv", ".json")) for file in files):
            raise ValidationError("监测记录需要 CSV 或 JSON 文件")
    if seconds is not None:
        validate_duration(seconds)
        if getattr(args, "deep", False):
            raise ValidationError("快速采样和限时监测请分开进行")
    has_monitor = bool(files or seconds is not None)
    if has_monitor and (goal is not None or args.no_redact or getattr(args, "no_triage", False)):
        raise ValidationError("监测仅适用于开启分诊的脱敏故障或性能报告，不能用于独立画质咨询")
    performance_goal = None
    preferences = {key: getattr(args, key, None) for key in ("resolution", "target_fps", "vram_mb")}
    if goal is not None:
        preferences["scenario"] = getattr(args, "scenario", None)
        quality_preferences(goal, **preferences)
        if test or summary_out is not None or compare_with is not None or any(getattr(args, key, None) for key in ("symptom", "symptom_hint", "answer", "log_path", "incident_at",
                                                    "deep", "emit_actions", "no_redact", "compare_with", "summary_out")):
            raise ValidationError("独立画质咨询不需要故障记录、诊断参数或历史文件。请分开运行。")
    triage_plan: dict[str, Any] | None = None
    skip_reasons: dict[str, str] = {}
    if goal is None and getattr(args, "no_triage", False) is not True:
        triage_plan = _plan_triage(args)
        if has_monitor and triage_plan["branch_source"] == "default" and not getattr(args, "symptom_hint", None):
            triage_plan = triage_planner.plan("performance", None, triage_plan["answers"],
                                              bool(args.deep), getattr(args, "scenario", None))
        skip_reasons = {
            str(item.get("probe")): str(item.get("reason"))
            for item in triage_plan.get("skipped_probes") or []
            if isinstance(item, dict) and item.get("probe")
        }
        # deep_sampling keeps its historical behaviour: no probe entry when --deep is off.
        if not getattr(args, "deep", False):
            skip_reasons.pop("deep_sampling", None)

    network = (triage_plan or {}).get("branch") in NETWORK_BRANCHES
    choose_incident = getattr(args, "choose_incident", False)
    if choose_incident and (not triage_plan or network or triage_plan["branch"] in ("performance", "update_fail")
                            or args.no_redact or args.incident_at or compare_with or summary_out or case_paths
                            or has_monitor or args.deep or args.emit_actions):
        raise ValidationError("候选时间仅用于只读游戏故障分诊。先选择本次时间，再进行监测、导出摘要或复测。")
    region = getattr(args, "region", None)
    if region is not None and not network:
        raise ValidationError("--region 仅适用于登录失败、掉线或高延迟排查")
    if goal is None and any(x is not None for x in preferences.values()):
        if (triage_plan or {}).get("branch") != "performance" or preferences["vram_mb"] is not None:
            raise ValidationError("分辨率和帧率用于性能诊断或画质咨询，显存参数仅用于 --quality-goal")
        settings = quality_preferences("balanced", **preferences)
        performance_goal = {key: settings[key] for key in ("resolution", "target_fps")}

    def _probe(name: str, fn: Callable[[], Any], fallback: Any) -> Any:
        if name in skip_reasons:
            probes.append({
                "name": name,
                "status": "skipped",
                "elapsed_ms": 0,
                "note": ("Skipped for the reported symptom." if lang == "en" and
                         skip_reasons[name].startswith("根据症状") else skip_reasons[name]),
            })
            return fallback
        started = time.monotonic()
        try:
            value = fn()
            elapsed = int((time.monotonic() - started) * 1000)
            note = "完成"
            status = "ok"
            if isinstance(value, tuple) and len(value) == 2 and isinstance(value[1], tuple):
                value, (status, note) = value
            probes.append({"name": name, "status": status, "elapsed_ms": elapsed, "note": note})
            return value
        except Exception as exc:  # Graceful degradation: never leak unredacted tracebacks.
            elapsed = int((time.monotonic() - started) * 1000)
            probes.append({
                "name": name,
                "status": "error",
                "elapsed_ms": elapsed,
                "note": f"该采集项未成功完成（{type(exc).__name__}），其余项目继续",
            })
            return fallback

    # Pre-validate M2 parameters BEFORE running PowerShell or scanning disks (exit code 2, empty stdout).
    crash_days = validate_crash_days(getattr(args, "crash_days", 7))
    incident_at = validate_incident_at(getattr(args, "incident_at", None))
    deep_seconds = validate_deep_seconds(getattr(args, "deep_seconds", 5))
    lang = validate_lang(getattr(args, "lang", None))
    deep_enabled = bool(getattr(args, "deep", False))
    raw_log_arg = getattr(args, "log_path", None)
    extra_log_dir: str | None = None
    if raw_log_arg is not None:
        extra_log_dir = str(validate_log_path(raw_log_arg))
    raw_hint = getattr(args, "symptom_hint", None)
    symptom_hint: str | None = validate_symptom_hint(raw_hint) if raw_hint is not None else None

    official_snapshot_data: dict[str, Any] | None = None
    raw_official_snapshot_arg = getattr(args, "official_snapshot", None)
    if raw_official_snapshot_arg is not None:
        official_snapshot_data = load_official_snapshot(
            validate_official_snapshot_path(raw_official_snapshot_arg)
        )

    # Pre-validate explicit game path outside probe so invalid input exits with code 2 (not graceful fallback).
    explicit_path: str | None = None
    if args.game_path:
        explicit_path = str(validate_game_path(args.game_path))
        # validate_output_target rules for --output also checked early for game root; full check again after discovery.

    if goal is not None:
        if args.output:
            validate_output_target(args.output, game_root=explicit_path, steam_libraries=[], force=args.force,
                                   local_appdata=os.environ.get("LOCALAPPDATA") or "", fmt=args.format)
        data = quality_delivery(goal, **preferences, lang=lang, official_snapshot=official_snapshot_data,
                                game_version=getattr(args, "game_version", None),
                                hardware=collect_quality_hardware(),
                                settings=inspect_quality_settings(explicit_path, os.environ.get("LOCALAPPDATA")))
        return data

    raw_res = _probe(
        "system_cim_batch",
        lambda: collect_raw_cim(timeout=20.0),
        {"ok": False, "blocks": {}, "block_errors": {}, "error": "未获取"},
    )
    raw_blocks = raw_res.get("blocks") or {}
    block_errors = raw_res.get("block_errors") or {}
    if not raw_res.get("ok"):
        # Update probe status recorded for system_cim_batch to reflect failure/timeout.
        for p in probes:
            if p["name"] == "system_cim_batch":
                p["status"] = "timeout" if (raw_res.get("error") or "").find("超时") >= 0 else "error"
                p["note"] = raw_res.get("error") or "CIM 采集未返回数据"
    elif block_errors:
        for p in probes:
            if p["name"] == "system_cim_batch":
                p["status"] = "partial"
                p["note"] = f"{len(block_errors)} 个非关键信息子块未返回，已降级处理"

    system_info = _probe("os_memory_pagefile", lambda: build_system_info(raw_blocks), {})
    cpu_info = _probe(
        "cpu_info",
        lambda: build_cpu_info(raw_blocks),
        {"available": False, "name": None, "cores": None, "logical": None, "max_clock_mhz": None, "status": "unavailable"},
    )
    gpu_info = _probe("gpu_and_driver", lambda: build_gpu_info(raw_blocks), {})
    discovery = _probe(
        "game_path_discovery",
        lambda: discover_game_path(explicit_path=explicit_path, raw_blocks=raw_blocks),
        {"found": False, "source": None, "install_dir": None, "x6game_dir": None, "steam_libraries": [], "notes": ["路径发现未成功执行"]},
    )

    # Re-check output target safety early with discovered roots so exit code 2 happens before rendering work.
    local_appdata = os.environ.get("LOCALAPPDATA") or ""
    if args.output:
        validate_output_target(
            args.output,
            game_root=discovery.get("install_dir"),
            steam_libraries=discovery.get("steam_libraries"),
            force=args.force,
            no_redact=args.no_redact,
            local_appdata=local_appdata,
            fmt=args.format,
        )

    roots = dict(game_root=discovery.get("install_dir"), steam_libraries=discovery.get("steam_libraries"))
    if summary_out is not None:
        validate_output_target(summary_out, **roots, local_appdata=local_appdata, fmt="summary")
    previous = load_summary(compare_with, **roots) if compare_with is not None else None
    personal_cases = [load_summary(path, **roots) for path in case_paths]
    traces = load_monitors(files, incident_at=incident_at, **options, **roots)

    storage_info = _probe(
        "disk_space_ascii_media",
        lambda: inspect_path_and_storage(discovery.get("install_dir"), raw_blocks),
        {"install_dir": discovery.get("install_dir"), "media_type": "unknown"},
    )
    process_info = _probe(
        "overlay_processes",
        lambda: match_overlay_processes(raw_blocks),
        {"items": [], "scanned_process_count": 0, "note": "进程匹配未完成"},
    )
    runtime_libs = _probe(
        "runtime_libraries",
        lambda: build_runtime_report(raw_blocks),
        {"available": False, "reason": "运行库检测未执行", "vc_runtime": {}, "dotnet": {}, "system_dlls": [], "missing_critical": [], "status": "unavailable", "note": ""},
    )
    caches = _probe(
        "general_shader_cache_list",
        lambda: scan_shader_caches(
            local_appdata,
            discovery.get("steam_libraries"),
            program_data=os.environ.get("ProgramData") or None,
        ),
        [],
    )
    layout = _probe(
        "game_private_cache_metadata",
        lambda: inspect_game_layout(discovery.get("install_dir"), local_appdata=local_appdata),
        {"available": False, "reason": "私有缓存元数据检查未完成", "saved_dirs": [], "note": "仅展示元数据"},
    )
    game_config = _probe(
        "game_config_ini_readonly",
        lambda: inspect_game_config(discovery.get("install_dir"), local_appdata=local_appdata),
        {"available": False, "reason": "配置只读解析未完成", "read_only": True, "psoversion": {"values": {}}, "user_settings": {"values": {}}, "warnings": [], "note": ""},
    )

    snapshot = {
        "triage": triage_plan or {},
        "runtime_libs": runtime_libs,
        "system": system_info,
        "cpu": cpu_info,
        "gpu": gpu_info,
        "storage": storage_info,
        "processes": process_info,
        "shader_caches": caches,
        "game_layout": layout,
        "game_config": game_config,
        "game_discovery": discovery,
    }

    system_policy = _probe(
        "system_policy",
        lambda: build_system_policy({"system": system_info, "gpu": gpu_info}, raw_blocks=raw_blocks),
        {"available": False, "checks": [], "findings": [], "finding_count": 0, "registry_read_only": True, "note": "系统策略只读检查未完成"},
    )
    snapshot["system_policy"] = system_policy

    gpu_usage = _probe(
        "background_gpu_usage",
        lambda: collect_gpu_usage(raw_blocks),
        {"available": False, "reason": "GPU 占用采样未执行", "contention_detected": False, "top": [], "background_consumers": []},
    )
    snapshot["gpu_usage"] = gpu_usage
    links = load_official_links()
    official_issues = load_official_known_issues()

    # ---- M2 crash evidence collection, parsing, correlation & classification ----
    def _collect_events_safe() -> tuple[dict[str, Any], tuple[str, str]]:
        res = collect_crash_events(days=crash_days, timeout=20.0, **({"network": True} if network else {}))
        if res.get("ok"):
            n = len(res.get("events") or [])
            if lang == "en":
                return res, ("ok", f"Checked the last {crash_days} days. Events for review · {n}")
            return res, ("ok", f"检查最近 {crash_days} 天的记录，找到 {n} 条需要核对的事件。")
        if lang == "en":
            return res, ("error", "Windows events could not be read. Other checks continued.")
        return res, ("error", f"未能读取 Windows 事件，其他检查照常进行：{res.get('error') or '未知原因'}")

    raw_events = _probe("crash_events_query", _collect_events_safe, {"ok": False, "events": [], "error": "探针未执行"})
    history = stability_history(raw_events)

    if network:
        snapshot["network"] = local_network(raw_events, region, incident_at)

    def _collect_logs_safe() -> tuple[dict[str, Any], tuple[str, str]]:
        res = collect_log_sources(
            install_dir=discovery.get("install_dir"),
            local_appdata=local_appdata,
            extra_log_dir=extra_log_dir,
        )
        stats = res.get("stats") or {}
        st = res.get("status") if res.get("status") in ("ok", "partial", "not_found") else "partial"
        note = (
            f"找到日志 {stats.get('candidate_log_files', 0)} 个，读取 {stats.get('logs_read', 0)} 个、"
            f"CrashContext 读取 {stats.get('context_files_read', 0)} 个，找到转储文件 {stats.get('dump_files_meta_count', 0)} 个"
            f"，跳过 {stats.get('skipped_links', 0)} 个链接。"
            + ("达到读取上限，部分记录未读取。" if stats.get('truncated_by_budget') else "")
        )
        if lang == "en":
            note = (f"Logs found {stats.get('candidate_log_files', 0)}, read {stats.get('logs_read', 0)}. "
                    f"CrashContext files read {stats.get('context_files_read', 0)}, dumps found {stats.get('dump_files_meta_count', 0)}, "
                    f"links skipped {stats.get('skipped_links', 0)}."
                    + (" Some records exceeded the read limit." if stats.get('truncated_by_budget') else ""))
        return res, (st, note)

    raw_logs = _probe(
        "game_logs_and_crashes",
        _collect_logs_safe,
        {"status": "not_found", "logs": [], "contexts": [], "dumps": [], "stats": {}},
    )

    dump_structure = _probe(
        "dump_structure_parse",
        lambda: summarize_dump_files(raw_logs.get("dumps")),
        {"parsed_count": 0, "rejected_count": 0, "scanned_count": 0, "items": [], "rejected": [], "status": "not_found", "note": "转储结构解析未执行"},
    )

    def _ue_parse_safe() -> tuple[dict[str, Any], tuple[str, str]]:
        parsed = parse_ue_logs(raw_logs)
        st = parsed.get("status") if parsed.get("status") in ("ok", "partial") else "ok"
        note = f"解析 UE 日志 {parsed.get('log_files_scanned', 0)} 个，识别出错误 {len(parsed.get('signatures') or [])} 类"
        if lang == "en":
            note = f"UE logs parsed {parsed.get('log_files_scanned', 0)}, distinct errors {len(parsed.get('signatures') or [])}."
        if parsed.get("obfuscated_log_observed"):
            note += " Private _XYP_ encoding detected. No decoding attempted." if lang == "en" else "。检测到私有编码日志（_XYP_），未解码。"
        return parsed, (st, note)

    ue_parsed = _probe(
        "ue_log_parse",
        _ue_parse_safe,
        {"available": False, "status": "ok", "log_files_scanned": 0, "signatures": [], "obfuscated_log_observed": False},
    )

    def _crc_parse_safe() -> tuple[dict[str, Any], tuple[str, str]]:
        parsed = parse_crash_contexts(raw_logs.get("contexts"), raw_logs.get("dumps"))
        st = parsed.get("status") if parsed.get("status") in ("ok", "partial") else "ok"
        note = f"读取 CrashContext {parsed.get('context_count', 0)} 份，跳过不安全的 XML {parsed.get('rejected_unsafe_xml', 0)} 份"
        if lang == "en":
            note = f"CrashContext files read {parsed.get('context_count', 0)}, unsafe XML skipped {parsed.get('rejected_unsafe_xml', 0)}."
        return parsed, (st, note)

    crc_parsed = _probe(
        "crash_context_parse",
        _crc_parse_safe,
        {"available": False, "status": "ok", "context_count": 0, "rejected_unsafe_xml": 0, "signatures": []},
    )

    def _wer_scan_parse_safe() -> tuple[dict[str, Any], tuple[str, str]]:
        program_data = os.environ.get("ProgramData") or None
        wer_raw = collect_wer_files(program_data=program_data, local_appdata=local_appdata)
        parsed = parse_wer_reports(wer_raw)
        if isinstance(parsed, dict):
            parsed.setdefault("scan_stats", wer_raw.get("stats") or {})
        st = parsed.get("status") if parsed.get("status") in ("ok", "partial") else "ok"
        note = f"读取 Windows 错误报告 {parsed.get('reports_scanned', 0)} 份，保留相关 {parsed.get('kept_count', 0)} 份。"
        if lang == "en":
            note = f"Windows error reports read {parsed.get('reports_scanned', 0)}, relevant {parsed.get('kept_count', 0)}."
        return parsed, (st, note)

    wer_parsed = _probe(
        "wer_report_scan",
        _wer_scan_parse_safe,
        {"available": False, "status": "ok", "reports_scanned": 0, "signatures": []},
    )

    def _ev_parse_safe() -> tuple[dict[str, Any], tuple[str, str]]:
        parsed = parse_crash_events(raw_events, days=crash_days)
        note = (
            f"相关事件 {parsed.get('kept_count', len(parsed.get('signatures') or []))} 条，"
            f"排除无关事件 {parsed.get('filtered_unrelated_count', 0)} 条，异常关机事件 41 共 {parsed.get('kernel_power_41_count', 0)} 条"
        )
        if lang == "en":
            note = (f"Relevant events {parsed.get('kept_count', len(parsed.get('signatures') or []))}, "
                    f"unrelated {parsed.get('filtered_unrelated_count', 0)}, event 41 records {parsed.get('kernel_power_41_count', 0)}.")
        return parsed, ("ok" if raw_events.get("ok") else "partial", note)

    ev_parsed = _probe(
        "event_log_parse",
        _ev_parse_safe,
        {"available": False, "query_ok": False, "signatures": [], "kernel_power_41_count": 0, "filtered_unrelated_count": 0},
    )

    static_snapshot_for_correlator = dict(snapshot)

    def _correlate_safe() -> tuple[dict[str, Any], tuple[str, str]]:
        ce = correlate_evidence(
            ue_parsed,
            crc_parsed,
            wer_parsed,
            ev_parsed,
            static_snapshot_for_correlator,
            official_issues,
            symptom_hint=symptom_hint,
            window_minutes=10,
            links=links,
        )
        note = (
            f"合并相同报错后，共 {len(ce.get('signatures') or [])} 类（重复出现或有多个来源的记录 {ce.get('corroborated_signature_count', 0)} 组），"
            f"时间线上有 {len(ce.get('timeline') or [])} 条记录，相关官方说明 {len(ce.get('official_issue_matches') or [])} 条"
        )
        if lang == "en":
            note = (f"Distinct errors {len(ce.get('signatures') or [])}, corroborated {ce.get('corroborated_signature_count', 0)}, "
                    f"timeline entries {len(ce.get('timeline') or [])}, related notices {len(ce.get('official_issue_matches') or [])}.")
        return ce, ("ok", note)

    crash_evidence = _probe("crash_correlator", _correlate_safe, _empty_crash_evidence())
    if isinstance(crash_evidence.get("dumps_metadata"), dict):
        crash_evidence["dumps_metadata"]["structure"] = dump_structure
    snapshot["crash_evidence"] = crash_evidence

    official_verification = build_official_verification(
        official_snapshot_data,
        load_tier_map(),
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        player_version=(test or {}).get("game_version"),
    )
    snapshot["official_verification"] = official_verification

    top_reasons = _probe(
        "blame_ranker_top3",
        lambda: rank_top_reasons(snapshot, top_n=3),
        [],
    )
    advice_summary = build_advice_summary(top_reasons, links)
    snapshot["top_reasons"] = top_reasons

    crash_classification = _probe(
        "crash_classification",
        lambda: classify_crash_dimensions(snapshot),
        _empty_classification(),
    )
    snapshot["crash_classification"] = crash_classification

    quality_budget = _probe(
        "quality_budget",
        lambda: build_quality_budget(snapshot, load_tier_map()),
        {"status": "insufficient", "notes": ["档位预算对照未完成"]},
    )
    snapshot["quality_budget"] = quality_budget

    device_card = _probe(
        "device_card",
        lambda: build_device_card(snapshot, quality_budget, load_tier_map()),
        {"available": False, "summary_line": "未获取到设备信息"},
    )

    guide_cards = _probe(
        "guide_cards",
        lambda: build_guide_cards(snapshot, links),
        [],
    )

    triage_result: dict[str, Any] | None = None
    if triage_plan is not None:
        triage_result = _probe(
            "triage_refine",
            lambda: triage_planner.refine(triage_plan, snapshot),
            dict(triage_plan),
        )

    if seconds is not None or deep_enabled:
        stop = system_incident(symptom_hint, validate_answers(getattr(args, "answer", None)))
        pre = build_analysis({"crash_evidence": crash_evidence, "input": {"system_stop": stop},
                              "stability_history": history, "observations": {"stability": flags},
                              "triage": triage_result}, incident_at=incident_at)
        if pre["scope"].get("system_stop") or pre["scope"].get("fatal_hardware_error"):
            skip_reasons["deep_sampling"] = skip_reasons["monitor_sampling"] = (
                "Pause testing after a system incident." if lang == "en" else "发现系统严重异常，暂停采样和复测。")
    if seconds is not None:
        def _capture():
            profile = (collect_sensors(monitor_source, seconds, incident_at=incident_at)
                       if monitor_source in ("lhm", "ohm") else collect_live(seconds))
            count = profile["sample_count"]
            note = f"Timed samples: {count}" if lang == "en" else f"限时监测获得 {count} 组有效样本"
            return profile, ("ok" if count else "unavailable", note)

        live = _probe("monitor_sampling", _capture, None)
        if live:
            traces.append(live)
    if deep_enabled:
        deep_profile = _probe(
            "deep_sampling",
            lambda: collect_deep_profile(deep_seconds),
            {"enabled": True, "status": "error", "duration_sec": deep_seconds, "sample_count": 0, "counters": [], "findings": [], "note": "深挖采样未执行"},
        )
    else:
        deep_profile = {
            "enabled": False,
            "status": "disabled",
            "duration_sec": 0,
            "sample_count": 0,
            "counters": [],
            "findings": [],
            "note": "本次没有采集实时性能数据。",
        }

    report = {
        "schema_version": SCHEMA_VERSION,
        "skill_version": SKILL_VERSION,
        "mode": MODE,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "redaction": {
            "applied": not args.no_redact,
            "forced_on_markdown": True,
            "policy": "默认对用户名、用户路径、游戏安装目录原路径、Steam 库原路径、SteamID64、邮箱、32位十六进制ID、IP、MAC、GUID、SID、设备实例序列号脱敏；Markdown 报告始终强制脱敏",
        },
        "write_policy": {
            "default_zero_write": True,
            "game_directory_modified": False,
            "caches_cleaned": False,
            "registry_or_system_policy_modified": False,
            "output_markdown_requested": bool(args.output),
            "summary_requested": summary_out is not None,
            "diagnostic_never_invokes_clean_cache": True,
            "m1_cleaning_requires_separate_cli_and_confirm_token": True,
            "note": ("默认不保存。开启健康档案后自动保存本机脱敏摘要，本次可跳过。单独导出需指定位置，清理缓存另行确认。"
                     if lang != "en" else "Saving is off by default. Opt-in history saves redacted local summaries unless skipped. "
                     "Exports require a destination. Cache cleanup requires separate confirmation."),
        },
        "game_discovery": discovery,
        "system": system_info,
        "cpu": cpu_info,
        "gpu": gpu_info,
        "storage": storage_info,
        "processes": process_info,
        "shader_caches": caches,
        "game_layout": layout,
        "runtime_libs": runtime_libs,
        "game_config": game_config,
        "system_policy": system_policy,
        "gpu_usage": gpu_usage,
        "quality_budget": quality_budget,
        "device_card": device_card,
        "official_verification": official_verification,
        "deep_profile": deep_profile,
        "lang": lang,
        "i18n": {
            "lang": lang,
            "supported": list(SUPPORTED_LANGS),
            "catalog_dir": "assets",
            "catalog_keys": len(load_catalog(DEFAULT_LANG)),
            "missing": catalog_completeness(lang)["missing"],
            "extra": catalog_completeness(lang)["extra"],
            "evidence_text_policy": "日志与证据摘录保持原文，不翻译",
        },
        "top_reasons": top_reasons,
        "advice_summary": advice_summary,
        "crash_classification": crash_classification,
        **({"triage": triage_result} if triage_result is not None else {}),
        "crash_evidence": crash_evidence,
        "guide_cards": guide_cards,
        "official_known_issues": official_issues,
        "probes": probes,
        "input": {
            "crash_days": crash_days,
            **({"choose_incident": True} if choose_incident else {}),
            "incident_at": incident_at,
            "extra_log_path_supplied": bool(extra_log_dir),
            "symptom_hint_supplied": bool(symptom_hint),
            "system_stop": (system_incident(symptom_hint, validate_answers(getattr(args, "answer", None)))
                            or bool(set(flags) & {"bsod", "reboot", "power_loss"})),
            "deep_enabled": deep_enabled,
            "deep_seconds": deep_seconds if deep_enabled else 0,
            "lang": lang,
            "official_snapshot_supplied": official_snapshot_data is not None,
        },
        "scope_notice": {
            "covered": ("设备配置、驱动、系统设置、后台程序、游戏日志、崩溃记录和 Windows 事件。"
                        "只读取游戏配置和转储文件中的指定信息。实际完成的项目见检查记录。" if lang != "en" else
                        "Hardware, drivers, system settings, background apps and game and Windows records. "
                        "Only selected fields are read from game settings and dumps. See the check results for coverage."),
            "not_covered": ("本次只读诊断不读取转储中的内存内容，不修改游戏文件、注册表或系统设置，不接触反作弊，"
                            "不安装软件、关闭程序或上传日志。修复和缓存管理另行确认。" if lang != "en" else
                            "No dump memory access, game edits, system changes, anti-cheat access, software installation, "
                            "process termination or log uploads. Repairs and cache changes require separate confirmation."),
        },
    }
    report["stability_history"] = history
    if flags or case:
        report["observations"] = {}
        if flags:
            report["observations"]["stability"] = sorted(flags)
        if case:
            report["observations"]["case"] = case
    if network:
        report["network"] = snapshot["network"]
    if has_monitor:
        report["monitoring"] = traces
    if performance_goal:
        report["performance_goal"] = performance_goal
    report["reference_review"] = review_references(
        official_snapshot_data, official_verification, branch=(triage_result or {}).get("branch"),
        game_version=(test or {}).get("game_version"), adapter=primary_gpu_adapter(report))
    if test:
        report["test_info"] = test
    report = align_graphics_advice(prioritize_retest(ensure_decision(report, lang), previous))
    # A broad scan may include unrelated older faults. Keep technical suggestions
    # within the reviewed incident plan, including after a retest.
    plan = report["repair_plan"]
    current_ids = {row["id"] for row in plan["agent"] + plan["manual"]}
    if triage_result:
        planned = (report.get("triage") or {}).get("actions_planned", [])
        report["triage"] = dict(report["triage"], actions_planned=[key for key in planned if key in current_ids])
        report["knowledge"] = knowledge_for(report, personal_cases)
    if getattr(args, "emit_actions", False):
        def _build_actions_safe() -> dict[str, Any]:
            action_set = build_actions(report, triage_result, current_ids=current_ids)
            action_set["restart_gate"] = build_restart_gate(action_set.get("items") or [])
            return action_set

        actions_result = _probe(
            "action_catalog",
            _build_actions_safe,
            {
                "schema_version": "m4.actions.v1",
                "execution_owner": "executing_agent_decides",
                "positioning": "candidate_reference_only",
                "skill_never_executes": True,
                "auto_restart_allowed": False,
                "count": 0,
                "items": [],
                "note": "动作清单生成失败；诊断其余部分不受影响",
            },
        )
        gate = actions_result.get("restart_gate")
        restart_gate = gate if isinstance(gate, dict) else build_restart_gate([])
        report["actions"] = actions_result
        report["restart_gate"] = restart_gate
        report["support_bundle"] = _probe(
            "support_bundle",
            lambda: build_support_bundle(report),
            {"available": False, "note": "客服材料清单生成失败；不影响诊断结论"},
        )
    return safety_context(report)


def _plan_triage(args: argparse.Namespace) -> dict[str, Any]:
    """Validate triage inputs and build the pre-collection plan (may raise ValidationError)."""
    symptom = validate_symptom(getattr(args, "symptom", None))
    answers = validate_answers(getattr(args, "answer", None))
    raw_hint = getattr(args, "symptom_hint", None)
    hint = validate_symptom_hint(raw_hint) if raw_hint is not None else None
    return triage_planner.plan(symptom, hint, answers, bool(getattr(args, "deep", False)), getattr(args, "scenario", None))


def _empty_crash_evidence() -> dict[str, Any]:
    return {
        "evidence_available": False,
        "corroborated_signature_count": 0,
        "window_minutes": 10,
        "sources_summary": {},
        "signatures": [],
        "adapter_runtime_info": None,
        "memory_budget": None,
        "vram_over_subscription": None,
        "driver_comparison": None,
        "driver_changed_since_log": None,
        "timeline": [],
        "clusters": [],
        "latest_relevant_event_utc": None,
        "official_issue_matches": [],
        "symptom_hints_matched": [],
        "dumps_metadata": {"count": 0, "total_mb": 0.0, "latest_mtime_utc": None},
        "context_excerpts_summary": [],
        "crash_context_insights": None,
        "privacy_and_time_notes": ["M2 证据关联探针未成功完成，详见探针执行审计章节。"],
    }


def _empty_classification() -> dict[str, Any]:
    order = ["gpu_crash", "cache_corruption", "resource_exhaustion", "init_failure", "scene_or_version_issue", "system_policy"]
    labels = {
        "gpu_crash": "GPU 崩溃",
        "cache_corruption": "着色器、管线或资源读取异常",
        "resource_exhaustion": "资源耗尽",
        "init_failure": "初始化失败",
        "scene_or_version_issue": "场景或版本问题",
        "system_policy": "系统与驱动策略",
    }
    return {
        "dimensions": {
            k: {
                "label": labels[k],
                "score": 0,
                "level": "none",
                "level_label": "无直接信号",
                "matched_signals": [],
                "signature_rule_ids": [],
                "corroborated_signal_count": 0,
            }
            for k in order
        },
        "dimension_order": list(order),
        "leading_dimension": None,
        "leading_dimension_label": None,
        "classification_status": "insufficient_evidence",
        "threshold_score": 40,
        "basis_note": "static_env_only（崩溃维度分类探针未完成，仅静态环境参考）。",
    }


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    try:
        validate_format_and_redact(args.format, args.output, args.no_redact)
        report = run_diagnostic(args)
    except ValidationError as exc:
        print(f"参数校验失败：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        safe_msg = Redactor().redact(f"{type(exc).__name__}: {exc}")
        print(f"诊断流程发生未预期错误：{safe_msg}", file=sys.stderr)
        return 3

    try:
        links = load_official_links()
        lang = validate_lang(getattr(args, "lang", None))
        if args.format == "json" and args.no_redact:
            output_obj = report
        else:
            redactor = Redactor(
                game_root=report.get("game_discovery", {}).get("install_dir") or args.game_path,
                steam_libraries=report.get("game_discovery", {}).get("steam_libraries"),
                local_appdata=os.environ.get("LOCALAPPDATA") or "",
            )
            output_obj = redactor.redact_data(report)

        if not (args.no_history or args.no_redact or args.no_triage or args.compare_summaries or args.feedback_for
                or args.quality_compare or args.update_check or "incident_choices" in output_obj.get("analysis", {})):
            from scripts.health_history import active_entries
            from scripts.update_check import review_delivery
            output_obj = review_delivery(output_obj, active_entries())
        if args.format == "json":
            text = json.dumps(output_obj, ensure_ascii=False, indent=2)
        elif args.format == "html":
            text = render_html_report(output_obj, links, lang=lang)
        else:
            text = render_markdown_report(output_obj, links, lang=lang)

        written_path = None
        if args.output:
            local_appdata = os.environ.get("LOCALAPPDATA") or ""
            validated_target = validate_output_target(
                args.output,
                game_root=report.get("game_discovery", {}).get("install_dir") or args.game_path,
                steam_libraries=report.get("game_discovery", {}).get("steam_libraries"),
                force=args.force,
                local_appdata=local_appdata,
                fmt=args.format,
            )
            written_path = write_report_file(
                validated_target,
                text,
                force=args.force,
                game_root=report.get("game_discovery", {}).get("install_dir") or args.game_path,
                steam_libraries=report.get("game_discovery", {}).get("steam_libraries"),
                local_appdata=local_appdata,
                fmt=args.format,
            )
            # stderr 仅输出给用户本机终端（不写入报告文件），显示真实本地路径以便用户定位文件
            kind = {"html": "HTML 交互报告", "markdown": "Markdown 报告", "json": "JSON 报告"}[args.format]
            print(f"已导出脱敏 {kind}：{written_path}", file=sys.stderr)

        if args.summary_out is not None:
            export_summary(output_obj, args.summary_out, game_root=report.get("game_discovery", {}).get("install_dir") or args.game_path,
                           steam_libraries=report.get("game_discovery", {}).get("steam_libraries"))
            print("已按本次选择另存脱敏摘要。下次对比时请指定这个文件。", file=sys.stderr)
        sys.stdout.write(text)
        if not text.endswith("\n"):
            sys.stdout.write("\n")
        sys.stdout.flush()
        if not (args.no_history or args.no_redact or args.no_triage or args.compare_summaries
                or "incident_choices" in output_obj.get("analysis", {})):
            from scripts.health_history import save_completed
            notice = save_completed(output_obj)
            if notice:
                print(notice, file=sys.stderr)

        non_ok = [p["name"] for p in report.get("probes", []) if p.get("status") not in ("ok", "not_found")]
        if non_ok:
            print(f"有 {len(non_ok)} 项检查未完成或已跳过，详见报告中的检查记录。", file=sys.stderr)
        return 0
    except ValidationError as exc:
        print(f"参数校验失败：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        safe_msg = Redactor().redact(f"{type(exc).__name__}: {exc}")
        print(f"报告输出失败：{safe_msg}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
