"""Synchronize the offline guide's catalog, motion, retest editor and About section."""
from __future__ import annotations

import json
from pathlib import Path
import sys

SKILL = Path(__file__).resolve().parents[1] / "infinity-nikki-doctor"
sys.path.insert(0, str(SKILL))
from scripts import SKILL_VERSION
from scripts.html_about import CSS as ABOUT_CSS, render_about
from scripts.html_motion import CSS as MOTION_CSS, JS as MOTION_JS
from scripts.monitor_metrics import MAX_SAMPLES
from scripts.player_context import SOURCES
from scripts.report_telemetry import _SOURCES as TRACE_SOURCES
from scripts.retest_ui import CSS as RETEST_CSS, JS as RETEST_JS
from scripts.quality_advice import GOALS
from scripts.quality_trial import CHANGES, OPTIONS
from scripts.error_guidance import ATTEMPTS, FREQUENCY, REGIONS
from scripts.scene_guidance import SCENES
from scripts.triage_questionnaire import pick_questions
from scripts.triage_symptom_branches import BRANCHES, branch_label


# English glosses share question and option identities with the dialogue.
EN = {
    "screen_state": ("What happened when you pressed Start?", {"black": "Black or white screen", "desktop": "Back to desktop"}),
    "error_popup": ("Did you see an error message?", {"dll": "Missing DLL or 0xc000007b", "driver": "Graphics driver error", "none": "No message"}),
    "stage": ("Where did progress stop?", {"download": "Downloading", "verify": "Checking files", "after": "Installed but won't start"}),
    "network_env": ("Were you using a game accelerator, VPN or proxy?", {"on": "Yes", "off": "No", "unsure": "Unsure"}),
    "timing": ("How long were you playing?", {"minutes": "A few minutes", "tens": "Over ten minutes", "random": "Time and place vary"}),
    "rt_toggle": ("Does the game still crash with ray tracing off?", {"fixed": "No crash since", "still": "Still crashes", "untested": "Haven't tried"}),
    "reproducible": ("Does it happen in the same place?", {"always": "Every time", "sometimes": "Occasionally"}),
    "ini_history": ("Did you change graphics settings or configuration files beforehand?", {"yes": "Yes", "no": "No", "unknown": "Unsure"}),
    "hang_outcome": ("What happened after the freeze?", {"recovered": "The game recovered", "stuck": "Had to close the game", "exit": "Back to desktop", "black": "Black screen then recovery"}),
    "stall_duration": ("How long did the freeze last?", {"short": "Under a minute", "long": "At least a minute", "unknown": "Unsure"}),
    "loading_stage": ("Where did loading stop?", {"launcher": "Launcher download or verification", "login": "Signing in", "scene": "Map entry or teleport"}),
    "loading_progress": ("Did anything change while you waited?", {"moving": "Slow progress", "stuck": "No change", "unresponsive": "Windows said not responding", "exit": "Back to desktop"}),
    "overclock": ("Any overclock, undervolt, XMP or EXPO?", {"yes": "Yes", "no": "Default settings"}),
    "performance_pattern": ("What did the stutter feel like?", {"steady": "Steadily low FPS", "spikes": "Short freezes", "later": "Worse over time", "first": "First entry"}),
    "performance_scope": ("Is it limited to one scene?", {"specific": "One scene", "all": "Several scenes", "unsure": "Unsure"}),
    "crash_shape": ("Which outcome sounds closest?", {"launch": "Launch failure", "play": "Crash during play", "performance": "Low FPS", "freeze": "Freeze", "loading": "Loading stalled", "black": "Black screen then recovery", "update": "Update failure", "login": "Sign-in failed", "disconnect": "Back to login", "latency": "High ping"}),
    "connection_scope": ("Did other apps lose connectivity too?", {"game": "Only the game", "all": "Other apps too", "unsure": "Unsure"}),
}


def catalog():
    issues = {}
    for branch in BRANCHES:
        questions = []
        for question in pick_questions(branch):
            key = question["key"]
            text, labels = EN[key]
            options = {o["value"]: [o["label"], labels[o["value"]]] for o in question["options"]}
            questions.append({"key": key, "prompt": [question["text"], text], "options": options})
        issues[branch] = {"name": [branch_label(branch), branch_label(branch, True)], "questions": questions}
    return {"changes": {key: OPTIONS[option] for key, option in CHANGES.items()},
            "trialSources": {key: TRACE_SOURCES[key] for key in (*SOURCES, "table", "hwinfo", "presentmon", "lhm_csv")},
            "trialMaxSamples": MAX_SAMPLES,
            "goals": GOALS, "version": SKILL_VERSION, "scenes": SCENES, "issues": issues,
            "attempts": ATTEMPTS, "frequency": FREQUENCY, "regions": REGIONS}


def render_guide(output: Path) -> None:
    """Refresh the embedded sections in a copy of the checked-in guide template."""
    source = (SKILL / "assets" / "guide.html").read_text("utf-8")
    for kind, value in (("about-css", ABOUT_CSS), ("motion-css", MOTION_CSS), ("motion-js", MOTION_JS),
                        ("retest-css", RETEST_CSS), ("retest-js", RETEST_JS)):
        start, end = f"/* {kind} */", f"/* end-{kind} */"
        head, body = source.split(start)
        _, tail = body.split(end, 1)
        source = head + start + value + end + tail
    head, body = source.split("<!-- about -->")
    _, tail = body.split("<!-- end-about -->", 1)
    source = head + "<!-- about -->\n" + render_about() + "\n<!-- end-about -->" + tail
    start = '<script id="catalog" type="application/json">'
    head, body = source.split(start)
    _, tail = body.split("</script>", 1)
    raw = json.dumps(catalog(), ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    output.write_text(head + start + raw + "</script>" + tail, encoding="utf-8", newline="\n")


def main():
    render_guide(SKILL / "assets" / "guide.html")


if __name__ == "__main__":
    main()
