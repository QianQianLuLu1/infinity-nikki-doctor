# Nikki Doctor · 暖暖诊所

[简体中文](README.md) · **English**

> Explore Miraland with peace of mind.

Nikki Doctor is an unofficial AI Skill for **Infinity Nikki on Windows**. It distinguishes crashes, freezes, stalled loads, low FPS, stutter, sign-in failures, disconnections and high latency. You can also get graphics advice, review shader caches or compare several tests in the same scene.

**[Download Nikki Doctor v0.11.0 for Windows](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/infinity-nikki-doctor-0.11.0.zip)** · [Release notes and all downloads](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.11.0) · [Build from source](CONTRIBUTING.md)

You can upgrade directly from v0.9.0. Before trying a Windows repair, see how the report shows [a repair awaiting a restart](evidence/quality-review/repair-restart-en.html).

[Changes in v0.11.0](CHANGELOG.md) · [59 sample reports](evidence/quality-review/README.md) · [v0.9.0 user guide](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.9.0/README.en.md)

**Try the guide.** Ask your assistant to walk you through the questions. Choose answers in chat where supported or respond in your own words. You can also download and open the [offline guide](infinity-nikki-doctor/assets/guide.html), switch to English and choose diagnosis, graphics, cache or retest. Preview your note and copy it back to chat. It runs without Python, collects no device data and sends nothing.

## Get started

Use an assistant that supports local Skills on your gaming PC. Local checks need Python 3.10 or later, Windows PowerShell and CIM. The Skill uses the standard library. The assistant checks for a working interpreter first. If one is missing, it can help install Python from its official source for the current user with your approval, then recheck it. The ZIP contains no bundled Python or desktop app. If permissions or software are missing, the assistant can still work from your description and optional redacted readings. It will explain which checks it could not run.

1. Use the standard ZIP above for most assistants. If your platform requires a top-level version and bilingual display information, download the [v0.11.0 marketplace ZIP](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/infinity-nikki-doctor-0.11.0-marketplace.zip). Both packages include the same diagnostic tools. You only need one.
2. Import the ZIP if your assistant supports it. For manual installation, extract the entire `infinity-nikki-doctor` folder into your assistant’s Skills directory. You should see [SKILL.md](infinity-nikki-doctor/SKILL.md), `scripts`, `assets`, and `references` directly inside that folder.
3. Enable the Skill in your assistant and start a new chat. Mention the approximate time, what you were doing, and what happened next.

> Use Nikki Doctor to check why the game closed when I teleported to Florawish around 8 pm. There was no error message. Give me a report in English.

Nikki Doctor matches game logs to Windows events around that time. The initial check is read-only. You decide what to try after reviewing the report.

<details>
<summary>Check Python and verify the download</summary>

Save [SHA256SUMS.txt](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/SHA256SUMS.txt) alongside the downloaded ZIP and run these commands in PowerShell from that folder. For the marketplace package, use `infinity-nikki-doctor-0.11.0-marketplace.zip` in the second command. Before installing, check that the hash matches the entry for that filename. Letter case does not matter.

```powershell
Get-Content -LiteralPath '.\SHA256SUMS.txt'
(Get-FileHash -LiteralPath '.\infinity-nikki-doctor-0.11.0.zip' -Algorithm SHA256).Hash
```

The assistant reuses a working interpreter automatically. To check the runtime yourself, run the following from the extracted `infinity-nikki-doctor` folder. If Python is missing, approve per-user setup and recheck it, or continue in chat.

```powershell
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File ".\scripts\check_environment.ps1" -Player -Language en
```

Omit `-Player` to see JSON. Keep the interpreter path private. Use local scripts in `local` mode. In `conversation` mode or if execution is blocked, continue troubleshooting in chat and keep your security policy unchanged. In the examples below, substitute `& "full path to the interpreter"` for `python` if needed.

</details>

## What to ask

