# 通用着色器缓存模块

`scripts/run_diagnosis.py` 收集诊断证据，不调用清理工具。`scripts/clean_cache.py` 是独立入口，可预览、备份、校验、清理和恢复。白名单、令牌与恢复规则见[缓存安全规范](../references/m1_clean_safety.md)，结果字段见[数据格式](../references/schema.md)。

## 模块职责

| 文件 | 职责 | 写入范围 |
|---|---|---|
| `clean_safety.py` | 校验分组和目录、扫描目标、检查进程与空间、计算状态令牌 | 只读 |
| `clean_backup.py` | 枚举普通文件，复制并核对源文件和副本的 SHA-256 | 创建独立备份目录，排他创建 `manifest.json` 和 `audit_log.json` |
| `clean_cleaner.py` | 按已验证清单逐文件复核，删除异常时尝试恢复 | 仅删除仍匹配的源文件及空子目录，保留缓存根目录 |
| `clean_restore.py` | 校验清单、预览和增量恢复 | 仅在白名单内创建所需子目录、补回缺失文件，保留冲突项 |
| `clean_report_clean.py` | 将脱敏结果渲染为 Markdown | 不读写文件 |
| `clean_cache.py` | 解析子命令，协调检查、备份、清理与恢复 | 显式指定 `--output` 时通过 `scripts/report_writer.py` 导出脱敏 Markdown |

`--targets` 按目录编号精确选择，不能同时传入 `--groups`。兼容参数 `--groups` 选择 DirectX、NVIDIA、AMD、Intel 中的一组或多组。独立命令默认选择全部四组，范围仅限 `%LOCALAPPDATA%` 下的七个通用缓存目录。游戏私有文件、Steam 着色器缓存和反作弊目录不参与清理。扫描跳过符号链接、硬链接和重解析点。

## 在 PowerShell 中使用

在含 `SKILL.md` 的目录运行。`-B` 可避免生成 Python 字节码缓存。把命令选项放在相应子命令之后。示例路径和令牌需按本机实际情况替换，各阶段分开执行。

**预览**　只查看 D3DSCache 和 NVIDIA DXCache时运行以下命令。核对实际目标、大小、进程状态和预计备份空间。仅查看时到此结束。

```powershell
python -X utf8 -B .\scripts\clean_cache.py plan --targets "DirectX:D3DSCache,NVIDIA:DXCache" --format json
```

**清理**　确认游戏与启动器已退出，选择已存在的安全备份父目录。确认需要清理后，沿用预览的目录编号和本次 `confirm_token`。删除前会重新读取清单，核对所有副本，并确认游戏和启动器仍已退出。状态不匹配时重新预览。

```powershell
python -X utf8 -B .\scripts\clean_cache.py apply --targets "DirectX:D3DSCache,NVIDIA:DXCache" --backup-dir "D:\NikkiCacheBackups" --confirm-token "<CLEAN-令牌>" --format json
```

**校验已有备份**　只核对本人保存的清单与副本，缺失或损坏时检查不可用项。此步骤无恢复权限。

```powershell
python -X utf8 -B .\scripts\clean_cache.py verify --manifest "<备份目录>\manifest.json" --format json
```

**恢复**　先用备份目录中的真实清单预览，核对缺失、冲突和不可用项。

```powershell
python -X utf8 -B .\scripts\clean_cache.py rollback --manifest "<备份目录>\manifest.json" --format json
```

确认要补回缺失文件、游戏和启动器已退出后，使用本次预览的 `restore_token`。

```powershell
python -X utf8 -B .\scripts\clean_cache.py rollback --manifest "<备份目录>\manifest.json" --confirm-token "<RESTORE-令牌>" --format json
```

宿主代为操作时先取得本轮 A 项授权。只有预览后进入 `waiting_confirmation` 才请求独立的写入确认。预览令牌不能替代用户授权。详见[操作流程](../references/m4_actions.md)。

## 结果与故障处理

- 默认在终端输出脱敏 Markdown。`--format json` 切换标准输出格式，`--output` 另存脱敏 `.md` 文件。`--force` 只允许覆盖导出的报告。`--no-redact` 仅限无导出的本机 JSON 调试。令牌、清单、本机路径和原始 stderr 不宜分享。
- 备份时 `ok` 目标逐文件核验，`not_found` 目标按空目录处理。只有完整备份通过校验并写出 `verified` 清单后才开始删除。清理后首次进入游戏可能出现着色器重新编译引起的短暂卡顿。

| 退出码 | 处理方式 |
|---|---|
| `0` | 检查 `action`、`dry_run` 和实际计数。预览成功、无文件可清的 `noop`、清理或恢复完成均可返回 0。恢复会保留冲突项。 |
| `2` | 核对参数、路径、进程、空间、令牌和清单。状态发生变化时重新预览。 |
| `3` | 未预期异常。检查实际结果和备份，删除阶段可能已经尝试回滚。 |
| `4` | 备份失败、删除中止、保留改动项或恢复不完整。先查看 `status` 与失败明细，再决定是否从已验证备份恢复。 |
