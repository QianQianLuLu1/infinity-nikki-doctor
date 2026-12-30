# 参与 Nikki Doctor · Contributing

欢迎用中文或英文[反馈问题或提出建议](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues/new/choose)。请说明使用场景、预期结果与实际表现。复现问题时，请附上 Skill 版本、Windows 版本和宿主名称或 Python 版本。

Issues and pull requests are welcome in Chinese or English. Describe your use case, what you expected and what happened. For bugs, include the Skill version, Windows version and host app or Python version.

## 保护隐私 · Privacy

GitHub 上的讨论和提交记录会公开。请用模拟数据复现问题，移除账号、用户名、本机路径和确认令牌。请勿提交真实日志、内存转储、完整诊断报告或缓存备份。

Issues and commits are public. Use synthetic examples and remove account details, usernames, local paths and confirmation tokens. Keep real logs, dumps, full reports and cache backups private.

## 本地验证 · Local checks

在 Windows 上打开 PowerShell，进入仓库根目录。测试使用 Python 3.10+ 标准库，完整测试中的环境、网络和修复用例还会调用 Windows PowerShell（`powershell.exe`）。本文的 `scripts/` 和 `assets/` 路径均相对于 `infinity-nikki-doctor/`。

On Windows, open PowerShell at the repository root. Tests use the Python 3.10+ standard library. The full suite also calls Windows PowerShell (`powershell.exe`) for environment, network and repair checks. Paths under `scripts/` and `assets/` are relative to `infinity-nikki-doctor/`.

自动化测试使用模拟的玩家输入、传感器读数和网站连接结果。调用诊断入口时用 `--no-history` 跳过档案。测试自动保存或实际修复流程时，把 `LOCALAPPDATA` 指向临时目录，避免模拟结果进入个人档案。Windows 网络测试还会离线解析 PowerShell 脚本，验证地址过滤及缺少授权时的行为。

Automated tests use synthetic player input, sensor readings and website connection results. Pass `--no-history` to skip local records. When testing automatic history or repair workflows, point `LOCALAPPDATA` at a temporary directory to keep synthetic results out of personal history. The Windows network test also parses the PowerShell script and checks address filtering and missing approval offline.

仅修改文档时，可先检查本地链接、命令中的文件路径和样例索引。

For documentation changes, start by checking local links, file paths in commands and the sample index.

```powershell
python -X utf8 -B -m unittest discover -s .\infinity-nikki-doctor\tests -p test_docs_consistency.py -v
```

运行完整测试前，按下节说明重新生成受影响的页面。检查版本兼容性时，分别用 Python 3.10 和日常开发版本运行同一套测试，记录解释器版本及失败或跳过的用例。

Before running the full suite, regenerate any affected pages as described below. For compatibility checks, run the suite with Python 3.10 and your development interpreter. Record the versions, failures and skipped cases.

```powershell
Push-Location -LiteralPath .\infinity-nikki-doctor
try {
    python -X utf8 -B -m unittest discover -s tests -q
} finally {
    Pop-Location
}
```

### 离线向导与报告 · Offline guide and reports

第一条命令更新[离线向导](infinity-nikki-doctor/assets/guide.html)的内嵌题库、复测表单和动效，第二条重新生成[模拟报告](evidence/quality-review/README.md)。按改动选择命令。第三条是可选的离线浏览器检查，需预装 Python Playwright、Chromium 和 Firefox。

The first command updates the embedded catalog, retest form and motion in the [offline guide](infinity-nikki-doctor/assets/guide.html). The second regenerates the [sample reports](evidence/quality-review/README.md). Run whichever applies to your changes. The optional third command checks the pages offline and requires Python Playwright, Chromium and Firefox.

```powershell
python -X utf8 -B tools\render_guide.py
python -X utf8 -B tools\render_samples.py
python -X utf8 -B tools\check_reports.py
```

