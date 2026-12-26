"""Pure signature rules, relevance filters, and symptom-hint tag mapping for M2.

Pure-function module: NO file, directory, subprocess, or network I/O, and inputs
are never mutated. Every rule's evidence_level follows the three-tier taxonomy.
"""

from __future__ import annotations

import re
from typing import Any

EVIDENCE_OFFICIAL = "官方确认"
EVIDENCE_COMMUNITY = "社区高频"
EVIDENCE_INFERENCE = "技术推断"

CATEGORY_ORDER = (
    "gpu_crash",
    "cache_corruption",
    "resource_exhaustion",
    "init_failure",
    "scene_or_version_issue",
    "system_policy",
)

CATEGORY_LABELS = {
    "gpu_crash": "GPU 崩溃（Device Removed / 超时 / 驱动重置）",
    "cache_corruption": "缓存或资源包损坏（着色器编译失败 / Pak 读取异常）",
    "resource_exhaustion": "资源不足（内存/显存耗尽或超额换页）",
    "init_failure": "初始化失败（运行库位数错配 / DLL 缺失 / 登录初始化）",
    "scene_or_version_issue": "光线追踪 / 特定场景关卡 / 官方版本已知问题",
    "system_policy": "系统与驱动策略（驱动黑名单提示 / 软渲染回退 / TDR 与页面文件策略）",
}

# Relevance to Infinity Nikki (process/exe/project name) and GPU driver context.
GAME_NAME_RE = re.compile(r"(?:x6game|infinity\s*nikki)", re.IGNORECASE)
GPU_DRIVER_HINT_RE = re.compile(
    r"(?:nvlddmkm|nvwgf2umx|amdkmdag|atikmdag|igdkmd\w*|livekernelevent|video_tdr_|video_engine_timeout)",
    re.IGNORECASE,
)

# Anti-cheat executable / service / module names to exclude at app/module level.
AC_APP_OR_MODULE_RE = re.compile(
    r"(?:easyanticheat|battleye|beservice|xigncode|anticheat[_\-\s]*(?:service|setup|client))",
    re.IGNORECASE,
)

GPU_DRIVER_MODULE_RE = re.compile(
    r"^(?:nvlddmkm|nvwgf2umx\w*|amdkmdag|amdxc64|amdxx\d+|atikmdag|igdkmd\w*|igd12umd64|igd10iumd64)\.(?:sys|dll)$",
    re.IGNORECASE,
)


