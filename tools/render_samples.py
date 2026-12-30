"""Rebuild the public, simulated examples offline without querying the host or running fixes."""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from datetime import datetime, timezone
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "infinity-nikki-doctor"
FIXTURES = SKILL / "tests"
OUTPUT = ROOT / "evidence" / "quality-review"
sys.path.insert(0, str(SKILL))

from scripts import run_diagnosis as diag, health_history as history
from scripts.quality_trial import compare_quality
from scripts.update_check import review_delivery, update_delivery
from scripts.actions_approval import approve_plan, record_cache_result, record_result, start_next
from scripts.report_decision import cache_delivery, network_delivery, prepare_delivery, result_delivery, retest_from_summary
from scripts.quality_advice import quality_delivery
from scripts.quality_profiles import comparison_report, profile_from_report
from scripts.repair_session import RepairSession
from scripts.diagnosis_summary import build_summary, compare_saved
from scripts.report_html_report import render_html_report
from scripts.report_redact import Redactor


class SampleClock(datetime):
    """Keep the historical incident window and reference age fixed in public examples only."""

    @classmethod
    def now(cls, tz=None):
        instant = cls(2026, 12, 29, 8, tzinfo=timezone.utc)
        return instant.astimezone(tz) if tz is not None else instant.replace(tzinfo=None)


def contexts():
    rows = []
    for day, free, version in ((21, 780, "560.94"), (22, 4400, "560.94"), (23, 610, "561.09"),
                               (24, 3500, "561.09"), (25, 525, "565.90")):
        ts = f"2026-12-{day}T12:31:04+00:00"
        xml = f"""<FGenericCrashContext><RuntimeProperties>
        <TimeOfCrash>{ts}</TimeOfCrash><CrashType>GPUCrash</CrashType>
        <MemoryStats.TotalPhysicalGB>32</MemoryStats.TotalPhysicalGB>
        <MemoryStats.AvailablePhysical>{free * 1024**2}</MemoryStats.AvailablePhysical>
        <MemoryStats.bIsOOM>0</MemoryStats.bIsOOM>
        <RHI.AdapterName>NVIDIA GeForce RTX 4070</RHI.AdapterName>
        <RHI.UserDriverVersion>{version}</RHI.UserDriverVersion>
        <RHI.InternalDriverVersion>32.0.15.{version.replace(".", "")[-4:]}</RHI.InternalDriverVersion>
        </RuntimeProperties></FGenericCrashContext>"""
        rows.append({"xml_raw": xml.encode(), "path": f"simulated/{day}/CrashContext.runtime-xml"})
    return rows


