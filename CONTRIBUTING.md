# 参与 Nikki Doctor · Contributing

欢迎用中文或英文[反馈问题或提出建议](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues/new/choose)。请说明使用场景、预期结果与实际表现。复现问题时，请附上 Skill 版本、Windows 版本和宿主名称或 Python 版本。

Issues and pull requests are welcome in Chinese or English. Describe your use case, what you expected and what happened. For bugs, include the Skill version, Windows version and host app or Python version.

## 保护隐私 · Privacy

GitHub 上的讨论和提交记录会公开。请用模拟数据复现问题，移除账号、用户名、本机路径和确认令牌。请勿提交真实日志、内存转储、完整诊断报告或缓存备份。

Issues and commits are public. Use synthetic examples and remove account details, usernames, local paths and confirmation tokens. Keep real logs, dumps, full reports and cache backups private.

## 本地验证 · Local checks

在 Windows 上安装 Python 3.10 或更高版本，打开 PowerShell，进入仓库根目录。单元测试只需 Python 标准库。

On Windows, run these commands in PowerShell from the repository root. The unit tests use only the Python 3.10+ standard library.

```powershell
Push-Location -LiteralPath .\infinity-nikki-doctor
try {
    python -X utf8 -B -m unittest discover -s tests -q
} finally {
    Pop-Location
}
```

如果改动会影响报告，请先用下列命令重新生成[模拟样例](evidence/quality-review/README.md)，再运行单元测试。第二条命令用于可选的离线浏览器检查，需要提前安装 Python Playwright、Chromium 和 Firefox。

For report changes, regenerate the [simulated examples](evidence/quality-review/README.md) before running the tests above. The second command runs optional offline browser checks and requires Python Playwright with Chromium and Firefox installed.

```powershell
python -X utf8 -B tools\render_samples.py
python -X utf8 -B tools\check_reports.py
```

## 复核资料 · Review sources

发布前按[维护说明](infinity-nikki-doctor/references/official_facts.md)核对配置、历史修复状态及引用来源。只有读到原始配置表全文并逐项比对后才能更新 `baseline_reviewed_on`。用模拟记录测试，不提交玩家日志、监测文件或复测摘要。

Before a release, check the source text, supported game versions and issue status. Update `baseline_reviewed_on` only after comparing all three PC tiers with the original announcement. Use synthetic test data. Keep player logs, sensor exports and summaries private.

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

## 提交改动 · Pull requests

- 在 PR 中说明解决的问题、验证步骤和未覆盖的情况。修复缺陷时请补充回归测试。

  Describe the problem, checks performed and any gaps. Add a regression test for bug fixes.
- 诊断保持只读。测试清理和恢复时，仅使用临时目录内的模拟文件，保留确认与备份校验。

  Keep diagnosis read-only. Test cleanup and restore with synthetic files in temporary directories. Preserve consent and backup verification.
- 如果新增报告样例，请同步更新生成器、浏览器检查、样例索引和 `.gitignore` 中的公开文件清单。

  For new examples, update the generator, browser checks, sample index and the list of public reports in `.gitignore`.
