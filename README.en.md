# Nikki Doctor · 暖暖诊所

[简体中文](README.md) · **English**

> Explore Miraland with peace of mind.

Nikki Doctor is an unofficial AI Skill for **Infinity Nikki on Windows**. It distinguishes crashes, freezes, stalled loads, low FPS, stutter, sign-in failures, disconnections and high latency. You can also get graphics advice, review shader caches or compare several tests in the same scene.

**This guide covers the v0.8.0 source and local builds.** [Build a ZIP from source](CONTRIBUTING.md) or check [GitHub Releases](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases) for published versions.

[Changes in v0.8.0](CHANGELOG.md) · [38 sample reports](evidence/quality-review/README.md) · [v0.6.1 user guide](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.6.1/README.en.md)

## Get started

Use an assistant that supports local Skills on your gaming PC. Local checks need Python 3.10 or later, Windows PowerShell and CIM. The Skill uses the standard library and installs nothing. If permissions or software are missing, the assistant can still work from your description and optional redacted readings. It will explain which checks it could not run.

1. This version adds connection checks, sensor readings, case references and backup verification. After building, choose `infinity-nikki-doctor-0.8.0.zip` in `dist`. Platforms that require bilingual metadata can use the separate `-marketplace.zip` build. Both packages include the same diagnostic tools.
2. Import the ZIP if your assistant supports it. For manual installation, extract the entire `infinity-nikki-doctor` folder into your assistant’s Skills directory. You should see [SKILL.md](infinity-nikki-doctor/SKILL.md), `scripts`, `assets`, and `references` directly inside that folder.
3. Enable the Skill in your assistant and start a new chat. Mention the approximate time, what you were doing, and what happened next.

> Use Nikki Doctor to check why the game closed when I teleported to Florawish around 8 pm. There was no error message. Give me a report in English.

Nikki Doctor matches game logs to Windows events around that time. The initial check is read-only. You decide what to try after reviewing the report.

<details>
<summary>Check Python and verify the download</summary>

The local build script produces only a ZIP. If a trusted source provides a checksum file for the same version, compare the ZIP’s SHA-256 with the entry for its exact filename. For example, download the ZIP and `SHA256SUMS.txt` from the [v0.6.1 release](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.6.1) and open PowerShell in the folder containing both files.

```powershell
Get-Content -LiteralPath '.\SHA256SUMS.txt'
Get-FileHash -LiteralPath '.\infinity-nikki-doctor-0.6.1.zip' -Algorithm SHA256
```

**Check the v0.8.0 runtime.** After extracting v0.8.0, run this command from the `infinity-nikki-doctor` folder. Keep the interpreter path private.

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
| Review a disconnect | “I was sent back to the sign-in screen on the global server. Check my local records first.” |
| Compare readings | “Can you match my sensor export with the frame intervals?” [See two overlapping traces](evidence/quality-review/overlap-en.html). |
| Compare retests | “Use the summary I selected. After turning off the overlay, I tried the same teleport three times in 30 minutes without a crash. What changed?” |

The HTML report opens in **Summary**, with the likely cause, supporting evidence, open questions, and next steps. Switch to **Technical** to see the timeline, error codes, hardware details, and log excerpts. For an offline preview, choose a file from the [sample index](evidence/quality-review/README.md) or open the [English sample](evidence/quality-review/english.html). Click **Download raw file** on GitHub, then open the HTML file in your browser. All diagnostic inputs are simulated. The step cards include visual guides, conditions, verification and recovery instructions.

### Read performance charts

Open the [frame-time example](evidence/quality-review/frames-en.html) for displayed and application frame intervals, 1% Low, and long frames. The red marker appears when an incident aligns with the data. Readings up to 30 seconds before and after it are assessed separately. Only the earlier window informs a trial setting.

Windows counters measure system load. Import frame times from existing recordings. Temperatures and power can come from files or, with separate approval, an already running LibreHardwareMonitor or OpenHardwareMonitor provider. Select your own CSV or JSON, or provide redacted screenshots or text in chat. No extra monitoring software is required.

## What you control

The initial diagnosis is read-only. Timed sampling and cache cleanup stay off. You only need to decide what to approve if the assistant lists actions it can perform in this session.