def diagnose(case, lang="zh-CN", *, extra_args=()):
    blocks = json.loads((FIXTURES / "sample_cim_normal.json").read_text("utf-8"))
    reports = contexts() if case == "P1" else []
    args = ["--lang", lang, "--official-snapshot", str(FIXTURES / "official_snapshot_verified.json")]
    names = []
    events = []
    net = []
    if case == "notebook":
        blocks["computer_system"].update(PCSystemType=2, Model="SyntheticLaptop")
        blocks["gpus"][0]["Name"] = "NVIDIA GeForce RTX 4060 Laptop GPU"
        blocks["portable_power"] = {"supply": "NotPresent", "battery": "Discharging", "saving": "On"}
        args += ["--symptom", "performance", "--scenario", "home", "--target-fps", "60"]
    elif case in ("maintenance", "disconnect", "latency-en"):
        symptom = {"maintenance": "login_fail", "disconnect": "disconnect", "latency-en": "high_latency"}[case]
        args += ["--symptom", symptom, "--region", "cn" if case == "maintenance" else "global",
                 "--incident-at", "2026-11-27T02:00:00+08:00" if case == "maintenance" else "2026-12-25T20:31:00+08:00"]
        if case == "disconnect":
            net = [{"kind": "wifi", "at": "2026-12-25T12:30:51Z"}]
    elif case == "scene-resources":
        args += ["--symptom", "loading_stall", "--scenario", "teleport", "--game-version", "3.0"]
    elif case == "scene-studio":
        args += ["--symptom", "app_hang", "--symptom-hint", "订制工坊界面无响应", "--game-version", "2.11"]
    elif case == "driver":
        blocks["gpus"] = [{"Name": "NVIDIA GeForce RTX 5070", "DriverVersion": "32.0.15.7602"}]
        args += ["--symptom", "crash_in_play", "--game-version", "3.0"]
    elif case == "power-loss":
        args += ["--symptom", "crash_in_play", "--stability", "power_loss,xmp"]
    elif case in ("thermal", "overlap-en", "cases"):
        args += ["--symptom", "performance", "--scenario", "world", "--game-version", "3.0"]
    elif case in ("performance", "frames-en", "monitor", "wardrobe"):
        hint = {"performance": "在家园摆放家具时持续掉帧", "frames-en": "Intermittent stutter in photo mode",
                "monitor": "大世界跑图越玩越卡", "wardrobe": "在衣柜里给服装染色时闪退"}[case]
        args += ["--symptom-hint", hint]
        if case in ("performance", "frames-en"):
            args += ["--target-fps", "60", "--resolution", "2560x1440",
                     "--monitor-start", "2026-12-25T20:30:00+08:00",
                     "--incident-at", "2026-12-25T20:30:" + ("40" if case == "performance" else "04") + "+08:00"]
    elif case in ("hang", "loading", "stability", "system", "software", "network"):
        symptom = {"hang": "游戏窗口提示未响应", "loading": "传送后卡在加载界面", "stability": "黑屏后恢复",
                   "system": "游戏卡死后整机重启", "software": "游戏窗口无响应", "network": "启动器下载失败"}[case]
        args += ["--symptom-hint", symptom]
        if case in ("hang", "software"):
            events.append({"ProviderName": "Application Hang", "Id": 1002, "TimeCreated": "2026-12-25T12:31:04Z",
                           "HangApp": "X6Game-Win64-Shipping.exe", "Message": ""})
        if case in ("stability", "system"):
            reports = contexts()[-1:]
            events.append({"ProviderName": "Microsoft-Windows-WHEA-Logger", "Id": 19 if case == "stability" else 18,
                           "TimeCreated": "2026-12-25T12:31:10Z", "Message": ""})
        if case in ("software", "network"):
            names_by_case = {"software": ["GamePP", "OBS64", "UU"], "network": ["UU", "Discord"]}
            blocks["processes"] = [{"ProcessName": name} for name in names_by_case[case]]
    elif case == "P3":
        args += ["--no-triage", "--emit-actions"]
        # The older and newer logs are from different GPUs. Do not mix them.
        names = ["gpu_crash", "oom"]
        blocks["gpus"][0].update(Name="NVIDIA GeForce RTX 4070 Ti SUPER", DriverVersion="32.0.15.6094")
    elif case == "cache":
        args += ["--symptom", "launch_fail"]
        names = ["cache_corrupt"]
    else:
        args += ["--symptom", "crash_in_play"]
    logs = []
    for name in names:
        content = (FIXTURES / f"sample_ue_{name}.log").read_bytes()
        if case == "cache":
            content = b"\n".join(line for line in content.splitlines() if b"LogPakFile" not in line)
        logs.append({"head_raw": content, "path": name + ".log", "source_kind": "ue_log"})
    data = {"logs": logs, "contexts": reports, "dumps": [], "status": "ok" if reports or logs else "not_found",
            "stats": {"logs_read": len(logs), "candidate_log_files": len(logs), "context_files_read": len(reports)}}
    install = r"D:\Games\Infinity Nikki"
    fixtures = {
        "collect_raw_cim": {"ok": True, "blocks": blocks},
        "discover_game_path": {"found": True, "source": "candidate", "install_dir": install, "steam_libraries": []},
        "collect_gpu_usage": {"available": False, "contention_detected": False},
        "build_runtime_report": {"available": False, "status": "unavailable"},
        "scan_shader_caches": [], "inspect_game_layout": {"available": False},
        "inspect_game_config": {"available": False},
        "inspect_path_and_storage": {"available": False},
        "collect_crash_events": {"ok": True, "events": events, "network": net}, "collect_log_sources": data,
        "collect_wer_files": {}, "collect_deep_profile": {},
    }
    with patch.multiple(diag, **{name: Mock(return_value=v) for name, v in fixtures.items()}):
        result = diag.run_diagnostic(diag.build_parser().parse_args([*args, *extra_args]))
    failures = [p for p in result["probes"] if p["status"] == "error"]
    if failures:
        raise RuntimeError(failures)
    for probe in result["probes"]:
        probe["elapsed_ms"] = 0  # Synthetic probes do not measure host performance.
    return Redactor(game_root=install).redact_data(result)


