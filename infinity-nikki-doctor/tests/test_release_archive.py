"""Build a real release in a temporary directory and exercise only its extracted files."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT.parent / "tools" / "package_skill.py"


def load_packager():
    spec = importlib.util.spec_from_file_location("package_skill", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReleaseArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.packager = load_packager()
        self.packager.DIST_DIR = self.tmp / "dist"

    def test_default_cli_ignores_development_files_but_checks_release_depth(self):
        root = self.tmp / "sample"
        root.mkdir()
        self.packager.RELEASE_FILES = self.tmp / "release_files.txt"
        self.packager.RELEASE_FILES.write_text("SKILL.md\n", encoding="utf-8")
        (root / "SKILL.md").write_text('---\nversion: "1.2.3"\n---\n', encoding="utf-8")
        for rel in ("tests/fixtures/a.log", ".state/x/y", "scripts/__pycache__/a.pyc", "scripts/.tmp",
                    "scripts/debug.py", "assets/private.json", "references/notes.md", "player.log", "scripts/game.log"):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

        target = self.packager.DIST_DIR / "sample-1.2.3.zip"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, self.packager.main([str(root)]))
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(["sample/SKILL.md"], archive.namelist())
        original = target.read_bytes()
        (root / "scripts" / "tests").mkdir()
        (root / "scripts" / "tests" / "x.py").touch()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(2, self.packager.main([str(root)]))
        self.assertEqual(original, target.read_bytes())
        self.assertFalse(target.with_suffix(".zip.partial").exists())

    def test_missing_release_file_aborts_before_writing(self):
        self.packager.RELEASE_FILES = self.tmp / "release_files.txt"
        self.packager.RELEASE_FILES.write_text("SKILL.md\nscripts/missing.py\n", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(2, self.packager.main([]))
        self.assertFalse(self.packager.DIST_DIR.exists())

    def test_suffix_cannot_change_destination(self):
        for suffix in ("../x", r"..\x", "x:y"):
            with self.subTest(suffix=suffix), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    self.packager.main([str(ROOT), "--suffix", suffix])
                self.assertEqual(2, error.exception.code)
        self.assertFalse(self.packager.DIST_DIR.exists())

    def test_marketplace_adds_only_five_top_level_fields_to_its_own_zip(self):
        source = (ROOT / "SKILL.md").read_bytes()
        version = self.packager.read_version(ROOT)
        standard = self.packager.DIST_DIR / f"{ROOT.name}-{version}.zip"
        marketplace = self.packager.DIST_DIR / f"{ROOT.name}-{version}-marketplace.zip"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, self.packager.main([]))
            original = standard.read_bytes()
            self.assertEqual(0, self.packager.main(["--marketplace"]))
        self.assertEqual(original, standard.read_bytes())
        self.assertEqual(source, (ROOT / "SKILL.md").read_bytes())

        skill = f"{ROOT.name}/SKILL.md"
        with zipfile.ZipFile(standard) as before, zipfile.ZipFile(marketplace) as after:
            self.assertIsNone(after.testzip())
            self.assertCountEqual(before.namelist(), after.namelist())
            for name in before.namelist():
                if name != skill:
                    self.assertEqual(before.read(name), after.read(name), name)
            start, header, body = after.read(skill).split(b"---", 2)
        _, source_header, source_body = source.split(b"---", 2)
        self.assertEqual(b"", start)
        self.assertEqual(source_body, body)
        source_lines = source_header.decode("utf-8").splitlines()
        expected = {
            "version": version,
            "display_name": "暖暖诊所",
            "display_name_en": "Nikki Doctor",
            "description_zh": next(line.partition(":")[2].strip() for line in source_lines
                                   if line.startswith("  display_description:")),
            "description_en": "Troubleshoot Infinity Nikki crashes, stutter, sign-in and connectivity on Windows. "
                              "Compare graphics tests and check updates. Opt in to local history for recurring symptoms and monthly trends. "
                              "Offline by default. Review time, difficulty and restart needs before approving a repair.",
        }
        added = {}
        preserved = []
        for line in header.decode("utf-8").splitlines():
            key, _, value = line.partition(":")
            if key in expected:  # Keep indentation significant so metadata.version cannot satisfy version.
                self.assertNotIn(key, added)
                added[key] = value.strip().strip('"').strip("'")
            else:
                preserved.append(line)
        self.assertEqual(expected, added)
        self.assertTrue(all(value.strip() for value in added.values()))
        self.assertEqual(source_lines, preserved)
        with zipfile.ZipFile(marketplace) as archive:
            archive.extractall(self.tmp / "marketplace")
        self._exercise_installation(self.tmp / "marketplace" / ROOT.name)

    def test_marketplace_rejects_missing_or_conflicting_fields_before_publishing(self):
        root = self.tmp / ROOT.name
        root.mkdir()
        self.packager.RELEASE_FILES = self.tmp / "release_files.txt"
        self.packager.RELEASE_FILES.write_text("SKILL.md\n", encoding="utf-8")
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        description = next(line for line in text.splitlines() if line.startswith("  display_description:"))
        cases = {
            "missing": text.replace(description, "", 1),
            "blank": text.replace(description, '  display_description: "  "', 1),
            "conflict": text.replace("---\n", "---\ndisplay_name: Existing\n", 1),
        }
        for case, invalid in cases.items():
            with self.subTest(case=case), contextlib.redirect_stderr(io.StringIO()):
                (root / "SKILL.md").write_text(invalid, encoding="utf-8")
                self.assertEqual(2, self.packager.main([str(root), "--marketplace"]))
                self.assertFalse(list(self.packager.DIST_DIR.glob("*")))

    def test_zip_matches_source_and_runs_offline_without_source_imports(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, self.packager.main([str(ROOT), "--suffix", "smoke"]))
        target = self.packager.DIST_DIR / f"{ROOT.name}-{self.packager.read_version(ROOT)}-smoke.zip"
        # Independent inventory, so a broken shipped_files() cannot validate itself.
        files = [ROOT / name for name in ("SKILL.md", "LICENSE", "NOTICE")]
        for folder in ("scripts", "assets", "references"):
            files.extend(p for p in (ROOT / folder).iterdir() if p.is_file() and not p.name.startswith(".")
                         and (p.suffix in {".py", ".md", ".json", ".ps1"} or p.name == "guide.html"))
        expected = {p.relative_to(ROOT.parent).as_posix(): p for p in files}
        with zipfile.ZipFile(target) as archive:
            self.assertIsNone(archive.testzip())
            self.assertCountEqual(expected, archive.namelist())
            for entry in archive.infolist():
                self.assertEqual(zipfile.ZIP_DEFLATED, entry.compress_type)
                self.assertEqual(expected[entry.filename].read_bytes(), archive.read(entry), entry.filename)
            archive.extractall(self.tmp / "unpacked")

        self._exercise_installation(self.tmp / "unpacked" / ROOT.name)

    def _exercise_installation(self, extracted):
        cwd = self.tmp / "unrelated"
        cwd.mkdir()
        # -I ignores PYTHONPATH and the current directory, -S disables site packages.
        for args in (
            [str(extracted / "scripts" / "run_diagnosis.py"), "--help"],
            [str(extracted / "scripts" / "clean_cache.py"), "plan", "--help"],
            [str(extracted / "scripts" / "clean_cache.py"), "verify", "--help"],
            [str(extracted / "scripts" / "matrix_run.py"), "--help"],
            [str(extracted / "scripts" / "quality_profiles.py"), "--help"],
            [str(extracted / "scripts" / "health_history.py"), "--help"],
            ["-c", OFFLINE_CHECK, str(extracted)],
        ):
            with self.subTest(entry=args[0]):
                run = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", "-X", "utf8", *args],
                    cwd=cwd, capture_output=True, encoding="utf-8", timeout=30,
                )
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertTrue(run.stdout.strip())


# Run in a separate interpreter. No test fixtures or repository paths are passed in.
OFFLINE_CHECK = r"""
import contextlib, io, json, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