| Goal | Example |
| --- | --- |
| Select an incident | “I crashed several times yesterday. Let me [choose the incident](evidence/quality-review/incidents.html).” |
| Explain a screenshot | Share a redacted dialog with a vision-capable assistant. It can recognize error labels and take account of steps you already tried. A screenshot alone cannot prove a cause. |
| Verify game files | “Please help verify the Steam copy only.” An assistant with interactive access can work through the official client after a single preview. |
| Compare graphics profiles | “Show [Weekend photos and Daily exploration](evidence/quality-review/quality-profiles.html) side by side so I can adjust the game settings.” |
| Check packet loss | “Compare my in-game ping, packet loss and FPS around the incident.” [View an example](evidence/quality-review/packet-loss-en.html). No new network request is needed. |
| Check scene details | “What should I check if teleporting stalls on 3.0?” Check [resource availability](evidence/quality-review/scene-resources.html) and match the version, region and exact interaction to official notices. |
| Diagnose lag | “Compare [in-game ping and FPS](evidence/quality-review/ping-fps-en.html) from these readings.” One screenshot alone cannot show a trend. |
| Check a laptop | “Check the [power source, energy saver and GPU](evidence/quality-review/notebook.html). I have temperature and power readings.” Settings stay under your control. |
| Compare versions | “Use only [these two saved summaries](evidence/quality-review/versions.html) from before and after the update.” No local probes run. |
| Ask for help | “Prepare a short post for other players.” [Preview and copy](evidence/quality-review/share.html) the shorter community version by default. Expand the support version for timestamps, versions and checks. Neither version is sent automatically. |
| Investigate a freeze | “The game stopped responding in the wardrobe for five minutes, then recovered. What did Windows record?” |
| Analyze stutter | “I can still move around my home, but the frame rate drops from 60 to 40 FPS. I have HWiNFO and PresentMon logs.” |
| Choose graphics settings | “I play at 2560×1440. Which settings should I try first to keep outfit details while aiming for 60 FPS?” |
| Check shader caches | “How much space does my DirectX shader cache use? Just show me the size and file count.” |
| Review a disconnect | “I was sent back to the sign-in screen on the global server. Check my local records first.” |
| Compare readings | “Can you match my sensor export with the frame intervals?” [See two overlapping traces](evidence/quality-review/overlap-en.html). |
| Review my history | “Which changes did I try in this scene? Use the two summaries I selected.” [View a simulated history](evidence/quality-review/cases.html). |
| Compare retests | “Use the summary I selected. After turning off the overlay, I tried the same teleport three times in 30 minutes without a crash. What changed?” |

The HTML report opens in **Summary**, with the likely cause, supporting evidence, open questions, and next steps. Switch to **Technical** to see the timeline, error codes, hardware details, and log excerpts. For an offline preview, choose a file from the [sample index](evidence/quality-review/README.md) or open the [English sample](evidence/quality-review/english.html). Click **Download raw file** on GitHub, then open the HTML file in your browser. All diagnostic inputs are simulated. The step cards include visual guides, conditions, verification and recovery instructions.

### Save settings for different scenes

After reviewing a suggestion, ask “Save this as Weekend photos.” The assistant stores the name, date, goals, settings and limited device details in `%LOCALAPPDATA%\NikkiDoctor\QualityProfiles` only on request. Keep personal information out of names. You can list, show, compare or delete profiles. Replacing or deleting a saved profile requires a separate confirmation.

Switching profiles displays the settings. Record your original values and make the adjustments yourself in **Settings → Graphics**. Ask for a current hardware check if you change your setup. [Profile commands](infinity-nikki-doctor/references/quality_profiles.md)

### Send feedback in chat

Open **Record a retest** in the report or use the guide. Enter what changed, the scene, local start time, duration, run count and outcome. Review the text and copy it to chat. The page never sends or saves your answers. An [update based on feedback](evidence/quality-review/feedback.html) uses your selected summary without scanning your device again.

### Read performance charts

Open the [frame-time example](evidence/quality-review/frames-en.html) for displayed and application frame intervals, 1% Low, and long frames. The red marker appears when an incident aligns with the data. Readings up to 30 seconds before and after it are assessed separately. Only the earlier window informs a trial setting.

[Packet loss and FPS](evidence/quality-review/packet-loss-en.html) shows how to compare readings around the incident. Ping fluctuations are measured between adjacent readings. Missing samples or high ping alone cannot tell you the packet loss rate.

Windows counters measure system load. Import frame times from existing recordings. Temperatures and power can come from files or, with separate approval, an already running LibreHardwareMonitor or OpenHardwareMonitor provider. Select your own CSV or JSON, or provide redacted screenshots or text in chat. No extra monitoring software is required.

## What you control

The initial diagnosis is read-only. Timed sampling and cache cleanup stay off. You only need to decide what to approve if the assistant lists actions it can perform in this session.

- **A items** are tasks the assistant can help with. To approve specific items, send a separate message such as `Run A1` or `Run A1, A3` using the current list. `Run all AI actions` applies only to ordinary checks that allow bulk selection. Approval buttons only copy text. You can stop at any time. Previous approvals expire.
- **Windows repairs require one individual confirmation each.** Review the target, original setting, impact, privileges, network use and recovery steps. Choose `Run A1` on the current chat card or send it in a separate message. Bulk approval cannot authorize repairs.
- The assistant can try a temporary power plan and restore it, set a per-game GPU preference, back up and reset plain user graphics settings, or switch to system-managed paging. Keep recovery records in `%LOCALAPPDATA%\NikkiDoctor\Recovery` private. Confirmed Windows corruption can warrant separate DISM and SFC operations in an administrator session.
- An assistant with interactive access can help verify game files, install official VC++ packages or a matching GPU driver, or quit one confirmed conflicting app normally. Some changes have no automatic undo. If access is missing the assistant can guide you through that step.
- **U items** stay under your control. You handle save prompts, UAC, critical setup choices, restarts and game tests. The Skill avoids forced exits, direct changes to core assets, private configuration decoding and anti-cheat access.
- **Website checks are optional.** First match local records to the incident time and region. A separately approved check resolves one fixed official site and attempts one public TCP 443 connection. It cannot determine in-game latency. [View a simulated result](evidence/quality-review/latency-en.html).
- **Website checks and local sensors each require a single-item reply.** Check the site or provider in the current proposal and send `Run A1`. Bulk approval does not apply to these checks.
- **Timed sampling is off by default.** Approve the [monitoring item](evidence/quality-review/monitor.html) separately in chat to observe system load for about 120 seconds. On the command line, specifying `--monitor-seconds` starts sampling directly.
- **Checking cache usage ends with a preview.** You can review folders, file counts, and sizes without changing any files.
- **Cache cleanup and restoration require two confirmations.** Close the game and launcher. The first approval allows a preview only, even if you approved all A items. Check the scope, backup location, and risks. If there are files to clear or restore, send the exact follow-up prompt, such as `Confirm cache cleanup A1` or `Confirm cache restore A1`. Cleanup verifies backups before deletion. Restoration adds only missing files. Rebuilding shaders can briefly cause stutter.

