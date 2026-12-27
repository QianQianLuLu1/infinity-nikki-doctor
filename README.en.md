# Nikki Doctor · 暖暖诊所

[简体中文](README.md) · **English**

> Explore Miraland with peace of mind.

Nikki Doctor is an unofficial AI Skill for **Infinity Nikki on Windows**. It distinguishes crashes, freezes, stalled loads, low FPS and stutter. You can also get graphics advice, review shader caches or compare several tests in the same scene.

**The source tree contains v0.7.0. It has not been published to GitHub.** Use the local `infinity-nikki-doctor-0.7.0.zip` or follow the [build instructions](CONTRIBUTING.md). Platforms that require bilingual metadata can use the `-marketplace.zip` build. Both include the same diagnostic tools.

[Changes in v0.7.0](CHANGELOG.md) · [27 sample reports](evidence/quality-review/README.md) · [Previous public release v0.6.1](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.6.1)

## Get started

Use an assistant that supports local Skills on your gaming PC. Local checks need Python 3.10 or later, Windows PowerShell and CIM. The Skill uses the standard library and installs nothing. If permissions or software are missing, the assistant can still work from your description and optional redacted readings. It will explain which checks it could not run.

1. Locate the local v0.7.0 ZIP. If you choose the previous public version, use the matching Skill ZIP on that release page. Monitoring, the additional scenes and multi-round history require v0.7.0.
2. Import the ZIP if your assistant supports it. For manual installation, extract the entire `infinity-nikki-doctor` folder into your assistant’s Skills directory. You should see [SKILL.md](infinity-nikki-doctor/SKILL.md), `scripts`, `assets`, and `references` directly inside that folder.
3. Enable the Skill in your assistant and start a new chat. Mention the approximate time, what you were doing, and what happened next.

> Use Nikki Doctor to check why the game closed when I teleported to Florawish around 8 pm. There was no error message. Give me a report in English.

Nikki Doctor matches game logs to Windows events around that time. The initial check is read-only. You decide what to try after reviewing the report.

<details>
<summary>Check Python and verify the download</summary>

Open PowerShell in the folder containing the ZIP and run these commands.

```powershell
Get-Content -LiteralPath '.\SHA256SUMS-0.7.0.txt'
Get-FileHash -LiteralPath '.\infinity-nikki-doctor-0.7.0.zip' -Algorithm SHA256
```

Check the ZIP against its entry in the checksum file. After extraction, run this from the `infinity-nikki-doctor` folder to check the local runtime. Keep the interpreter path private.

```powershell
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File ".\scripts\check_environment.ps1"
```

Use local scripts in `local` mode. In `conversation` mode or if execution is blocked, continue troubleshooting in chat and keep your security policy unchanged. In the examples below, substitute `& "full path to the interpreter"` for `python` if needed.

</details>

## What to ask

| Goal | Example |
| --- | --- |
| Investigate a freeze | “The game stopped responding in the wardrobe for five minutes, then recovered. What did Windows record?” |
| Analyze stutter | “I can still move around my home, but the frame rate drops from 60 to 40 FPS. I have HWiNFO and PresentMon logs.” |
| Choose graphics settings | “I play at 2560×1440. Which settings should I try first to keep outfit details while aiming for 60 FPS?” |
| Check shader caches | “How much space does my DirectX shader cache use? Just show me the size and file count.” |
| Compare retests | “Use the summary I selected. After turning off the overlay, I tried the same teleport three times in 30 minutes without a crash. What changed?” |

The report starts with the likely cause, supporting evidence, open questions, and next steps. Switch to **Professional mode** to see the timeline, error codes, hardware details, and log excerpts. For an offline preview, choose a file from the [sample index](evidence/quality-review/README.md) or open the [English sample](evidence/quality-review/english.html). Click **Download raw file** on GitHub, then open the HTML file in your browser. All samples use simulated data.

### Read performance charts

Open the [frame-time example](evidence/quality-review/frames-en.html) for displayed and application frame intervals, 1% Low, and long frames. The red marker appears when an incident aligns with the data. Readings up to 30 seconds before and after it are assessed separately. Only the earlier window informs a trial setting.

Windows counters measure system load. Frame timing, temperatures and power need existing external data. Select your own CSV or JSON, or provide redacted screenshots or text in chat. No extra monitoring software is required.

## What you control

- **Timed sampling is off by default.** Approve the current monitoring item in chat to observe system load for about 120 seconds. You can cancel the check.

- **A items** are tasks the assistant can help with. To approve specific items, send a separate message such as `Run A1` or `Run A1, A3` using the current list. `Run all AI actions` approves all current A items. Report buttons only copy text. You can stop at any time. Previous approvals expire.
- **U items** are steps you perform, such as changing graphics settings or testing the game. Nikki Doctor leaves game files, the registry, and anti-cheat components untouched. It won’t install drivers or restart your PC.
- **Cache cleanup and restoration require two confirmations.** Close the game and launcher. The first approval allows a preview. Check the folders, file count, size, backup location, and risks before sending the exact follow-up prompt, such as `Confirm cache cleanup A1` or `Confirm cache restore A1`. Cleanup verifies backups before deletion. Restoration adds only missing files. Rebuilding shaders can briefly cause stutter.

> **Stop testing if your PC shows a blue screen, restarts unexpectedly, or reports a serious hardware error.** Save your work and contact device support.

## Privacy and follow-up

The Python scripts and offline HTML reports make no network requests. The host assistant can review official game notices, vendor releases and public community reports online. It labels them separately and checks dates and versions. Its privacy settings govern chat messages and tool output. Review both report views before sharing excerpts. Keep raw logs, crash dumps, and full reports private.

To compare sessions, ask to save a redacted JSON summary for that run. This is optional and off by default. The summary includes selected device details, readings, timestamps, and test results. It excludes raw logs, images, paths, and approvals. Select that file explicitly next time. A short test without another crash tells you how long the game ran successfully. It can’t establish a permanent fix. For the same problem, a summary keeps the baseline and up to nine recent retests. Older v1 summaries remain readable. See the [multi-round example](evidence/quality-review/retests.html).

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
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom crash_in_play --compare-with "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at "2026-12-25T20:00:00+08:00" --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-retest.html"
```

Add `--summary-out "$HOME\nikki-second.json"` only if you want to keep this round for a later comparison.

**5. Import an existing file or start a timed sample.**

Choose one command. In the first, replace the example filename with your own. The second starts sampling immediately for the selected duration (2–600 seconds). Press Ctrl+C to stop it. See [monitoring formats and limits](infinity-nikki-doctor/references/performance.md) for clock and sensor selection.

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom performance --scenario photo --target-fps 60 --monitor-file "$HOME\frames.csv" --format html --output "$HOME\nikki-photo.html"
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom performance --scenario home --monitor-seconds 120 --format html --output "$HOME\nikki-home.html"
```

Run `python -B .\scripts\run_diagnosis.py --help` for more options. The default output is redacted Markdown. Use `--format json` for [structured data](infinity-nikki-doctor/references/schema.md).

## Contribute

[Contributing guide](CONTRIBUTING.md) · [Report an issue](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues) · [MIT license](LICENSE)

Nikki Doctor is an independent community project with no official affiliation or endorsement. Infinity Nikki and related trademarks belong to their respective owners.