- **A items** are tasks the assistant can help with. To approve specific items, send a separate message such as `Run A1` or `Run A1, A3` using the current list. `Run all AI actions` approves all current A items. Approval buttons only copy text. You can stop at any time. Previous approvals expire.
- **U items** are steps you perform, such as changing graphics settings or testing the game. Nikki Doctor leaves game files, the registry, and anti-cheat components untouched. It won’t install drivers or restart your PC.
- **Website checks are optional.** First match local records to the incident time and region. A separately approved check resolves one fixed official site and attempts one public TCP 443 connection. It cannot determine in-game latency. [View a simulated result](evidence/quality-review/latency-en.html).
- **Website checks and local sensors each require a single-item reply.** Check the site or provider in the current proposal and send `Run A1`. Bulk approval does not apply to these checks.
- **Timed sampling is off by default.** Approve the [monitoring item](evidence/quality-review/monitor.html) separately in chat to observe system load for about 120 seconds. On the command line, specifying `--monitor-seconds` starts sampling directly.
- **Checking cache usage ends with a preview.** You can review folders, file counts, and sizes without changing any files.
- **Cache cleanup and restoration require two confirmations.** Close the game and launcher. The first approval allows a preview only, even if you approved all A items. Check the scope, backup location, and risks. If there are files to clear or restore, send the exact follow-up prompt, such as `Confirm cache cleanup A1` or `Confirm cache restore A1`. Cleanup verifies backups before deletion. Restoration adds only missing files. Rebuilding shaders can briefly cause stutter.

> **Stop testing if your PC shows a blue screen, restarts unexpectedly, loses power, or reports a serious hardware error.** Save your work and contact device support.

## Privacy and follow-up

Diagnostics default to offline. Reports always work offline. Only a separately approved website check makes a connection from your device. DNS and website providers can see normal connection metadata. No diagnostics are uploaded. The host assistant can review official game notices, vendor releases and public community reports online. It labels them separately and checks dates and versions. Its privacy settings govern chat messages and tool output. Review both report views before sharing excerpts. Keep raw logs, crash dumps, and full reports private.

To compare sessions, ask to save a redacted JSON summary for that run. This is optional and off by default. The summary includes selected device details, readings, timestamps, and test results. It excludes raw logs, images, paths, and approvals. Select that file explicitly next time. A short test without another crash tells you how long the game ran successfully. It can’t establish a permanent fix. For the same problem, a summary keeps the baseline and up to nine recent retests. Older v1 summaries remain readable. See the [multi-round example](evidence/quality-review/retests.html).

### References and personal cases

The bundle includes five vendor entries, four game notices and seven public Steam discussions. Each includes a source date and a review date. The assistant checks official sources as needed for new versions and references older than 30 days. Vendor notices and player anecdotes cannot establish what caused a crash. Select up to eight redacted summaries with `--case-summary` for historical context. These records stay separate from the current retest. No folder scanning, automatic collection or uploads.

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

Just before you start the retest, use PowerShell to record the start time and UTC offset. Keep the window open and run the comparison in the same session after the retest.

```powershell
$testAt = Get-Date -Format o
```

This example describes one 30-minute run with the overlay off. Enter the actual duration, number of runs, changes, and outcome. Use `--test-result recurred` if the game crashed again. Keep `--same-scene` only if you tested the same scene. If you’re recording an earlier test, replace `$testAt` with its actual start time including the UTC offset.

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom crash_in_play --compare-with "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at $testAt --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-retest.html"
```

Add `--summary-out "$HOME\nikki-second.json"` only if you want to keep this round for a later comparison.

**5. Import an existing file or start a timed sample.**

Choose one command. In the first, replace the example filename with your own. The second starts sampling immediately for the selected duration (2–600 seconds). Press Ctrl+C to stop it. See [monitoring formats and limits](infinity-nikki-doctor/references/performance.md) for clock and sensor selection.

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom performance --scenario photo --target-fps 60 --monitor-file "$HOME\frames.csv" --format html --output "$HOME\nikki-photo.html"
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom performance --scenario home --monitor-seconds 120 --format html --output "$HOME\nikki-home.html"
```

By default, the script writes redacted Markdown to standard output (the terminal). Use `--format json` for [structured data](infinity-nikki-doctor/references/schema.md). To save a copy with `--output`, use `.html` for HTML and `.md` for Markdown. For compatibility, JSON reports saved with `--output` also require `.md`. Use `--summary-out` with a new `.json` filename to save a separate redacted summary for retests.

If you know when the incident happened, include the time and UTC offset with `--incident-at`. Run `python -B .\scripts\run_diagnosis.py --help` for more options.

### Check local events, reference a case or verify a backup

Choose the relevant command and supply the actual date, region and file paths. The backup check reads the manifest and checks file integrity without issuing a restore token. For targeted previews and cleanup, keep the same `--targets` on both commands. See the [cache guide](infinity-nikki-doctor/scripts/clean_README.md).

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom disconnect --region global --incident-at "2026-12-25T20:31:00+08:00"
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom performance --scenario world --case-summary "$HOME\case.json"
python -X utf8 -B .\scripts\clean_cache.py verify --manifest "D:\NikkiBackup\example\manifest.json"
```

## Contribute

[Contributing guide](CONTRIBUTING.md) · [Report an issue](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues) · [MIT license](LICENSE)

Nikki Doctor is an independent community project with no official affiliation or endorsement. Infinity Nikki and related trademarks belong to their respective owners.
