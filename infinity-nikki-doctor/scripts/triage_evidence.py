"""Shared evidence rules for the planner and the candidate catalogue. No I/O."""

from __future__ import annotations

import math
from typing import Any

from scripts.collect_runtime_libs import SYSTEM_DLLS
from scripts.parse_quality_budget import gpu_model, graphics_trial

GPU_SIGNATURES = {
    "dxgi_device_removed", "gpu_crashed_d3d_removed_text", "dxgi_device_hung",
    "dxgi_device_reset", "dxgi_driver_internal_error", "gpu_driver_kernel_module",
    "livekernel_141", "livekernel_117", "ue_gpucrash_context_marker",
}
TDR_KEYS = {
    "tdr_detection_disabled": "TdrLevel",
    "tdr_delay_too_low": "TdrDelay",
    "tdr_delay_relaxed": "TdrDelay",
}
_SYSTEM_DLL_NAMES = {name for name, _ in SYSTEM_DLLS}
_VENDORS = {"nvidia", "intel", "amd"}


def _d(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value: Any) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def policy_codes(snapshot: dict) -> set[str]:
    policy = _d(snapshot.get("system_policy"))
    if policy.get("available") is False:
        return set()
    return {str(f.get("code")) for f in _rows(policy.get("findings"))}


def missing_vc_arches(snapshot: dict) -> list[str]:
    runtime = _d(snapshot.get("runtime_libs"))
    vc = _d(runtime.get("vc_runtime"))
    if runtime.get("available") is False:
        return []
    # The collector also returns installed=False when a registry read is inconclusive.
    return [arch for arch in ("x64", "x86") if _d(vc.get(arch)).get("status") == "not_installed"
            and vc[arch].get("installed") is not True]


def missing_system_dlls(snapshot: dict) -> list[str]:
    runtime = _d(snapshot.get("runtime_libs"))
    if runtime.get("available") is False:
        return []
    return [f"{item['name']} ({item['arch']})" for item in _rows(runtime.get("missing_critical"))
            if str(item.get("name")).lower() in _SYSTEM_DLL_NAMES and item.get("arch") in ("x64", "x86")]


def _measured_overrun(budget: dict) -> bool:
    ratio = budget.get("over_budget_ratio")
    used, limit = budget.get("peak_used_mb"), budget.get("budget_mb")
    if budget.get("budget_basis") != "local_budget" or not all(
        type(v) in (float, int) and math.isfinite(v) for v in (used, limit, ratio)
    ):
        return False
    # The local-budget parser rounds its displayed ratio to two decimals.
    return used > limit > 0 and ratio > 1 and math.isclose(used / limit, ratio, abs_tol=.005001)


def driver_target(snapshot: dict) -> tuple[dict, str] | None:
    """Resolve exactly one discrete adapter and a consistent vendor."""
    cards = [a for a in _rows(_d(snapshot.get("gpu")).get("adapters")) if a.get("gpu_kind") == "discrete"]
    runtime = _d(_d(snapshot.get("crash_evidence")).get("adapter_runtime_info"))
    if runtime.get("name"):
        logged_name = gpu_model(str(runtime["name"]))[0]
        cards = [a for a in cards if logged_name and gpu_model(str(a.get("name") or ""))[0] == logged_name]
    if len(cards) != 1:
        return None
    card = cards[0]
    name = str(card.get("name") or "").lower()
    vendor = str(card.get("vendor") or "").strip().lower()
    named = {v for v, words in (("nvidia", ("nvidia", "geforce", "rtx", "gtx")),
                               ("amd", ("amd", "radeon")), ("intel", ("intel",)))
             if any(w in name for w in words)}
    if vendor in _VENDORS:
        named.add(vendor)
    if len(named) != 1:
        return None
    return card, named.pop()


def cache_targets(snapshot):
    """Use only the incident adapter and an exact rendering API, never a whole vendor group."""
    analysis = _d(snapshot.get("analysis"))
    scope = _d(analysis.get("scope"))
    if (scope.get("historical") or scope.get("adapter_mismatch") or scope.get("driver_changed_since_log")
            or analysis.get("status") in ("historical", "insufficient", "observed")):
        return []
    if "rule_ids" in analysis and not {"shader_compile_failure", "pso_creation_failure"}.intersection(analysis["rule_ids"]):
        return []
    context = {"gpu": snapshot.get("gpu"), "crash_evidence": {
        "adapter_runtime_info": scope.get("adapter_runtime_info") if analysis else
                                _d(snapshot.get("crash_evidence")).get("adapter_runtime_info")}}
    target = driver_target(context)
    vendor = target[1] if target else None
    api = str(scope.get("render_api") or "").strip().casefold()
    if api in ("vulkan", "vulkanrhi"):
        return ["NVIDIA:VkCache"] if vendor == "nvidia" else []
    if api in ("opengl", "openglrhi"):
        return [{"nvidia": "NVIDIA:GLCache", "amd": "AMD:GLCache"}[vendor]] if vendor in ("nvidia", "amd") else []
    if api in ("", "d3d11", "d3d12", "d3d11rhi", "d3d12rhi", "directx 11", "directx 12",
               "directx11", "directx12", "dx11", "dx12"):
        keys = ["DirectX:D3DSCache"]
        if vendor:
            keys.append({"nvidia": "NVIDIA:DXCache", "amd": "AMD:DXCache", "intel": "Intel:ShaderCache"}[vendor])
        return keys
    return []