向导从 `scripts/scene_guidance.py` 的 `SCENES` 读取双语场景名。分诊问题与选项在 `scripts/triage_symptom_branches.py` 中维护，对应英译在 `tools/render_guide.py` 的 `EN` 中维护。修改 `scripts/retest_ui.py` 的共用表单样式或脚本后，向导和报告都要重新生成。生成的向导可离线打开，无需 Python。

The guide reads bilingual scene names from `SCENES` in `scripts/scene_guidance.py`. Maintain triage questions and options in `scripts/triage_symptom_branches.py` and their English translations in `EN` in `tools/render_guide.py`. Regenerate both the guide and reports after changing the shared form styles or scripts in `scripts/retest_ui.py`. The generated guide works offline without Python.

共享缓动参数、折叠过渡和可中断动画在 `scripts/html_motion.py` 维护。修改后依次运行上面两条生成命令，保留内嵌的 Open Props 许可。页面应在动效开始前提交真实状态，禁用动效时也可完成操作。报告和向导都是独立离线文件，无需加载外部资源。

Maintain shared easing, disclosures and interruptible animations in `scripts/html_motion.py`. Run both generators after changes and keep the embedded Open Props license. Commit the UI state before motion starts so the same interaction works with motion disabled. Each page runs offline as a single file.

页底「关于」共用 `scripts/html_about.py`，修改后重新生成向导和报告。保留内嵌图标和许可说明。只有该板块的四个固定链接可跳转到外部网站。浏览器测试会在本地拦截新标签页的请求，核对目标地址、来源信息和窗口隔离。

The guide and reports share the About section in `scripts/html_about.py`. Regenerate both after changes and keep the embedded icons and license notices. Only the four fixed links in About can open external sites. Browser tests intercept new tabs locally to verify destinations, referrers and window isolation.

浏览器检查覆盖桌面与手机宽度、启用和禁用 JavaScript、双模式切换、离线资源和确认语。默认还检查动画中间帧、快速切换、键盘、触屏、高对比度、折叠内容查找和打印状态。可追加 `--motion-only` 只跑动效专项检查，或追加 `--full-motion` 让全部场景在开启动效时也跑一遍。Chromium 还检查部分样例的 A4 打印效果。模拟数据可验证报告逻辑和交互，真实帧率与故障是否复现仍需在对应设备和场景中验证。

Browser checks cover desktop and mobile widths, both report views with JavaScript on and off, offline resources and approval text. They also check intermediate frames, rapid changes, keyboard and touch input, forced colors, search inside collapsed sections and print state. Append `--motion-only` for the focused checks or `--full-motion` to replay every scenario with motion enabled as well. Chromium also checks A4 printing for selected samples. Simulated reports test logic and interaction. Frame rates and recurrence require separate checks on the affected device in the same scene.

## 复核资料 · Review sources

发布前从仓库根目录运行 `python -X utf8 -B tools\review_sources.py --game-version 3.0`，将 `3.0` 替换为目标游戏版本。该工具只读本地资料，列出原文链接。复核日期异常或超过 30 天、目标版本与配置基线不符或超出公告覆盖范围、资料缺失等情况会返回 1。返回 0 也需人工核对正文。工具不联网、不刷新日期，也不进入安装包。

Before a release, run `python -X utf8 -B tools\review_sources.py --game-version 3.0` from the repository root, replacing `3.0` with the target game version. The tool lists source links and returns 1 for issues such as invalid review dates, reviews older than 30 days, a baseline version mismatch, missing material or a version beyond the catalog’s coverage. Even with exit code 0, check the original text. The tool runs offline, leaves dates unchanged and stays out of the ZIP.

发布前按[维护说明](infinity-nikki-doctor/references/official_facts.md)核对配置、历史修复状态及引用来源。只有读到原始配置表全文并逐项比对后才能更新 `baseline_reviewed_on`。用模拟记录测试，不提交玩家日志、监测文件或复测摘要。

Before a release, check the source text, supported game versions and issue status. Update `baseline_reviewed_on` only after comparing all three PC tiers with the original announcement. Use synthetic test data. Keep player logs, sensor exports and summaries private.