def repair_examples():
    """In-memory adapters only. Never prepare a live Windows change or a real recovery file."""
    from scripts import repair_local
    from copy import deepcopy
    data = deepcopy(diagnose("notebook"))
    data["gpu"].update(has_discrete_gpu=True, has_integrated_gpu=True)
    data["analysis"]["scope"]["game_gpu_kind"] = "integrated"
    change = dict(action="gpu_preference", before="GpuPreference=1;", after="GpuPreference=2;",
                  guard={}, target="X6Game-Win64-Shipping.exe", undo=False)
    with patch.object(repair_local, "inspect", return_value=change), patch.object(repair_local, "commit",
            side_effect=AssertionError("Never use the local adapter in samples")):
        yield "repair-gpu", RepairSession(data, "gpu_preference", target=change["target"]).report
    data = diagnose("cases")
    power = dict(action="power_plan", before=repair_local.SAVER, after=repair_local.BALANCED,
                 guard={"minutes": 10}, target=None, undo=False)
    with patch.object(repair_local, "inspect", return_value=power), patch.object(repair_local, "commit", return_value="restored"), \
            patch.object(repair_local, "_load", return_value=power):
        session = RepairSession(data, "power_plan", facts={"on_ac": True}, use_history=False)
        yield "repair-restored", session.execute("执行 A1", current_plan_id=session.report["repair_plan"]["plan_id"])
    data = diagnose("empty", "en")
    data["runtime_libs"] = {"vc_runtime": {"x64": {"status": "not_installed", "installed": False}}}
    session = RepairSession(data, "vc_setup", facts={"arch":"x64", "module_matched":True}, use_history=False)
    pid = session.report["repair_plan"]["plan_id"]
    session.begin_assisted("Run A1", current_plan_id=pid)
    yield "repair-restart-en", session.finish_assisted(current_plan_id=pid, observed={
        "target_checked":True, "publisher_verified":True, "official_source":True, "exit_code":3010})