def build_evidence_flags(snapshot: dict | None, skipped_probes: set[str] | None = None) -> dict[str, bool]:
    snap = _d(snapshot)
    skipped = skipped_probes or set()
    ce = _d(snap.get("crash_evidence"))
    ids = {str(sig.get("rule_id")) for sig in _rows(ce.get("signatures"))}
    insights = _d(ce.get("crash_context_insights"))
    config = _d(_d(snap.get("game_config")).get("user_engine_ini"))
    processes = _d(snap.get("processes"))
    dims = _d(_d(snap.get("crash_classification")).get("dimensions"))
    codes = policy_codes(snap)
    usage = _d(snap.get("gpu_usage"))
    vc_missing = "runtime_libraries" not in skipped and bool(missing_vc_arches(snap))
    system_missing = "runtime_libraries" not in skipped and bool(missing_system_dlls(snap))
    apps = _rows(processes.get("items"))
    return {
        "app_hang": "application_hang" in ids,
        "gpu_signature": bool(ids & GPU_SIGNATURES),
        "tdr_4101": "display_driver_timeout_4101" in ids and "crash_events_query" not in skipped,
        "rt_signature": "raytracing_error_signature" in ids,
        "cache_signature": bool(ids & {"shader_compile_failure", "pso_creation_failure"}),
        "system_dll_missing": system_missing,
        "vc_missing": vc_missing,
        "missing_runtime": vc_missing or system_missing or bool(ids & {
            "status_invalid_image_format_c000007b", "dll_not_found_or_missing_runtime",
        }),
        "driver_blacklist": "engine_driver_blacklist_notice" in ids and "ue_log_parse" not in skipped,
        "multi_driver_recurrence": any(_d(insights.get(key)).get("multi_driver_recurrence") is True
                                       for key in ("rhi_summary", "aggregates")),
        "download_failure": bool(ids & {"update_download_failure", "launcher_download_error"})
                            and "game_logs_and_crashes" not in skipped,
        "client_repair_needed": bool(ids & {"image_hash_or_checksum_error", "pak_iostore_corruption"}),
        "engine_ini": bool(config.get("exists") and config.get("overridden_keys")),
        "overlay_running": any(a.get("feature") != "network" and a.get("state") != "window_only" for a in apps) if apps else bool(processes.get("total_matched_instances")),
        "pagefile_disabled": _d(_d(snap.get("system")).get("pagefile")).get("policy") == "disabled",
        "low_disk": _d(snap.get("storage")).get("meets_60gb_recommendation") is False,
        "vram_over": _measured_overrun(_d(snap.get("quality_budget"))),
        "integrated_only": bool(_d(snap.get("gpu")).get("only_integrated")),
        "wrong_adapter": "wrong_adapter_software_rendering" in ids,
        "scene_sig": (_d(dims.get("scene_or_version_issue")).get("score") or 0) >= 40,
        "whea": bool(ids & {"whea_corrected_hardware_error", "whea_fatal_hardware_error"})
                and "crash_events_query" not in skipped,
        "bg_gpu": usage.get("available") is not False and usage.get("contention_detected") is True
                  and "background_gpu_usage" not in skipped,
        "tdr": bool(codes & TDR_KEYS.keys()),
        "memory_pressure": bool(ids & {"out_of_memory_explicit", "crashcontext_oom_flag", "low_free_ram_pressure"}),
    }


def eligible_actions(snapshot: dict, flags: dict[str, bool], answers: dict, *, triage_enabled: bool) -> list[str]:
    """Prefer reversible comparisons. Neither priors nor a proposed action prove eligibility."""
    codes = policy_codes(snapshot)
    toggle = answers.get("rt_toggle")
    driver_signal = flags["driver_blacklist"] or flags["gpu_signature"] or flags["tdr_4101"]
    graphics = driver_signal or flags["rt_signature"] or flags["vram_over"] or flags["wrong_adapter"]
    choices = {
        "quality_tier_adjust": graphics_trial(flags["rt_signature"], flags["vram_over"], toggle,
            _d(_d(_d(snapshot.get("game_config")).get("user_settings")).get("values")).get("sg.TextureQuality")) is not None,
        "background_apps_close": flags["bg_gpu"] and (graphics or flags["memory_pressure"]),
        "engine_ini_backup": flags["engine_ini"] and graphics,
        "resource_manage": flags["download_failure"] and not flags["low_disk"],
        "launcher_repair": flags["client_repair_needed"] and _d(snapshot.get("game_discovery")).get("install_dir"),
        "gpu_preference_high_performance": "gpu_preference_not_set" in codes,
        "cache_clean": flags["cache_signature"] and bool(cache_targets(snapshot)),
        "runtime_install": flags["vc_missing"],
        "sfc_scan": flags["system_dll_missing"],
        "driver_install": triage_enabled and driver_signal and not flags["multi_driver_recurrence"]
                          and driver_target(snapshot) is not None,
        "pagefile_enable": codes & {"pagefile_disabled", "pagefile_max_too_small"},
        "tdr_restore_default": flags["tdr"],
    }
    return [name for name, eligible in choices.items() if eligible]