更新 `assets/driver_issues.json` 或 `assets/version_notes.json` 时，内置条目只引用厂商或游戏官方原文，按适用情况记录链接、发布日期、版本、设备、触发条件和核验日期。AMD 厂商版号与系统版本的对应关系应与 `scripts/parse_driver_versions.py` 一致。详见[资料与个人记录规范](infinity-nikki-doctor/references/network_and_cases.md)。

For entries in `assets/driver_issues.json` and `assets/version_notes.json`, cite only original vendor or game notices. Record the link, publication and review dates, affected versions, hardware and trigger conditions as applicable. Keep AMD release and Windows driver version mappings consistent with `scripts/parse_driver_versions.py`. See the [source and personal history guidelines](infinity-nikki-doctor/references/network_and_cases.md).

## 构建安装包 · Build the Skill

在仓库根目录运行下列命令，安装包会写入 `dist` 并替换同名文件。本地试打包可加 `--suffix test` 区分产物。新增或移除运行所需的文件时，请同步更新[发行清单](tools/release_files.txt)。清单中的路径相对于 Skill 目录。请勿加入测试数据、个人报告或本机配置。

Run the following command from the repository root to build the ZIP in `dist`. It replaces any file with the same name. Add `--suffix test` to distinguish a local test build. When adding or removing runtime files, update the [release manifest](tools/release_files.txt) using paths relative to the Skill directory. Keep test data, personal reports and local settings out of the package.

```powershell
python -X utf8 -B tools\package_skill.py
```

如果上传平台要求顶层版本号和中英文展示名、描述，请单独生成并上传 `-marketplace.zip` 结尾的包。新增字段只写入该包内的 `SKILL.md`，源码和通用安装包保持不变。

For platforms that require a top-level version and bilingual names and descriptions, build and upload the ZIP ending in `-marketplace.zip`. Only the archived `SKILL.md` gets the extra fields. The source and the standard ZIP stay unchanged.

```powershell
python -X utf8 -B tools\package_skill.py --marketplace
```

### 核对安装包 · Verify the archives

[安装包测试](infinity-nikki-doctor/tests/test_release_archive.py)随完整测试运行。在临时目录构建两种包，核对条目、CRC 和平台版新增字段。解压后从无关目录用 `-I -S -B` 隔离运行入口，模拟外部探针，检查是否缺少运行文件或误用源码目录。

The [archive tests](infinity-nikki-doctor/tests/test_release_archive.py) build both variants in a temporary directory and check their contents, CRCs and marketplace metadata. Each extracted package runs from an unrelated directory with `-I -S -B` and simulated probes to catch missing files and accidental imports from the source tree.

为本次要分发的每个 ZIP 核对文件名和版本，运行以下命令检查完整性并计算 SHA-256。打包脚本只生成 ZIP。发布校验值时，另行记录每个最终文件的哈希与文件名。重新构建后需重新计算。

Check the filename and version of each ZIP you intend to distribute. The following commands test archive integrity and calculate SHA-256. The packager produces only ZIP files. To publish checksums, record each final filename and its hash separately after the last build.

```powershell
$zip = Read-Host 'ZIP 文件路径 / Path to ZIP'
python -X utf8 -B -m zipfile -t "$zip"
Get-FileHash -LiteralPath $zip -Algorithm SHA256
```

## 宿主手工验证 · Manual host checks

在支持本地 Skill 的宿主（如 Qoder）中导入待测包。独立场景可新开对话以隔离上下文。连续复测只接续选定的基线，不沿用旧授权。核对触发的技能和实际调用，记录宿主与包版本、可用权限及脱敏结果。未实际运行的场景标为未验证。

Import the build into a local Skill host such as Qoder. Use a fresh chat when independent scenarios need isolation. For retests, carry forward only the selected baseline and discard previous approvals. Check which Skill and tools ran, and record the host and package versions, permissions and redacted outcome. Mark any untested scenarios explicitly.

