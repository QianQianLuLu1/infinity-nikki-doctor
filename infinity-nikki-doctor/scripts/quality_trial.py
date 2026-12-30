"""Compare two player-selected measurement windows without sampling or editing anything."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path

from scripts import SKILL_VERSION
from scripts.collect_monitor import load_monitor, summarize_observations
from scripts.diagnosis_summary import test_info
from scripts.player_context import METRICS, timestamp, normalize_observations
from scripts.monitor_metrics import Trace
from scripts.quality_adjustments import CAP, DISTANCE, EFFECTS, OPTIONS, REFLECTION, RT, SHADOW, SIZE, TEXTURE
from scripts.quality_advice import quality_preferences
from scripts.scene_guidance import SCENES
from scripts.validate import ValidationError, validate_lang

CHANGES = {"texture": TEXTURE, "shadow": SHADOW, "reflection": REFLECTION, "effects": EFFECTS,
           "distance": DISTANCE, "rt": RT, "cap": CAP, "resolution": SIZE}
SAMPLED = ("fps", "frame_ms", "vram_mb", "gpu_pct", "gpu_c", "cpu_c", "gpu_w", "cpu_w")
FRAMES = {"display_fps": ("平均显示帧率", "Mean displayed FPS", "FPS"),
          "low_1": ("1% Low", "1% Low", "FPS"), "p99_ms": ("P99 帧时间", "P99 frame time", "ms")}
LABELS = {**FRAMES, **{k: METRICS[k][:3] for k in SAMPLED}}
LABELS["fps"] = ("采样帧率", "Sampled FPS", "FPS")
LABELS["frame_ms"] = ("采样帧时间", "Sampled frame time", "ms")
REASONS = {
    "scene": ("请确认在同一位置、视角或路线上测试。", "Confirm the same location, view or route."),
    "conditions": ("请核对设备、版本、驱动、帧生成和其他设置是否一致，仅保留本次改动。",
                   "Confirm the same device, build, driver, frame generation and other settings apart from the named change."),
    "source": ("两组读数来源或帧类型不同。", "The measurement sources or frame types differ."),
    "order": ("记录时段重叠或顺序不正确。", "Time windows overlap or are out of order."),
    "duration": ("两段记录的时长相差超过较长一段的 20%。", "Durations differ by over 20% of the longer window."),
    "samples": ("共同指标的有效样本不足。单张截图只代表当时的读数。",
                "Not enough comparable samples. A single screenshot only describes one moment."),
    "device": ("显卡或读数列无法唯一确定，已略过有歧义的读数。", "Ambiguous GPU or columns. Uncertain readings were omitted."),
}


def _load(value, offset, gpu_index):
    if isinstance(value, dict):
        try:
            point = normalize_observations({"monitor": value})["monitor"]
        except ValueError as exc:
            raise ValidationError(str(exc)) from None
        trace = Trace(point["source"])
        trace.origin = timestamp(point.get("at"))
        trace.append(0.0, point["readings"])
        return trace.finish()
    if isinstance(value, list):
        try:
            return summarize_observations(value)
        except ValueError as exc:
            raise ValidationError(str(exc)) from None
    if not isinstance(value, (str, Path)):
        raise ValidationError("请分别选择调整前、后的监测文件或已核实的读数。")
    return load_monitor(value, offset=offset, gpu_index=gpu_index)


def _summarize(trace):
    frames = trace.get("frames", {})
    display = frames.get("display", {})
    duration = round(trace["duration_s"] - trace["first_s"], 3)
    ambiguous = bool({"ambiguous", "mixed_gpu"}.intersection(trace["warnings"]))
    values, usable, spans = {}, [], {}
    for k in SAMPLED:
        metric = trace["metrics"].get(k)
        if not metric or (ambiguous and (k == "vram_mb" or k.startswith("gpu_"))):
            continue
        values[k] = metric["avg"]
        points = metric["points"]  # Compaction preserves the first and last instant of each channel.
        spans[k] = round(points[-1][0] - points[0][0], 3)
        if metric["count"] >= 3 and spans[k] >= 10:
            usable.append(k)
    for key, field in (("display_fps", "avg_fps"), ("low_1", "low_1"), ("p99_ms", "p99_ms")):
        if display.get(field) is not None and display["count"] >= 20:
            values[key] = display[field]
            spans[key] = duration
            if duration > 0:
                usable.append(key)
    return {"source": trace["source"], "duration_s": duration, "samples": trace["sample_count"],
            "ambiguous": ambiguous, "values": values, "usable": usable, "spans": spans,
            "generated": "generated" in frames, "unknown_frames": "frame_type" in trace["warnings"]}


def compare_quality(before, after, *, change=None, same_scene=None, same_conditions=False, scenario=None,
                    resolution=None, game_version=None, target_fps=None, lang="zh-CN", offset=None, gpu_index=None):
    """Each side is a file, a single observation or a series of verified timed observations."""
    lang = validate_lang(lang)
    if change is not None and change not in CHANGES or type(same_conditions) is not bool or (
            same_scene is not None and type(same_scene) is not bool):
        raise ValidationError("请说明本次调整的选项及测试条件。")
    if isinstance(before, (str, Path)) and isinstance(after, (str, Path)) and (
            os.path.normcase(os.path.abspath(before)) == os.path.normcase(os.path.abspath(after))):
        raise ValidationError("请按调整前后的顺序选择两份不同的记录。")
    prefs = quality_preferences("balanced", resolution, target_fps, scenario=scenario)
    test = test_info(scenario=prefs["scenario"], game_version=game_version, same_scene=same_scene)
    left, right = (_load(value, offset, gpu_index) for value in (before, after))
    a, b = _summarize(left), _summarize(right)
    if not a["values"] or not b["values"]:
        raise ValidationError("两组记录都需要可识别的画质实测指标。")
    limits = []
    if same_scene is not True:
        limits.append("scene")
    if not same_conditions:
        limits.append("conditions")
    if any(a[k] != b[k] for k in ("source", "generated", "unknown_frames")):
        limits.append("source")
    start, end = timestamp(left["start_utc"]), timestamp(right["start_utc"])
    if start and end and start + timedelta(seconds=left["duration_s"]) >= end + timedelta(seconds=right["first_s"]):
        limits.append("order")
    if min(a["duration_s"], b["duration_s"]) < 0.8 * max(a["duration_s"], b["duration_s"]):
        limits.append("duration")
    common = [k for k in LABELS if k in a["usable"] and k in b["usable"] and
              min(a["spans"][k], b["spans"][k]) >= 0.8 * max(a["spans"][k], b["spans"][k])]
    if not common:
        limits.append("samples")
    delta = {k: round(b["values"][k] - a["values"][k], 3) for k in common} if not limits else {}
    if a["ambiguous"] or b["ambiguous"]:
        limits.append("device")
    target = prefs["target_fps"]
    fps = next((b["values"][k] for k in ("display_fps", "fps") if k in b["usable"]), None)
    trial = dict(before=a, after=b, change=change, resolution=prefs["resolution"], target_fps=target,
                 comparable=bool(delta), limitations=limits, deltas=delta,
                 reached_target=fps >= target if target and fps is not None else None)
    return dict(schema_version="quality_trial.v1", skill_version=SKILL_VERSION, mode="quality_trial",
                lang=lang, redaction={"applied": True}, generated_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                test_info=test, trial=trial)


def trial_view(report, en, technical):
    def t(zh, eng):
        return eng if en else zh
    data, test = report["trial"], report["test_info"]
    a, b = data["before"], data["after"]
    change = (OPTIONS[CHANGES[data["change"]]][en] if data["change"] else t("未指定调整项", "Change not specified"))
    target = data["target_fps"]
    title = SCENES[test["scenario"]][en] + " · " + change
    lead = (t("下表显示两段记录的平均值或逐帧统计，差值按调整后减调整前计算。",
              "Means or frame statistics. Differences are measured after minus before.") if data["comparable"]
            else t("仅列两次读数，暂不计算改善幅度。", "Readings only. The windows are not comparable."))
    stats = []
    for key in ("display_fps", "fps", "vram_mb"):
        if key in data["deltas"]:
            labels = LABELS[key]
            stats.append((labels[en], f"{data['deltas'][key]:+g} {labels[2]}"))
    times = [f"{side['duration_s']:g} s" if side["duration_s"] else t("单次读数", "Single reading") for side in (a, b)]
    if not stats:
        stats = [(t("调整前", "Before"), times[0]), (t("调整后", "After"), times[1])]
    else:
        lead += t(f" 两段时长分别为 {times[0]} 和 {times[1]}。", f" Durations were {times[0]} and {times[1]}.")
    if target:
        status = {True: t("平均达到", "Mean met"), False: t("平均未达到", "Mean below"),
                  None: t("未测量", "Unknown")}[data["reached_target"]]
        stats.append((t("目标", "Target") + f" {target} FPS", status))
    rows = []
    for k, labels in LABELS.items():
        if not any(k in x["values"] for x in (a, b)):
            continue
        vals = [f"{x['values'][k]:g}" if k in x["values"] else "—" for x in (a, b)]
        rows.append([f"{labels[en]} ({labels[2]})", *vals,
                     f"{data['deltas'][k]:+g}" if k in data["deltas"] else "—"])
    notes = [REASONS[k][en] for k in data["limitations"]]
    missing = (a["values"].keys() & b["values"].keys()) - data["deltas"].keys()
    if data["comparable"] and missing:
        names = ", ".join(labels[en] for key, labels in LABELS.items() if key in missing)
        notes.append(t(f"{names} 的样本不足或时长差异过大，仅列出读数。",
                       f"Insufficient samples or mismatched durations for {names}. Readings only."))
    if "gpu_pct" in data["deltas"]:
        notes.append(t("GPU 占用变化以百分点表示。", "GPU usage changes are in percentage points."))
    notes.append(t("横线表示缺少可比读数。达到平均帧率不保证全程稳定，单次对比不能证明因果。",
                   "A dash means no comparable value. An average cannot guarantee smooth play or prove causation."))
    if technical:
        notes.append(t("仅比较每段至少 3 次、覆盖 10 秒的采样，或至少 20 个显示帧。1% Low 和 P99 需要 100 个显示帧。",
                       "At least 3 samples over 10 seconds or 20 displayed frames per window. 1% Low and P99 require 100 displayed frames."))
        notes.append(" / ".join(f"{r['source']} · {r['samples']}" for r in (a, b)))
    headers = [t("指标", "Metric"), t("调整前", "Before"), t("调整后", "After"), t("变化", "Difference")]
    return dict(title=title, lead=lead, stats=stats, tables=[(t("实测结果", "Measurements"), headers, rows)], notes=notes)
