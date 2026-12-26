# Nikki Doctor · 暖暖诊所

[简体中文](README.md) · **English**

> Explore Miraland with peace of mind.

Nikki Doctor is an unofficial AI Skill for **Infinity Nikki on Windows**. It helps you investigate crashes and freezes, choose graphics settings, manage shader caches, and check whether a change helped.

**[Download Nikki Doctor v0.6.1 (ZIP)](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/infinity-nikki-doctor-0.6.1.zip)**

[Release notes](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.6.1) · [SHA-256 checksum](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/SHA256SUMS.txt) · [22 sample reports](evidence/quality-review/README.md)

## Get started

Use the Windows PC you play on. You’ll need Python 3.10 or later, Windows PowerShell, and CIM. The scripts use only the Python standard library. For chat, choose an AI assistant that supports local Skills and can run scripts on that PC.

1. Download `infinity-nikki-doctor-0.6.1.zip` using the link above. If you’re on the release page, skip GitHub’s automatic **Source code** archives.
2. Import the ZIP if your assistant supports it. For manual installation, extract the entire `infinity-nikki-doctor` folder into your assistant’s Skills directory. You should see [SKILL.md](infinity-nikki-doctor/SKILL.md), `scripts`, `assets`, and `references` directly inside that folder.
3. Enable the Skill in your assistant and start a new chat. Mention the approximate time, what you were doing, and what happened next.

> Use Nikki Doctor to check why the game closed when I teleported to Florawish around 8 pm. There was no error message. Give me a report in English.

Nikki Doctor matches game logs to Windows events around that time. The initial check is read-only. You decide what to try after reviewing the report.

<details>
<summary>Check Python and verify the download</summary>

Open PowerShell in the folder containing the ZIP and run these commands.

```powershell
python --version
Get-FileHash -LiteralPath '.\infinity-nikki-doctor-0.6.1.zip' -Algorithm SHA256
```

If Windows can’t find `python`, try `py -3 --version`. Once you’ve confirmed Python 3.10 or later, you can also substitute `py -3` for `python` in the examples below.

Compare the hash with the ZIP entry in [SHA256SUMS.txt](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/SHA256SUMS.txt), ignoring letter case. If they differ, download a fresh copy from the release page before installing.

</details>

## What to ask

| Goal | Example |
| --- | --- |
| Investigate a freeze | “The game stopped responding in the wardrobe for five minutes, then recovered. What did Windows record?” |
| Choose graphics settings | “I play at 2560×1440. Which settings should I try first to keep outfit details while aiming for 60 FPS?” |
| Check shader caches | “How much space does my DirectX shader cache use? Just show me the size and file count.” |
| Compare two sessions | “Use the summary I selected. After turning off the overlay, I tried the same teleport three times in 30 minutes without a crash. What changed?” |

The report starts with the likely cause, supporting evidence, open questions, and next steps. Switch to **Professional mode** to see the timeline, error codes, hardware details, and log excerpts. For an offline preview, choose a file from the [sample index](evidence/quality-review/README.md) or open the [English sample](evidence/quality-review/english.html). Click **Download raw file** on GitHub, then open the HTML file in your browser. All samples use simulated data.

## What you control

- **A items** are tasks the assistant can help with. To approve specific items, send a separate message such as `Run A1` or `Run A1, A3` using the current list. `Run all AI actions` approves all current A items. Report buttons only copy text. You can stop at any time. Previous approvals expire.
- **U items** are steps you perform, such as changing graphics settings or testing the game. Nikki Doctor leaves game files, the registry, and anti-cheat components untouched. It won’t install drivers or restart your PC.
- **Cache cleanup and restoration require two confirmations.** Close the game and launcher. The first approval allows a preview. Check the folders, file count, size, backup location, and risks before sending the exact follow-up prompt, such as `Confirm cache cleanup A1` or `Confirm cache restore A1`. Cleanup verifies backups before deletion. Restoration adds only missing files. Rebuilding shaders can briefly cause stutter.

> **Stop testing if your PC shows a blue screen, restarts unexpectedly, or reports a serious hardware error.** Save your work and contact device support.

## Privacy and follow-up

The Python scripts and offline HTML reports make no network requests. Your assistant may check official notices online. Its privacy settings govern chat messages and tool output. Review both report views before sharing excerpts. Keep raw logs, crash dumps, and full reports private.

To compare sessions, ask to save a redacted JSON summary for that run. This is optional and off by default. The summary includes selected device details, readings, timestamps, and test results. It excludes raw logs, images, paths, and approvals. Select that file explicitly next time. A short test without another crash tells you how long the game ran successfully. It can’t establish a permanent fix.

## Run directly in PowerShell

You can use these commands without an AI assistant. Open PowerShell in the extracted `infinity-nikki-doctor` folder. The scripts use bundled reference data and flag any official information they couldn’t verify. `--lang en` selects English report labels. Source excerpts stay in their original language.

Use new filenames in an existing folder outside game, system, and cache directories. `$HOME` is your Windows user folder.

**1. Export a report for an unresponsive window.**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom app_hang --format html --output "$HOME\nikki-report.html"
```

**2. Get graphics advice for your resolution and target frame rate.**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --quality-goal balanced --resolution 2560x1440 --target-fps 60
```

**3. Save an optional summary after a crash while teleporting.**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom crash_in_play --scenario teleport --summary-out "$HOME\nikki-first.json"
```

**4. Compare a later test with the summary from step 3.**

Replace the sample time, UTC offset, duration, number of runs, changes, and outcome with your actual results. This example describes one 30-minute run with the overlay off. Use `--test-result recurred` if the game crashed again. Keep `--same-scene` only if you tested the same scene.

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --compare-with "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at "2026-12-25T20:00:00+08:00" --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-retest.html"
```

Run `python -B .\scripts\run_diagnosis.py --help` for more options. The default output is redacted Markdown. Use `--format json` for [structured data](infinity-nikki-doctor/references/schema.md).

## Contribute

[Contributing guide](CONTRIBUTING.md) · [Report an issue](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues) · [MIT license](LICENSE)

Nikki Doctor is an independent community project with no official affiliation or endorsement. Infinity Nikki and related trademarks belong to their respective owners.