RULES: list[dict[str, Any]] = [
    # --- gpu_crash ---
    {
        "rule_id": "dxgi_device_removed",
        "category": "gpu_crash",
        "title": "DXGI_ERROR_DEVICE_REMOVED（GPU 设备移除）",
        "pattern": r"DXGI_ERROR_DEVICE_REMOVED|\b0x0*887a0005\b",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 40,
        "source_link_key": "ms_dxgi_error_doc",
    },
    {
        "rule_id": "gpu_crashed_d3d_removed_text",
        "category": "gpu_crash",
        "title": "GPU Crashed or D3D Device Removed 关键日志",
        "pattern": r"GPU Crashed or D3D Device Removed",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 40,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
    {
        "rule_id": "dxgi_device_hung",
        "category": "gpu_crash",
        "title": "DXGI_ERROR_DEVICE_HUNG（GPU 设备挂起）",
        "pattern": r"DXGI_ERROR_DEVICE_HUNG|\b0x0*887a0006\b",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 36,
        "source_link_key": "ms_dxgi_error_doc",
    },
    {
        "rule_id": "dxgi_device_reset",
        "category": "gpu_crash",
        "title": "DXGI_ERROR_DEVICE_RESET（设备重置，需排查其他并发应用）",
        "pattern": r"DXGI_ERROR_DEVICE_RESET|\b0x0*887a0007\b",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 32,
        "source_link_key": "ms_com_dxgi_error_zh",
    },
    {
        "rule_id": "dxgi_driver_internal_error",
        "category": "gpu_crash",
        "title": "DXGI_ERROR_DRIVER_INTERNAL_ERROR（显卡驱动内部错误）",
        "pattern": r"DXGI_ERROR_DRIVER_INTERNAL_ERROR|\b0x0*887a0020\b",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 32,
        "source_link_key": "ms_dxgi_error_doc",
    },
    {
        "rule_id": "livekernel_141",
        "category": "gpu_crash",
        "title": "LiveKernelEvent 0x141（VIDEO_ENGINE_TIMEOUT_DETECTED 显示引擎超时）",
        "pattern": r"VIDEO_ENGINE_TIMEOUT_DETECTED|\bLiveKernelEvent\b[^\n]{0,120}?\b0*141\b",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 34,
        "source_link_key": "ms_live_dump_0x141_doc",
    },
    {
        "rule_id": "livekernel_117",
        "category": "gpu_crash",
        "title": "LiveKernelEvent 0x117（VIDEO_TDR_TIMEOUT_DETECTED 显示驱动超时）",
        "pattern": r"VIDEO_TDR_TIMEOUT_DETECTED|\bLiveKernelEvent\b[^\n]{0,120}?\b0*117\b",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 32,
        "source_link_key": "ms_live_dump_0x117_doc",
    },
    {
        "rule_id": "display_driver_timeout_4101",
        "category": "gpu_crash",
        "title": "显示器驱动程序停止响应并已恢复（Display 4101 / TDR 恢复）",
        "pattern": r"显示器驱动程序[^\n]{0,80}已停止响应|display driver \S+ stopped responding|已停止响应，并且已恢复|has stopped responding and has recovered",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 30,
        "source_link_key": "ms_live_dump_codes_ref",
    },
    {
        "rule_id": "gpu_driver_kernel_module",
        "category": "gpu_crash",
        "title": "故障涉及显卡内核驱动模块（nvlddmkm / amdkmdag / igdkmd 等）",
        "pattern": r"\b(?:nvlddmkm|amdkmdag|atikmdag|igdkmd64|igdkmdnd64)\.sys\b",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 22,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
    # --- cache_corruption ---
    {
        "rule_id": "shader_compile_failure",
        "category": "cache_corruption",
        "title": "着色器编译失败（Shader compilation failed）",
        "pattern": r"Shader compilation failed|Failed to compile shader|LogShaderCompilers[^\n]{0,80}(?:Error|Fatal)[^\n]{0,100}fail",
        "evidence_level": EVIDENCE_COMMUNITY,
        "weight": 34,
        "source_link_key": "game_help_official",
    },
    {
        "rule_id": "pso_creation_failure",
        "category": "cache_corruption",
        "title": "PSO / 图形管线状态创建失败",
        "pattern": r"CreateGraphicsPipelineState[^\n]{0,120}(?:fail|error)|PSO[^\n]{0,40}(?:creat\w+|compil\w+)[^\n]{0,40}fail|Failed to create[^\n]{0,60}PipelineState|PipelineState[^\n]{0,40}creation failed",
        "evidence_level": EVIDENCE_COMMUNITY,
        "weight": 32,
        "source_link_key": "game_help_official",
    },
    {
        "rule_id": "pak_iostore_corruption",
        "category": "cache_corruption",
        "title": "资源包读取/校验异常（LogPakFile / LogIoStore 错误锚点）",
        "pattern": r"Log(?:PakFile|IoStore)[^\n]{0,200}(?:corrupt\w*|hash\s+mismatch|signature\s+mismatch|read\s+(?:error|failed)|invalid\s+(?:pak|chunk|data)|CRC\s+mismatch)",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 38,
        "source_link_key": "steam_verify_integrity",
    },
    # --- resource_exhaustion ---
    {
        "rule_id": "out_of_memory_explicit",
        "category": "resource_exhaustion",
        "title": "显式内存/显存耗尽错误（Out of memory / E_OUTOFMEMORY）",
        "pattern": r"\bOut of memory\b|\bOutOfMemory\b|\bE_OUTOFMEMORY\b|DXGI_ERROR_OUT_OF_MEMORY|Memory allocation failed|Failed to allocate[^\n]{0,40}memory|内存不足|显存不足",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 40,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
    {
        "rule_id": "vram_budget_pressure",
        "category": "resource_exhaustion",
        "title": "显存用量超出日志中的预算（换页压力线索）",
        "pattern": r"$^",  # synthesized from structured budget fields, never bare regex matched
        "evidence_level": EVIDENCE_INFERENCE,
        "weight": 28,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
    {
        "rule_id": "ue_gpucrash_context_marker",
        "category": "gpu_crash",
        "title": "UE CrashContext 官方分类标记 CrashType=GPUCrash",
        "pattern": r"$^",  # synthesized from structured CrashType == GPUCrash
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 30,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
    {
        "rule_id": "crashcontext_oom_flag",
        "category": "resource_exhaustion",
        "title": "UE CrashContext 判定内存溢出（MemoryStats.bIsOOM=1）",
        "pattern": r"$^",  # synthesized from structured MemoryStats.bIsOOM
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 40,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
    {
        "rule_id": "low_free_ram_pressure",
        "category": "resource_exhaustion",
        "title": "崩溃瞬间物理内存可用余量极低（低于总量 8%）",
        "pattern": r"$^",  # synthesized from structured MemoryStats.AvailablePhysical
        "evidence_level": EVIDENCE_INFERENCE,
        "weight": 24,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
    # --- init_failure ---
    {
        "rule_id": "status_invalid_image_format_c000007b",
        "category": "init_failure",
        "title": "0xC000007B（STATUS_INVALID_IMAGE_FORMAT，常见于运行库位数错配）",
        "pattern": r"\b0x0*c000007b\b|\bc000007b\b|STATUS_INVALID_IMAGE_FORMAT",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 40,
        "source_link_key": "ms_c000007b_diag_blog",
    },
    {
        "rule_id": "dll_not_found_or_missing_runtime",
        "category": "init_failure",
        "title": "运行库 / DirectX DLL 缺失或加载失败（VCRUNTIME / MSVCP / d3dcompiler 等）",
        "pattern": (
            r"(?:VCRUNTIME\d+(?:_\d+)?\.dll|MSVCP\d+(?:_\d+)?\.dll|d3dcompiler_\d+\.dll|xinput\w*\.dll|xaudio\w*\.dll|d3dx\d+_\d+\.dll)"
            r"[^\n]{0,80}(?:not found|missing|cannot be found|丢失|找不到|无法找到)"
            r"|(?:not found|missing|cannot find|无法找到|丢失)[^\n]{0,80}"
            r"(?:VCRUNTIME\d+|MSVCP\d+|d3dcompiler_|xinput|xaudio|d3dx)\w*\.dll"
            r"|STATUS_DLL_NOT_FOUND|\b0x0*c0000135\b"
        ),
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 36,
        "source_link_key": "ms_vc_redist_official_doc",
    },
    {
        "rule_id": "image_hash_or_checksum_error",
        "category": "init_failure",
        "title": "映像哈希/校验不匹配（0xC000012F / 0xC0000428 / 0xC0000221）",
        "pattern": r"\b0x0*c000012f\b|\b0x0*c0000428\b|\b0x0*c0000221\b|STATUS_INVALID_IMAGE_NOT_MZ|STATUS_INVALID_IMAGE_HASH|STATUS_IMAGE_CHECKSUM_MISMATCH",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 30,
        "source_link_key": "ms_ntstatus_erref_doc",
    },
    {
        "rule_id": "login_init_failure_text",
        "category": "init_failure",
        "title": "登录初始化失败 / 登录或初始化异常文本",
        "pattern": r"登录初始化失败|Failed to initialize[^\n]{0,40}(?:login|online|sdk)|(?:login|online)[^\n]{0,30}initialization failed",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 30,
        "source_link_key": "game_1_5_statement",
    },
    # --- scene_or_version_issue ---
    {
        "rule_id": "raytracing_error_signature",
        "category": "scene_or_version_issue",
        "title": "光线追踪相关错误与崩溃同行信号",
        "pattern": (
            r"(?:RayTracing|PathTracing|光线追踪|光追)[^\n]{0,100}(?:Error|Fatal|Failed|Crash|崩溃|闪退)"
            r"|(?:Error|Fatal|Failed)[^\n]{0,100}(?:RayTracing|PathTracing)"
        ),
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 32,
        "source_link_key": "game_1_0_patch_notes",
    },
    {
        "rule_id": "application_hang",
        "category": "scene_or_version_issue",
        "title": "Windows 记录到游戏无响应（AppHang）",
        "pattern": r"\bAppHang(?:B1|XProcB1|Transient)?\b|Application Hang 1002",
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 0,  # A symptom, never proof of a scene bug or graphics failure.
        "source_link_key": None,
    },
    # --- system_policy: WHEA hardware error records (M4/T4) ---
    {
        "rule_id": "whea_corrected_hardware_error",
        "category": "system_policy",
        "title": "WHEA 记录的硬件错误（已更正/已恢复）",
        "pattern": (
            r"\bcorrected\s+(?:hardware|machine\s*check)\s+error"
            r"|a\s+corrected\s+hardware\s+error\s+has\s+occurred"
            r"|已更正的(?:硬件|计算机检查)错误|已修正的硬件错误"
        ),
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 26,
        "source_link_key": "ms_whea_doc",
    },
    {
        "rule_id": "whea_fatal_hardware_error",
        "category": "system_policy",
        "title": "WHEA 记录的硬件错误（致命/无法更正）",
        "pattern": (
            r"fatal\s+hardware\s+error"
            r"|uncorrectable\s+(?:hardware|machine\s*check)\s+error"
            r"|致命硬件错误|严重硬件错误|无法更正的硬件错误|硬件错误.{0,10}(?:致命|无法恢复)"
        ),
        "evidence_level": EVIDENCE_OFFICIAL,
        "weight": 40,
        "source_link_key": "ms_whea_doc",
    },
    # --- system_policy (M4/T8) ---
    {
        "rule_id": "engine_driver_blacklist_notice",
        "category": "system_policy",
        "title": "引擎提示显卡驱动版本不受支持 / 需更新（驱动黑名单提示）",
        "pattern": (
            r"(?:gpu\s+|graphics\s+)?driver[^\n]{0,60}(?:is\s+)?(?:outdated|too\s+old|no\s+longer\s+supported"
            r"|below\s+the\s+(?:minimum|required)|not\s+supported|update\s+required)"
            r"|(?:显卡|显示)?驱动[^\n]{0,40}(?:版本过低|不受支持|需要更新|请更新)"
        ),
        "evidence_level": EVIDENCE_INFERENCE,
        "weight": 28,
        "source_link_key": "game_help_official",
    },
    {
        "rule_id": "wrong_adapter_software_rendering",
        "category": "system_policy",
        "title": "画面回退到软件渲染或核显（Microsoft Basic Render Driver / WARP）",
        "pattern": (
            r"Microsoft\s+Basic\s+Render\s+Driver"
            r"|\bWARP\b[^\n]{0,40}(?:adapter|device|render)"
            r"|software\s+(?:rasterizer|rendering)[^\n]{0,40}(?:fallback|used|only)"
        ),
        "evidence_level": EVIDENCE_INFERENCE,
        "weight": 26,
        "source_link_key": "epic_gpu_crash_guide_en",
    },
]

_RULES_BY_ID: dict[str, dict[str, Any]] = {r["rule_id"]: r for r in RULES}
_COMPILED_CACHE: list[tuple[dict[str, Any], re.Pattern[str]]] | None = None


def get_rule(rule_id: str) -> dict[str, Any] | None:
    return _RULES_BY_ID.get(rule_id)


def _compiled() -> list[tuple[dict[str, Any], re.Pattern[str]]]:
    global _COMPILED_CACHE
    if _COMPILED_CACHE is None:
        _COMPILED_CACHE = [
            (r, re.compile(r["pattern"], flags=re.IGNORECASE))
            for r in RULES
            if r["pattern"] != r"$^"
        ]
    return _COMPILED_CACHE


def find_rules_in_text(text: str) -> list[dict[str, Any]]:
    """Return all rules matching text (pure, deterministic RULES order)."""
    if not text:
        return []
    out = []
    for rule, pat in _compiled():
        if pat.search(text):
            out.append(rule)
    return out


def livekernel_code_rule(code_str: str | None) -> dict[str, Any] | None:
    """Map a WER LiveKernelEvent Sig[0] hex string (e.g. '141', '0x141', '117') to its rule."""
    if not code_str:
        return None
    s = str(code_str).strip().lower()
    if s.startswith("0x"):
        s = s[2:]
    s = s.lstrip("0") or "0"
    if s == "141":
        return _RULES_BY_ID["livekernel_141"]
    if s == "117":
        return _RULES_BY_ID["livekernel_117"]
    return None


def build_source_signatures(raw_hits: list[dict[str, Any]], max_excerpts: int = 3) -> list[dict[str, Any]]:
    """Aggregate (rule, excerpt, ts_utc, source_path, source_label, source_type) hits per rule.

    Each raw_hits item is a dict:
      {rule, excerpt, ts_utc, source_path, source_label, source_type}
    Output items are pure JSON-serializable dicts with consistent schema across sources.
    """
    buckets: dict[str, dict[str, Any]] = {}
    for hit in raw_hits:
        rule = hit["rule"]
        rid = rule["rule_id"]
        ts = hit.get("ts_utc") or None
        ex = (hit.get("excerpt") or "").strip()
        if len(ex) > 320:
            ex = ex[:317] + "..."
        b = buckets.get(rid)
        if b is None:
            b = {
                "rule_id": rid,
                "category": rule["category"],
                "title": rule["title"],
                "evidence_level": rule["evidence_level"],
                "weight": rule["weight"],
                "source_link_key": rule.get("source_link_key"),
                "count": 0,
                "first_seen_utc": ts,
                "last_seen_utc": ts,
                "excerpts": [],
                "sources": [],
            }
            buckets[rid] = b
        b["count"] += 1
        if ts:
            if b["first_seen_utc"] is None or ts < b["first_seen_utc"]:
                b["first_seen_utc"] = ts
            if b["last_seen_utc"] is None or ts > b["last_seen_utc"]:
                b["last_seen_utc"] = ts
        if ex and ex not in b["excerpts"] and len(b["excerpts"]) < max_excerpts:
            b["excerpts"].append(ex)
        sp = hit.get("source_path") or ""
        sl = hit.get("source_label") or source_short_label(hit.get("source_type") or "")
        stype = hit.get("source_type") or "unknown"
        src_entry = {"source_type": stype, "source_path": sp, "source_label": sl}
        if src_entry not in b["sources"] and len(b["sources"]) < 3:
            b["sources"].append(src_entry)
    return [buckets[k] for k in sorted(buckets.keys())]


def source_short_label(source_type: str) -> str:
    return {
        "ue_log": "UE 运行日志",
        "crash_context": "CrashContext 崩溃上下文",
        "wer": "Windows 错误报告（WER）",
        "event_log": "Windows 事件日志",
    }.get(source_type, source_type)


# Structured symptom hint tags (raw hint string is NEVER returned or logged in reports).
SYMPTOM_HINT_RULES: list[tuple[str, str, str]] = [
    ("raytracing", "提示涉及光线追踪（光追/RayTracing）", r"光线追踪|光追|ray\s*tracing|raytracing|lumen"),
    ("login_init", "提示涉及登录或初始化失败", r"登录|初始化失败|init\s*fail"),
    ("loading_percent", "提示卡加载进度/百分比或着色器编译阶段", r"卡\s*在|加载|百分比|\d{1,3}\s*%|编译|着色器"),
    ("scene_transition", "提示传送、切换场景或进出特定区域时发生", r"传送|切场景|切图|进图|区域切换|进出.*(?:区域|场景|地图)"),
    ("specific_level", "提示与特定关卡、奇想星或特定区域相关", r"奇想星|停电大抢救|星海|无忧岛|无题之地|关卡"),
    ("launch_immediate_exit", "提示启动即退出/打不开游戏", r"启动.*(?:闪退|退出|打不开)|打不开|一点.*就退|双击.*退"),
    ("after_game_update", "提示游戏版本更新后出现", r"游戏更新|版本更新|更新游戏|更新后.*(?:闪退|崩)|维护后"),
    ("after_driver_update", "提示更新显卡驱动后出现", r"更新驱动|升级驱动|换驱动|新驱动|驱动更新|更新显卡驱动"),
    ("device_removed_text", "提示弹窗/提示包含 Device Removed 或 GPU Crashed", r"device\s*removed|gpu\s*crashed|设备已移除|设备丢失|dxgi_error"),
    ("out_of_memory_text", "提示显存/内存不足或 Out of memory", r"显存不足|内存不足|out\s*of\s*memory|\boom\b"),
    ("device_reset_text", "提示出现 Device Reset 提示", r"device\s*reset|0x887a0007"),
]


def map_symptom_hint(text: str | None) -> list[dict[str, str]]:
    """Map free-text hint to structured tag list only (never returns the raw text)."""
    if not text or not str(text).strip():
        return []
    s = str(text)
    out: list[dict[str, str]] = []
    for tag, label, pat in SYMPTOM_HINT_RULES:
        if re.search(pat, s, flags=re.IGNORECASE):
            out.append({"tag": tag, "label": label})
    return out