root = Path(sys.argv[1])
sys.path.insert(0, str(root))
os.environ["LOCALAPPDATA"] = str(Path.cwd())

def offline(event, args):
    if event == "subprocess.Popen" or event.startswith("socket."):
        raise AssertionError(event)

sys.addaudithook(offline)
from scripts import clean_cache, matrix_run, report_i18n, run_diagnosis as diag
from scripts.actions_approval import approve_plan, start_next, stop_plan
from scripts.actions_plan import build_cache_plan
from scripts.report_decision import cache_delivery, prepare_delivery
from scripts.diagnosis_summary import build_summary
from scripts.quality_advice import quality_delivery
from scripts import quality_profiles as profiles, health_history as health
from scripts.quality_trial import compare_quality
from scripts.retest_ui import JS as retest_script
from scripts import html_about, html_motion
from scripts.report_html_report import render_html_report
from scripts.update_check import review_delivery
from scripts.repair_preparation import preparation_text

# Exercise the actual parsers, analysis, redaction and renderers with synthetic data.
for name, result in {
    "collect_raw_cim": {"ok": True, "blocks": {"processes": []}},
    "discover_game_path": {"found": False},
    "collect_gpu_usage": {},
    "build_runtime_report": {},
    "inspect_path_and_storage": {},
    "scan_shader_caches": [],
    "inspect_game_layout": {},
    "inspect_game_config": {},
    "collect_crash_events": {"ok": True, "events": []},
    "collect_log_sources": {"status": "not_found"},
    "collect_wer_files": {},
}.items():
    setattr(diag, name, Mock(return_value=result))