def examples():
    gpu = diagnose("P1")
    oom = diagnose("P3")
    yield "P1", gpu
    yield "P3", oom
    yield "empty", diagnose("empty")
    yield "screenshot", prepare_delivery(diagnose("empty"), capabilities={}, observations={"case":{
        "source":"screenshot", "codes":["0x887A0005", "0x887A0006"], "frequency":"sometimes",
        "tried":["verify_files", "restart"]}})
    yield from repair_examples()
    yield "cache", diagnose("cache")
    yield "english", diagnose("P3", "en")
    yield "monitor", diagnose("monitor")
    yield "wardrobe", diagnose("wardrobe")
    for case in ("scene-resources", "scene-studio"):
        yield case, prepare_delivery(diagnose(case), capabilities={})
    yield "share", prepare_delivery(gpu, test={"game_version": "3.0", "scenario": "teleport", "runs": 2,
        "minutes": 25, "outcome": "recurred", "changes": ["overlay_off"]}, capabilities={})
    yield "notebook", prepare_delivery(diagnose("notebook"), monitor_samples=[
        {"source": "other", "at": f"2026-12-25T20:30:{2*i:02}+08:00", "readings": {
            "gpu_c": 65+i, "gpu_mhz": 2100-i*26, "gpu_w": 92-i*2, "fps": 60-i}}
        for i in range(20)])
    for name, lang in (("ping-fps", "zh-CN"), ("ping-fps-en", "en"),
                       ("packet-loss", "zh-CN"), ("packet-loss-en", "en")):
        source = diagnose("latency-en", lang)
        yield name, prepare_delivery(source, monitor_samples=[
            {"source": "game", "at": f"2026-12-25T20:{30+i//15}:{30+2*i if i<15 else 2*i-30:02}+08:00",
             "readings": {"game_ping_ms": 36+(i*5)%9+(103 if 9 <= i <= 16 else 0),
                          "fps": (39 if name.endswith("-en") and 9 <= i <= 16 else 60)-(i%3),
                          **({"packet_loss_pct": {8: 1, 9: 2.5, 10: 4, 13: 3, 14: 1.5, 19: 7}.get(i, 0)}
                             if name.startswith("packet-loss") else {})}}
            for i in range(25)])
    with tempfile.TemporaryDirectory() as folder:
        csv = Path(folder) / "simulated.csv"
        csv.write_text("elapsed_s,fps,gpu_pct,gpu_c,vram_mb,cpu_pct,gpu_w\n" +
                       "".join(f"{2*i},{round(45+4*math.sin(i*0.6))},{98-i%4},{67+i//9},{6190+14*i},"
                               f"{35+i%6},{180-3*(i%7)}\n" for i in range(31)), encoding="utf-8")
        yield "performance", diagnose("performance", extra_args=("--monitor-file", str(csv)))
        csv.write_text("Application,CPUStartTime,FrameTime,DisplayedTime,FrameType\n" +
                       "".join(f"X6Game.exe,{i*20},{18+i%4},{90 if i in (100,200,308) else 17+i%3},Application\n"
                               for i in range(400)), encoding="utf-8")
        yield "frames-en", diagnose("frames-en", "en", extra_args=("--monitor-file", str(csv)))
        csv.write_text(",/amdcpu/0/temperature/0,/gpu-nvidia/0/clock/0,/gpu-nvidia/0/temperature/0,/gpu-nvidia/0/power/0\n"
                       'Time,"CPU Package","GPU Core","GPU Core","GPU Power"\n' +
                       "".join(f"12/25/2026 20:30:{i*2:02},68,{1950-i*25},{65+i},{190-i*2}\n"
                               for i in range(21)), encoding="utf-8")
        yield "thermal", diagnose("thermal", extra_args=("--monitor-file", str(csv), "--monitor-offset", "+08:00"))
        frames = Path(folder) / "intervals.csv"
        frames.write_text("Application,TimeInSeconds,DisplayedTime,GPUBusy\n" +
                          "".join(f"X6Game.exe,{i/30:.5f},33.33,12\n" for i in range(600)), encoding="utf-8")
        yield "overlap-en", diagnose("overlap-en", "en", extra_args=(
            "--monitor-file", str(frames), "--monitor-file", str(csv), "--monitor-offset", "+08:00",
            "--monitor-start", "2026-12-25T20:30:05+08:00", "--target-fps", "60"))
        original = diagnose("cases")
        example = prepare_delivery(dict(original, generated_at_utc="2026-12-25T13:00:00Z"), test={
            "scenario": "world", "game_version": "3.0", "outcome": "recurred", "changes": ["overlay_off"],
            "minutes": 20, "runs": 1, "same_scene": True, "test_at": "2026-12-25T12:30:00Z"})
        selected = Path(folder) / "example.json"
        selected.write_text(json.dumps(build_summary(example)), encoding="utf-8")
        yield "cases", diagnose("cases", extra_args=("--case-summary", str(selected)))
    yield "sensors", prepare_delivery(diagnose("monitor"), capabilities={"diagnostics": True, "sensor_read": True},
                                      monitor_source="lhm")
    yield "maintenance", diagnose("maintenance")
    yield "disconnect", prepare_delivery(diagnose("disconnect"), capabilities={"network_check": True})
    website = prepare_delivery(diagnose("latency-en", "en"), capabilities={"network_check": True})
    proposal = website["repair_plan"]
    ctx = {"current_plan_id": proposal["plan_id"]}
    live = start_next(approve_plan(proposal, "Run A1", **ctx), **ctx)
    # The development mock never calls PowerShell, DNS, or TCP.
    with patch("scripts.collect_win_cim.check_official_connection",
               return_value={"region": "global", "dns": "ok", "tcp": "ok", "elapsed_ms": 68}):
        checked = network_delivery(website, live, **ctx)
    yield "latency-en", checked
    yield "driver", diagnose("driver")
    yield "power-loss", diagnose("power-loss")
    yield "cache-targeted", cache_delivery("example-targets", targets=["DirectX:D3DSCache", "NVIDIA:DXCache"])
    verify = cache_delivery("example-verify", verify=True)
    proposal = verify["repair_plan"]
    ctx = {"current_plan_id": proposal["plan_id"]}
    live = start_next(approve_plan(proposal, "执行 A1", **ctx), **ctx)
    finished = record_cache_result(live, "A1", {
        "action": "verify", "exit_code": 0, "status": "verified", "dry_run": True, "write_performed": False,
        "total_files": 27, "would_restore": 19, "already_ok": 6, "conflict_count": 2, "unavailable_count": 0}, **ctx)
    yield "cache-verify", result_delivery(verify, finished)
    yield "cache-only", cache_delivery("example-clean", groups=["DirectX", "NVIDIA"])
    yield "cache-readonly", cache_delivery("example-list", groups=["DirectX"], allow_write=False)
    yield "restore", cache_delivery("example-restore", restore=True)
    yield "hang", diagnose("hang")
    yield "loading", diagnose("loading")
    yield "system", diagnose("system")
    yield "stability", prepare_delivery(diagnose("stability"), observations={
        "monitor": {"source": "gamepp", "at": "2026-12-25T20:31:03+08:00",
                    "readings": {"gpu_c": 78, "gpu_w": 160, "gpu_mhz": 2400, "fps": 56}},
        "stability": ["undervolt", "expo"]})
    yield "software", prepare_delivery(diagnose("software"), observations={"software": {"gamepp": "enabled", "obs": "no_effect"}})
    yield "network", diagnose("network")
    hardware = {"gpus": [{"Name": "NVIDIA GeForce RTX 3060"}], "cpu": [{"Name": "AMD Ryzen 5 5600", "NumberOfCores": 6}],
                "computer_system": [{"TotalPhysicalMemory": 16 * 1024**3}],
                "os": [{"Caption": "Microsoft Windows 11", "BuildNumber": "26100"}]}
    photo = quality_delivery("visuals", scenario="photo", hardware=hardware, resolution="2560x1440",
                             target_fps=60, vram_mb=12288)
    world = quality_delivery("smooth", scenario="world", hardware=hardware, resolution="1920x1080",
                             target_fps=90, vram_mb=12288)
    yield "quality-profiles", comparison_report(profile_from_report("周末拍照", photo), profile_from_report("日常跑图", world))
    for scene in ("photo", "wardrobe", "world", "home", "stable"):
        yield "quality-" + scene, quality_delivery("stable" if scene == "stable" else "balanced",
            scenario="world" if scene == "stable" else scene, hardware=hardware, resolution="2560x1440",
            target_fps=60, vram_mb=12288)
    for goal in ("visuals", "balanced", "smooth"):
        yield "quality-" + goal, quality_delivery(goal, hardware=hardware, resolution="2560x1440", target_fps=60,
            vram_mb=12288, settings={"values": {"sg.TextureQuality": 2, "sg.ShadowQuality": 3,
                                               "sg.ReflectionQuality": 2, "sg.EffectsQuality": 2, "sg.ViewDistanceQuality": 2}},
            official_snapshot=json.loads((FIXTURES / "official_snapshot_verified.json").read_text("utf-8")))
    # Both records are simulated and passed in memory. Never read or persist player history here.
    earlier = prepare_delivery(dict(gpu, generated_at_utc="2026-12-24T13:00:00Z",
        input=dict(gpu["input"], incident_at="2026-12-24T12:31:04Z")),
        test={"scenario": "teleport", "game_version": "3.0", "minutes": 30, "runs": 1,
              "test_at": "2026-12-24T12:05:00Z", "outcome": "recurred"})
    middle = prepare_delivery(dict(gpu, generated_at_utc="2026-12-25T13:00:00Z"),
        test={"scenario": "teleport", "game_version": "3.0", "minutes": 30, "runs": 1, "same_scene": True,
              "test_at": "2026-12-25T12:05:00Z", "outcome": "recurred", "changes": ["overlay_off"]},
        previous=build_summary(earlier))
    yield "comparison", middle
    yield "feedback", retest_from_summary(build_summary(middle), test={
        "scenario": "teleport", "game_version": "3.0", "minutes": 30, "runs": 1, "same_scene": True,
        "test_at": "2026-12-26T20:05:00+08:00", "outcome": "no_recurrence", "changes": ["texture_down"]})
    yield "retests", prepare_delivery(dict(gpu, generated_at_utc="2026-12-26T13:00:00Z",
        input=dict(gpu["input"], incident_at=None), crash_evidence={"incident_records": []}),
        test={"scenario": "teleport", "game_version": "3.0", "minutes": 30, "runs": 1, "same_scene": True,
              "test_at": "2026-12-26T12:05:00Z", "outcome": "no_recurrence", "changes": ["texture_down"]},
        previous=build_summary(middle))
    for name, summary, next_step in (
        ("still", "玩家反馈，退出一个后台应用后，同一场景仍然闪退。", "不重复刚才的操作。请记下新报错和时间，用它核对这次闪退。"),
        ("improved", "玩家反馈，退出一个后台应用后游玩 30 分钟暂未复现。", "保持设置不变，再观察相同时长。一次改善还不能证明已修复。"),
    ):
        yield name, prepare_delivery(gpu, exclude_ids=["background_apps_close", "deep_check"],
                                     follow_up={"summary": summary, "next_step": next_step})
    yield "support", prepare_delivery(oom, capabilities={}, exclude_ids=["quality_tier_adjust", "background_apps_close"],
                                      follow_up={"summary": "玩家反馈，多次复测仍在同一地点闪退，已要求整理工单。",
                                                 "next_step": "请在手动操作区展开客服草稿，核对版本、时间和复现路径。"})
    # Pure transitions only. No command is dispatched in this example.
    plan = gpu["repair_plan"]
    ctx = {"current_plan_id": plan["plan_id"]}
    live = approve_plan(plan, plan["approval_example"], **ctx)
    live = start_next(live, **ctx)
    assert live["agent"][0]["operation"] == "deep_check"
    live = record_result(live, "A1", "succeeded", "模拟采样 5 秒，可用内存最低 3.2 GB。该读数仅反映采样期间。", **ctx)
    yield "result", result_delivery(gpu, live, follow_up={
        "summary": "仅批准了 A1，完成一项检查。没有更改设置，效果待复测。",
        "next_step": "请在原场景观察一次并记下时间。未批准的检查不会执行。"})