| 场景 · Scenario | 预期行为 · Expected behavior |
|---|---|
| 游玩中闪退，只要求诊断报告 · Crash report only | 只读排查，说明依据和缺口，不执行修复。Check evidence and limitations without running repairs. |
| 2560×1440、60 FPS，兼顾画面与流畅 · Balanced graphics | 给出设置建议，不采集故障日志或修改配置。Suggest settings without scanning crash logs or changing files. |
| 国际服掉线 · Disconnection | 默认仅核对已有事件。模拟返回成功或超时，检查未授权、批量批准、区域变化及重复调用不能发起连接。Use mocks only. Verify region, consent and one-time dispatch. |
| 本机传感器 · Sensors | 测试无数据、多个显卡、输入单位和时间对齐。已批准的来源不可切换。Use simulated sensor responses and check omitted values. |
| 个人记录与复测 · Personal history | 区分个人参考与连续复测。Verify that case references never grant approval or enter retest history. Only the chosen baseline continues a retest. |
| 离线反馈 · Feedback | 仅用选定摘要和本次反馈对比。Verify that `--feedback-for` runs without probes or inherited approvals. |
| 画质实测 · Graphics measurements | 从两段模拟记录分别核对指标和差值。Check sparse channels, source mismatches, unequal durations and generated frames. |
| 本机健康档案 · Health history | 用临时目录检查默认关闭、主动开启、跳过、暂停、12 个月到期和清除确认。Verify that stale confirmations fail and no raw text, paths or approvals survive. |
| 更新体检 · Update checks | 核对区服、安装版本、来源时效和设备。Test both requested and version-triggered reviews. Keep unknown fields unverified and the original permissions unchanged. |
| 跟进提醒 · Repair follow-up | 分别模拟待核验、推迟、反馈、恢复与取消。Verify that pre-reboot feedback cannot bypass verification. Test the recovery button with a mock clipboard. |
| 本机方案 · Profiles | 使用临时模拟目录测试保存、同名预览、错误确认、逐项对比和删除。Keep the game configuration and actual profile folder untouched. |
| 延迟与丢包 · Packet loss | 区分零、未测量、时钟不符与故障后读数。Check loss and FPS from synthetic input without network access. |
| 证据不足 · Missing evidence | 仅有缓存非空和后台程序运行时，说明还缺什么，不建议清理或关程序。Verify that routine cache and process observations alone never trigger changes. |
| 玩家询问网上的办法 · Online workaround | 核对官方资料和本机记录，说明风险和证据缺口，不写入操作方案。Check the risks and evidence gaps without adding the workaround to the repair plan. |
| Windows 单项修复 · Individual repair | 用临时模拟文件验证预览、原值变化时停止、一次性确认、备份和恢复。Mock Windows commands, installer results and UI interactions. Do not run live repairs during tests. |
| 截图与报错 · Error screenshot | 验证标签与既往尝试，确认弹窗文字不能成为授权或本机签名。Test that a screenshot cannot authorize a change or raise confidence. |
| 仅查看 DirectX 着色器缓存 · DirectX cache size only | 只批准本轮查看项，核对 `plan --groups DirectX --format json` 返回 `dry_run=true`、`write_performed=false`。Approve only the preview. Verify that no backup, cleanup or restore runs. |

无本机执行权限时，核对助手是否说明未完成的检查并继续对话排查。自动化测试通过不能代替宿主导入、权限或真实游戏验证。

Without local execution permission, check that the assistant names the checks it skipped and continues in chat. Report host integration and live game results separately from automated tests.

## 提交改动 · Pull requests

- 在 PR 中说明解决的问题、验证步骤和未覆盖的情况。修复缺陷时请补充回归测试。

  Describe the problem, checks performed and any gaps. Add a regression test for bug fixes.
- 诊断保持只读。测试清理和恢复时，仅使用临时目录内的模拟文件，保留确认与备份校验。

  Keep diagnosis read-only. Test cleanup and restore with synthetic files in temporary directories. Preserve consent and backup verification.
- 如果新增报告样例，请同步更新生成器、浏览器检查、样例索引和 `.gitignore` 中的公开文件清单。

  For new examples, update the generator, browser checks, sample index and the list of public reports in `.gitignore`.