clean_cache.collect_raw_cim = diag.collect_raw_cim
clean_cache.discover_game_path = diag.discover_game_path

def invoke(entry, *argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert entry(list(argv)) == 0, argv
    return out.getvalue()

assert diag.load_official_links() and diag.load_official_known_issues()
assert diag.load_tier_map()["tiers"]
from scripts.knowledge import _catalog
assert all(_catalog(key)[1] for key in ("driver_issues", "version_notes"))
assert not (root / "assets" / "public_cases.json").exists()
assert (root / "scripts" / "check_network.ps1").is_file()
assert (root / "scripts" / "check_environment.ps1").is_file()
from scripts.repair_session import RepairSession
from scripts.error_guidance import read_popup
assert (root / "scripts" / "repair_windows.ps1").is_file()
assert (root / "references" / "windows_repairs.md").is_file()
assert read_popup("DXGI_ERROR_DEVICE_REMOVED") == ["0x887A0005"]
trial = RepairSession.requested("verify_client", facts={"verify_requested":True, "space_checked":True, "channel":"steam"})
assert trial.report["repair_plan"]["approval_prompt"] == "执行 A1"
assert trial.report["repair_plan"]["purpose"] == "windows_repair"
card = trial.report["repair_plan"]["agent"][0]
hint = preparation_text(card, "zh-CN")
assert card["preparation"]["restart"] == "game" and hint and hint in render_html_report(trial.report)
guide = (root / "assets" / "guide.html").read_text(encoding="utf-8")
assert 'id="catalog"' in guide and 'id="app"' in guide and retest_script.strip() in guide
assert "trialSources" in guide and "trialMaxSamples" in guide
assert guide.count(html_about.render_about()) == 1
assert (root / "references" / "quality_profiles.md").is_file()
assert read_popup("WSAECONNREFUSED") == ["WSA 10061"]
assert len(_catalog("version_notes")[1]) >= 20
for lang in ("zh-CN", "en"):
    catalog = report_i18n.load_catalog(lang)
    info = report_i18n.catalog_completeness(lang)
    assert catalog and not info["missing"] and not info["extra"]
    report = json.loads(invoke(diag.main, "--lang", lang, "--format", "json", "--emit-actions"))
    assert report["lang"] == lang and report["redaction"]["applied"]
    reviewed = prepare_delivery(report, capabilities={})
    assert reviewed["analysis"]["cause"] and reviewed["analysis"]["basis"]
    assert reviewed["repair_plan"]["status"] == "unavailable"
    assert not [p for p in report["probes"] if p["status"] == "error"]
    html = invoke(diag.main, "--lang", lang, "--format", "html")
    assert f'<html lang="{lang}">' in html and catalog["html.title"] in html
    assert html.count(html_about.render_about(lang)) == 1
    for source in (html_motion.CSS, html_motion.JS, html_about.CSS):
        assert guide.count(source.strip()) == html.count(source.strip()) == 1
    brand = "Nikki Doctor · 暖暖诊所" if lang == "zh-CN" else "Nikki Doctor"
    assert brand in html.split("<footer>")[1] and brand in html.split("</title>")[0]
    assert all(f'id="{key}"' in html for key in ("analysis", "agent-plan", "manual-plan", "mode-professional"))
    assert 'class="copy-phrase"' not in html
    assert html.count('class="copy-summary"') == 2 and 'class="preview-community" open' in html
    pending = json.loads(invoke(diag.main, "--lang", lang, "--format", "json",
                                "--symptom", "crash_in_play", "--choose-incident"))
    assert pending["analysis"]["incident_choices"] == []
    assert not pending["repair_plan"]["agent"] and not pending["repair_plan"]["manual"]
    metrics = Path.cwd() / f"private-ping-{lang}.csv"
    metrics.write_text("elapsed_s,game_ping_ms,fps,packet_loss_pct\n" + "".join(
        f"{i*2},{34 if i < 4 else 129},60,{3 if i==6 else 0}\n" for i in range(9)), encoding="utf-8")
    trial = json.loads(invoke(diag.main, "--lang", lang, "--format", "json", "--symptom", "high_latency",
                              "--monitor-file", str(metrics), "--monitor-start", "2026-12-25T11:59:44Z",
                              "--incident-at", "2026-12-25T12:00:00Z", "--game-version", "3.0"))
    assert trial["analysis"]["scope"]["game_timing"]["pattern"] == "network"
    assert 'class="paired-chart"' in render_html_report(trial)
    assert "private-ping" not in str(trial)
    after = build_summary(trial)
    assert trial["analysis"]["scope"]["game_timing"]["loss_max_pct"] == 3
    assert after["performance"]["packet_loss_pct"] > 0 and after["performance"]["ping_step_ms"] > 0
    assert after["performance"]["sample_fps"] == 60 and after["performance"]["game_ping_ms"] > 80
    after["diagnosed_at"] = "2026-12-25T12:30:00Z"
    before = dict(after, diagnosed_at="2026-12-24T12:30:00Z", incident_at="2026-12-24T12:00:00Z",
                  test=dict(after["test"], game_version="2.9"))
    docs = [Path.cwd() / f"private-{name}-{lang}.json" for name in ("old", "new")]
    for path, obj in zip(docs, (before, after)):
        path.write_text(json.dumps(obj), encoding="utf-8")
    calls = diag.collect_raw_cim.call_count
    result = invoke(diag.main, "--lang", lang, "--compare-summaries", *map(str, docs), "--format", "html")
    assert diag.collect_raw_cim.call_count == calls and 'class="version-table"' in result
    assert 'class="copy-summary"' not in result and 'class="copy-phrase"' not in result and "private-" not in result
    baseline = dict(before, diagnosed_at="2020-01-01T00:00:00Z", incident_at=None)
    docs[0].write_text(json.dumps(baseline), encoding="utf-8")
    update = json.loads(invoke(diag.main, "--lang", lang, "--feedback-for", str(docs[0]), "--format", "json",
                               "--test-at", "2020-01-02T12:30:00Z", "--test-result", "no_recurrence",
                               "--test-minutes", "20", "--test-runs", "1"))
    assert update["mode"] == "feedback" and not update["repair_plan"]["agent"]
    assert 'id="retest-editor"' in render_html_report(update)
    assert diag.collect_raw_cim.call_count == calls
    scene = json.loads(invoke(diag.main, "--lang", lang, "--symptom", "loading_stall", "--scenario", "teleport",
                              "--game-version", "3.0", "--format", "json"))
    assert scene["knowledge"]["versions"][0]["status"] == "guidance"
    notebook = dict(report, system={"portable":{"supply":"battery","saving":True}})
    checked = prepare_delivery(notebook, capabilities={})
    assert 'class="laptop"' in render_html_report(checked)
    markdown = invoke(diag.main, "--lang", lang, "--format", "markdown")
    assert catalog["ov.title"] in markdown and brand in markdown
    assert report["repair_plan"]["schema_version"] == "repair_plan.v3"
    network = json.loads(invoke(diag.main, "--lang", lang, "--format", "json",
                                "--symptom", "disconnect", "--region", "cn"))
    assert not network["repair_plan"]["agent"] and network["network"]["region"] == "cn"
    assert "public" not in network["knowledge"] and "steamcommunity.com" not in str(network)
    offered = prepare_delivery(network, capabilities={"network_check": True})
    assert [item["id"] for item in offered["repair_plan"]["agent"]] == ["network_check"]
    assert 'class="step-map"' in render_html_report(offered)
    perf = json.loads(invoke(diag.main, "--lang", lang, "--format", "json",
                             "--symptom", "performance", "--scenario", "world"))
    assert "LibreHardwareMonitor" not in str(perf["repair_plan"]["agent"])
    sensors = prepare_delivery(perf, capabilities={"diagnostics": True, "sensor_read": True}, monitor_source="lhm")
    assert "LibreHardwareMonitor" in str(sensors["repair_plan"]["agent"])
    assert cache_delivery("offline-verify", lang=lang, verify=True)["repair_plan"]["agent"][0]["id"] == "cache_verify"
    summary = build_summary(reviewed)
    assert "repair_plan" not in summary and summary["schema_version"] == "diagnosis_summary.v3"
    compared = prepare_delivery(report, observations={"stability":["bsod"]}, previous=summary)
    assert not compared["comparison"]["comparable"]
    assert not compared["repair_plan"]["agent"]
    assert compared["repair_plan"]["manual"][0]["id"] == "system_support"
    frames = Path.cwd() / f"private-{lang}.csv"
    frames.write_text("Application,CPUStartTime,FrameTime,DisplayedTime,FrameType\n" +
                      "".join(f"X6Game.exe,{20*i},20,20,Application\n" for i in range(150)), encoding="utf-8")
    target = Path.cwd() / f"example-{lang}.json"
    args = ["--lang", lang, "--monitor-file", str(frames), "--scenario", "wardrobe",
            "--monitor-start", "2026-12-25T11:59:59Z", "--incident-at", "2026-12-25T12:00:00Z"]
    performance = json.loads(invoke(diag.main, *args, "--format", "json", "--summary-out", str(target)))
    assert performance["triage"]["branch"] == "performance" and performance["triage"]["scenario"] == "wardrobe"
    assert performance["analysis"]["scope"]["trace_offsets"] == [1]
    assert performance["monitoring"][0]["frames"]["display"]["low_1"] == 50
    exported = json.loads(target.read_text(encoding="utf-8"))
    assert exported["schema_version"] == "diagnosis_summary.v3" and exported["performance"]["display_fps"] == 50
    assert exported["history"] == [] and "points" not in str(exported) and "private-" not in str(performance)
    imported = json.loads(invoke(diag.main, *args, "--format", "json", "--case-summary", str(target)))
    assert len(imported["knowledge"]["personal"]) == 1 and "prior_rounds" not in imported
    assert "personal" not in str(build_summary(imported))
    chart = invoke(diag.main, *args, "--format", "html", "--compare-with", str(target))
    assert 'class="trace-event"' in chart and 'class="trace-line"' in chart
    assert catalog["html.title.performance"] in chart and catalog["history.title"] in chart
    for goal in ("balanced", "smooth", "visuals"):
        quality = quality_delivery(goal, lang=lang, resolution="1920x1080", target_fps=60)
        assert quality["skill_version"] == report["skill_version"]
        assert not quality["repair_plan"]["agent"] and quality["quality_advice"]["settings"]
        assert len(quality["quality_advice"]["adjustments"]) == 8
        assert catalog["html.title.quality"] in render_html_report(quality)
    diag.collect_quality_hardware = Mock(return_value={})
    diag.inspect_quality_settings = Mock(return_value={})
    assert health.enable()["state"] == "active"
    calls = diag.collect_raw_cim.call_count
    check = json.loads(invoke(diag.main, "--update-check", "--lang", lang, "--format", "json"))
    assert check["mode"] == "update_check" and "repair_plan" not in check
    assert diag.collect_raw_cim.call_count == calls
    assert len(check["checkup"]["items"]) == 6
    assert health.show()["count"] == 1
    assert 'class="insight"' in invoke(health.main, "show", "--format", "html", "--lang", lang)
    now = datetime.now(timezone.utc)
    for days in (2, 1):
        stamp = (now - timedelta(days=days)).isoformat(timespec="seconds")
        incident = dict(reviewed, generated_at_utc=stamp, triage={"branch": "crash_in_play"},
                        analysis=dict(reviewed["analysis"], incident_at=stamp))
        current = review_delivery(incident, health.active_entries())
        assert bool(current.get("recurrence")) == (days == 1)
        assert health.record(current) == "saved"
    history = health.show(days=30, lang=lang)
    assert history["recurrence"][0]["count"] == history["crash_count"] == 2
    assert sum(row["crashes"] or 0 for row in history["trends"]["months"]) == 2
    assert 'data-metric="crashes"' in render_html_report(history)
    assert health.clear(confirmation=health.clear()["confirm_token"])["count"] == 0
    health.pause()
    def series(start, value):
        return [{"source":"game", "at":f"2026-12-23T12:00:{start+i:02}Z", "readings":{"fps":value}} for i in range(11)]
    trial_data = compare_quality(series(0, 42), series(20, 56), same_scene=True, same_conditions=True, lang=lang)
    assert trial_data["trial"]["deltas"]["fps"] == 14 and "+14" in render_html_report(trial_data)
    for name, goal, scene in (("Weekend", "visuals", "photo"), ("跑图", "smooth", "world")):
        q = quality_delivery(goal, lang=lang, scenario=scene, target_fps=60)
        assert profiles.save_profile(name, q)["status"] == "saved"
    diff = profiles.compare_profiles("Weekend", "跑图", lang=lang)
    assert 'class="version-table"' in render_html_report(diff) and "repair_plan" not in diff
    for name in ("Weekend", "跑图"):
        preview = profiles.delete_profile(name)
        assert preview["status"] == "preview"
        assert profiles.delete_profile(name, confirmation=preview["confirm_token"])["status"] == "deleted"
    assert not profiles.list_profiles()["profiles"]
    cache = cache_delivery("offline-cache", lang=lang, allow_write=False)
    assert cache["skill_version"] == report["skill_version"]
    assert not cache["repair_plan"]["agent"][0]["allow_write"]
    assert cache["repair_plan"]["agent"][0]["preparation"]["restart"] == "none"
    assert catalog["html.title.cache_clean"] in render_html_report(cache)
    pending = build_cache_plan("offline-test", groups=["DirectX"], lang=lang)
    scope = {"current_plan_id": pending["plan_id"]}
    active = approve_plan(pending, pending["approval_prompt"], **scope)
    running = start_next(active, **scope)
    assert running["agent"][0]["operation"] == "cache_preview"
    assert stop_plan(running, **scope)["status"] == "stopped"
matrix = json.loads(invoke(matrix_run.main, "--no-deep", "--json"))
assert matrix["rows"] and matrix["summary"]["fail"] == 0
plan = json.loads(invoke(clean_cache.main, "plan", "--format", "json"))
assert plan["dry_run"] and not plan["write_performed"] and plan["total_files"] == 0
for name, module in sys.modules.items():
    if name == "scripts" or name.startswith("scripts."):
        assert Path(module.__file__).resolve().is_relative_to(root.resolve()), name
print("OK")
"""


if __name__ == "__main__":
    unittest.main()