> **Stop testing if your PC shows a blue screen, restarts unexpectedly, loses power, or reports a serious hardware error.** Save your work and contact device support.

Graphics consultation supports photo, wardrobe, open-world and home scenes. Choose `--quality-goal stable` for a conservative starting point. Add `--scenario photo` for photo mode. For diagnosis you can supply a known tag with `--error-code 0x887A0005 --frequency sometimes --tried verify_files`.

## Privacy and follow-up

Diagnostics default to offline. Reports always work offline. Approved website checks, client verification, downloads, signature checks and Windows component repair may use the network. DNS and website providers can see normal connection metadata. No diagnostics are uploaded. The host assistant can review official documentation online. Its privacy settings govern chat messages and tool output. Review both report views before sharing excerpts. Keep raw logs, crash dumps, and full reports private.

To compare sessions, ask to save a redacted JSON summary for that run. This is optional and off by default. The summary includes selected device details, readings, timestamps, and test results. It excludes raw logs, images, paths, and approvals. Select that file explicitly next time. A short test without another crash tells you how long the game ran successfully. It can’t establish a permanent fix. For the same problem, a summary keeps the baseline and up to nine recent retests. Older v1 and v2 summaries remain readable. Counts cover only comparable single-change tests with the same symptom, exact version and scene. See the [multi-round example](evidence/quality-review/retests.html).

### How Nikki Doctor weighs evidence

- **Official sources** include [game notices](evidence/quality-review/maintenance.html), [driver release notes](evidence/quality-review/driver.html) and documentation from Microsoft and Epic. The assistant checks the version, device and conditions, and looks up new releases or information last reviewed over 30 days ago as needed.
- **Local evidence** includes errors, measurements and your own retests. A large cache or a running recording app alone cannot explain a crash. Select up to eight redacted summaries with `--case-summary` to review your [previous results](evidence/quality-review/cases.html). These stay separate from the current retest. No folder scanning, automatic collection or uploads.
- **Technical inference** explains what still needs testing. Nikki Doctor prioritizes applicable official guidance. If no such guidance applies and evidence points to a possible cause, it may suggest one low-risk, reversible test. It explains the goal, risks, how to undo the change and what to watch for. If evidence is missing, it explains what to check next.

The assistant does not search for or cite player posts. If you ask about a workaround you saw online, it checks official guidance and your own records, describes the risks and gaps, and keeps the workaround out of your repair plan.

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
# Use the first command for feedback alone. Use the second only if you want fresh diagnostics.
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --feedback-for "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at $testAt --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-feedback.html"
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

### Check local events, review your history or verify a backup

Choose the relevant command and supply the actual date, region and file paths. The backup check reads the manifest and checks file integrity without issuing a restore token. For targeted previews and cleanup, keep the same `--targets` on both commands. See the [cache guide](infinity-nikki-doctor/scripts/clean_README.md).

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom disconnect --region global --incident-at "2026-12-25T20:31:00+08:00"
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom performance --scenario world --case-summary "$HOME\case.json"
python -X utf8 -B .\scripts\clean_cache.py verify --manifest "D:\NikkiBackup\example\manifest.json"
```

### Compare two saved summaries or review ping and FPS

Specify the older summary first. A readings table can use `at,game_ping_ms,fps` with a date, time and UTC offset in `at`. Add `packet_loss_pct` if measured. Enter percentages from 0 to 100, where 2 means 2%. See the [example table and alignment rules](infinity-nikki-doctor/references/performance.md).

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --compare-summaries "$HOME\nikki-before.json" "$HOME\nikki-after.json" --format html --output "$HOME\nikki-versions.html"
python -X utf8 -B .\scripts\run_diagnosis.py --lang en --symptom high_latency --monitor-file "$HOME\ping-fps.csv" --format html --output "$HOME\nikki-ping.html"
```

## Contribute

[Contributing guide](CONTRIBUTING.md) · [Report an issue](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues) · [MIT license](LICENSE)

Nikki Doctor is an independent community project with no official affiliation or endorsement. Infinity Nikki and related trademarks belong to their respective owners.
