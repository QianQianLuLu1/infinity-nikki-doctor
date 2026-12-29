# 参与 Nikki Doctor · Contributing

欢迎用中文或英文[反馈问题或提出建议](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues/new/choose)。请说明使用场景、预期结果与实际表现。复现问题时，请附上 Skill 版本、Windows 版本和宿主名称或 Python 版本。

Issues and pull requests are welcome in Chinese or English. Describe your use case, what you expected and what happened. For bugs, include the Skill version, Windows version and host app or Python version.

## 保护隐私 · Privacy

GitHub 上的讨论和提交记录会公开。请用模拟数据复现问题，移除账号、用户名、本机路径和确认令牌。请勿提交真实日志、内存转储、完整诊断报告或缓存备份。

Issues and commits are public. Use synthetic examples and remove account details, usernames, local paths and confirmation tokens. Keep real logs, dumps, full reports and cache backups private.

## 本地验证 · Local checks

在 Windows 上打开 PowerShell，进入仓库根目录。单元测试只需 Python 3.10 或更高版本的标准库。检查兼容性时，分别用最低支持版本和日常开发版本运行同一套测试，记录实际使用的解释器版本及失败或跳过的用例。

On Windows, run these commands in PowerShell from the repository root. The unit tests use only the Python 3.10+ standard library. For compatibility checks, repeat the suite with Python 3.10 and your development interpreter. Record the versions, failures and skipped cases.

```powershell
Push-Location -LiteralPath .\infinity-nikki-doctor
try {
    python -X utf8 -B -m unittest discover -s tests -q
} finally {
    Pop-Location
}
```

如果改动会影响报告，请先用下列命令重新生成[模拟样例](evidence/quality-review/README.md)，再运行单元测试。第三条命令用于可选的离线浏览器检查，需要提前安装 Python Playwright、Chromium 和 Firefox。

For report changes, regenerate the [simulated examples](evidence/quality-review/README.md) before running the tests above. The third command runs optional offline browser checks and requires Python Playwright with Chromium and Firefox installed.

```powershell
python -X utf8 -B tools\render_guide.py
python -X utf8 -B tools\render_samples.py
python -X utf8 -B tools\check_reports.py
```

修改场景或分诊问题时，同步更新 `tools/render_guide.py` 中的英文选项并生成离线向导。向导内嵌题库，不依赖网络或 Python 运行时。复测表单的样式和脚本在 `scripts/retest_ui.py` 维护，运行生成器同步向导与报告。

When changing scenes or questions, update the English options in `tools/render_guide.py` and regenerate the self-contained guide. The guide and report share the editor in `scripts/retest_ui.py`.

浏览器检查覆盖桌面与手机宽度、启用和禁用 JavaScript、双模式切换、离线资源和确认语。Chromium 还检查部分样例的 A4 打印效果。模拟数据可验证报告逻辑和交互，真实帧率与故障是否复现仍需在对应设备和场景中验证。

Browser checks cover desktop and mobile widths, both report views with JavaScript on and off, offline resources and approval text. Chromium also checks A4 printing for selected samples. Simulated reports test logic and interaction. Frame rates and recurrence require separate checks on the affected device in the same scene.

## 复核资料 · Review sources

从仓库根目录运行 `python -X utf8 -B tools\review_sources.py --game-version 3.0`。按实际目标游戏版本替换示例值。该工具只读本地资料，列出待核对的原文链接，发现超期、日期异常、新版本或资料缺失时返回 1。退出 0 也要人工核对正文，工具不自动联网或刷新日期。它属于维护工具，不进入运行包。

Run `tools/review_sources.py` with the target game version before a release. The offline checklist flags dates and missing coverage. Review each original source before editing its review date.

发布前按[维护说明](infinity-nikki-doctor/references/official_facts.md)核对配置、历史修复状态及引用来源。只有读到原始配置表全文并逐项比对后才能更新 `baseline_reviewed_on`。用模拟记录测试，不提交玩家日志、监测文件或复测摘要。