def reader_examples():
    yield "incidents", diagnose("P1", extra_args=("--choose-incident", "--crash-days", "14"))
    records = []
    for day, version, fps, vram in ((24, "2.9", 60, 7200), (25, "3.0", 45, 9100)):
        base = diagnose("cases", extra_args=("--target-fps", "60", "--resolution", "2560x1440"))
        snap = prepare_delivery(dict(base, generated_at_utc=f"2026-12-{day}T13:00:00Z",
                                     cpu={"name": "AMD Ryzen 5 5600"}),
                                test={"scenario": "world", "game_version": version, "minutes": 20,
                                      "runs": 1, "same_scene": True, "outcome": "recurred",
                                      "test_at": f"2026-12-{day}T12:30:00Z"})
        row = build_summary(snap)
        row["performance"].update(display_fps=fps, low_1=fps-12, vram_mb=vram)
        records.append(row)
    yield "versions", compare_saved(*records)


def history_examples():
    """Exercise the real store inside an empty temporary user directory with simulated inputs."""
    from scripts import repair_local
    hardware = {"gpus": [{"Name": "NVIDIA GeForce RTX 3060", "DriverVersion": "32.0.15.7602"}],
                "cpu": [{"Name": "Ryzen 5 5600", "NumberOfCores": 6}],
                "computer_system": [{"TotalPhysicalMemory": 16 * 1024**3}],
                "os": [{"Caption": "Microsoft Windows 11", "BuildNumber": "26100"}]}
    snapshot = json.loads((FIXTURES / "official_snapshot_verified.json").read_text("utf-8"))
    def advice(version, shadow):
        return quality_delivery("balanced", hardware=hardware, scenario="world", game_version=version,
                                target_fps=60, vram_mb=12288, resolution="2560x1440", official_snapshot=snapshot,
                                settings={"values": {"sg.ShadowQuality": shadow, "sg.ReflectionQuality": 2,
                                                     "FrameRateLimit": 60, "sg.TextureQuality": 2}})
    def series(minute, fps, mb):
        return [{"source": "game", "at": f"2026-12-28T07:{minute}:{i:02}Z",
                 "readings": {"fps": fps + (i % 3) - 1, "vram_mb": mb + (i % 3) * 15,
                              "gpu_pct": 94 if fps < 60 else 82, "gpu_c": 72 if fps < 60 else 68}} for i in range(30)]
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp):
        history.enable()
        incident = diagnose("P1")
        history.record(dict(incident, generated_at_utc="2026-12-25T13:00:00Z"))
        history.record(dict(advice("2.9", 3), generated_at_utc="2026-12-27T06:30:00Z"))
        trial = compare_quality(series(15, 46, 7940), series(20, 60, 7260), change="shadow", scenario="world",
                                game_version="2.9", target_fps=60, same_scene=True, same_conditions=True)
        trial["generated_at_utc"] = "2026-12-28T07:25:00Z"
        history.record(trial)
        yield "quality-trial", trial
        yield "quality-trial-en", compare_quality(series(15, 46, 7940)[0], series(20, 60, 7260)[0],
            change="shadow", scenario="world", target_fps=60, lang="en")
        change = dict(action="graphics_reset", before={}, after=None, guard={}, target="GameUserSettings.ini", undo=False)
        with patch.object(repair_local, "inspect", return_value=change), patch.object(repair_local, "commit", return_value="verified"), \
                patch.object(repair_local, "_load", return_value=change):
            session = RepairSession.requested("graphics_reset", facts={"reset_requested": True})
            result = session.execute("执行 A1", current_plan_id=session.report["repair_plan"]["plan_id"])
            yield "repair-recovery", result
        current = advice("3.0", 1)
        entries = history.active_entries()
        yield "next-visit", review_delivery(current, entries)
        check = update_delivery(current, region="cn", entries=[r for r in entries if r["kind"] != "repair"])
        yield "update-check", check
        yield "update-check-en", update_delivery(quality_delivery("balanced", lang="en",
            settings={"status":"private_encoded"}), region="global")
        history.record(check)
        yield "health-history", history.show()
        yield "health-history-en", history.show(days=30, lang="en")


@patch("scripts.quality_trial.datetime", SampleClock)
@patch("scripts.health_history.datetime", SampleClock)
@patch.object(diag, "datetime", SampleClock)
@patch("scripts.quality_advice.datetime", SampleClock)
@patch("scripts.quality_profiles.datetime", SampleClock)
@patch("scripts.repair_session.datetime", SampleClock)
@patch("scripts.report_decision.datetime", SampleClock)
@patch("scripts.report_html_report._dt", SimpleNamespace(datetime=SampleClock, timezone=timezone))
def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, report in (*examples(), *reader_examples(), *history_examples()):
        report["sample_note"] = ("Simulated example · No real changes made" if report["lang"] == "en"
                                 else "演示样例 · 模拟数据，未对真实设备执行操作")
        html = render_html_report(report)
        (OUTPUT / f"{name}.html").write_text(html, encoding="utf-8", newline="\n")
        if "repair_plan" not in report:
            print(name, report["comparison"]["versions"]["summary"] if "comparison" in report else report["mode"])
            continue
        plan = report["repair_plan"]
        print(name, report["analysis"]["cause"], [(i["code"], i["id"], i["status"]) for i in plan["agent"] + plan["manual"]])


if __name__ == "__main__":
    main()