Before a release, check the source text, supported game versions and issue status. Update `baseline_reviewed_on` only after comparing all three PC tiers with the original announcement. Use synthetic test data. Keep player logs, sensor exports and summaries private.

更新 `driver_issues.json` 或 `version_notes.json` 时，逐项阅读厂商或游戏官方原文，记录链接、发布日期、适用版本、设备、触发条件和核验日期。不检索、收集或引用玩家帖。AMD 厂商版号与系统版本映射须与 `parse_driver_versions.py` 一致。详见[资料与个人记录规范](infinity-nikki-doctor/references/network_and_cases.md)。

Review each original vendor or game notice. Record its link, publication and review dates, affected versions, hardware and trigger conditions. Do not search for, collect or cite player posts. Use only simulated player input and mock every sensor or website check. The Windows-only network test parses the PowerShell script and runs the address filter and missing-approval path offline.

### 后续改进优先级 · Development priorities

以下为后续工作方向，具体功能以当前版本说明为准。These priorities describe future work. See the current release notes for available features.

| 优先级 · Priority | 改进方向 · Planned improvements |
|---|---|
| P1 | 游戏专属故障资料，补充官方错误码、已知问题及版本与场景条件。Expand the catalog of official errors and issues by release and scene. |
| P1 | 修复能力，增加可授权、可验证和可恢复的处理操作。Add reversible repairs with approval and verification. |
| P1 | 硬件稳定性，结合 CPU、显卡、内存、温度、频率及系统异常记录分析。Correlate CPU, GPU and memory readings with temperatures, clock speeds and system errors. |
| 后续规划 · Later | Windows 独立应用暂缓，本版只维护 Skill。A standalone Windows app is deferred. This version ships as a Skill only. |
| P2 | 跟进新版本的区服维护与登录错误，继续完善玩家已有记录的离线对照。Maintain regional notices and improve offline comparisons of player-provided readings. |
| P2 | 新手体验，简化报告、操作步骤和术语。Simplify reports, instructions and terminology for new players. |

## 构建安装包 · Build the Skill

在仓库根目录运行下列命令，安装包会写入 `dist`。新增或移除运行所需的文件时，请同步更新[发行清单](tools/release_files.txt)。清单中的路径相对于 Skill 目录。请勿加入测试数据、个人报告或本机配置。

Run the following command from the repository root to build the ZIP in `dist`. When adding or removing runtime files, update the [release manifest](tools/release_files.txt) using paths relative to the Skill directory. Keep test data, personal reports and local settings out of the package.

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

在支持本地 Skill 的宿主（如 Qoder）中导入待测包。每个场景新开对话，核对触发的技能、实际调用和结果。记录宿主与包版本、可用权限和脱敏结果。未实际运行的场景标为未验证。

Import the build into a local Skill host such as Qoder. Start a new chat for each scenario, check which Skill and tools ran, and record the host and package versions, permissions and redacted outcome. Mark any untested scenarios explicitly.

| 场景 · Scenario | 预期行为 · Expected behavior |
|---|---|
| 游玩中闪退，只要求诊断报告 · Crash report only | 只读排查，说明依据和缺口，不执行修复。Check evidence and limitations without running repairs. |
| 2560×1440、60 FPS，兼顾画面与流畅 · Balanced graphics | 给出设置建议，不采集故障日志或修改配置。Suggest settings without scanning crash logs or changing files. |
| 国际服掉线 · Disconnection | 默认仅核对已有事件。模拟返回成功或超时，检查未授权、批量批准、区域变化及重复调用不能发起连接。Use mocks only. Verify region, consent and one-time dispatch. |
| 本机传感器 · Sensors | 测试无数据、多个显卡、输入单位和时间对齐。已批准的来源不可切换。Use simulated sensor responses and check omitted values. |
| 个人记录与复测 · Personal history | 区分个人参考与连续复测。Verify that case references never grant approval or enter retest history. Only the chosen baseline continues a retest. |
| 离线反馈 · Feedback | 仅用选定摘要和本次反馈对比。Verify that `--feedback-for` runs without probes or inherited approvals. |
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
