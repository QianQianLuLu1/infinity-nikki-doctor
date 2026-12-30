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
| `clean_cache.py` | 解析子命令，协调检查、备份、清理与恢复 | `plan`、`apply`、`rollback` 可通过 `scripts/report_writer.py` 另存脱敏 Markdown |

`plan` 和 `apply` 用 `--targets` 精确选择目录，或用 `--groups` 选择 DirectX、NVIDIA、AMD、Intel 中的一组或多组。两者互斥，都省略时默认选择全部四组。范围仅限 `%LOCALAPPDATA%` 下的七个通用缓存目录。扫描跳过符号链接、硬链接和重解析点。游戏私有文件、Steam 着色器缓存和反作弊目录不参与清理。`verify` 和 `rollback` 的范围由备份清单决定。

## 在 PowerShell 中使用

在含 `SKILL.md` 的目录运行。`-B` 可避免生成 Python 字节码缓存。把命令选项放在相应子命令之后。示例路径和令牌需按本机实际情况替换，各阶段分开执行。

**预览**　以下命令只查看 D3DSCache 和 NVIDIA DXCache。游戏或启动器运行时也能查看目录、文件数、大小、进程状态和预计备份空间。只想查看占用时到此结束。

```powershell
python -X utf8 -B .\scripts\clean_cache.py plan --targets "DirectX:D3DSCache,NVIDIA:DXCache" --format json
```

**清理**　正常退出游戏与启动器。若预览时仍在运行、进程状态未知或扫描不完整，先重新预览。核对目标和备份空间，选择已存在的安全备份父目录，沿用本次预览的目录编号和 `confirm_token`。删除前脚本会回读清单、核对所有副本并复查进程状态。

```powershell
python -X utf8 -B .\scripts\clean_cache.py apply --targets "DirectX:D3DSCache,NVIDIA:DXCache" --backup-dir "D:\NikkiCacheBackups" --confirm-token "<CLEAN-令牌>" --format json
```

**校验已有备份**　`verify` 只接受 `--manifest` 和可选的 `--format`。它核对本人保存的清单与副本，不查询游戏进程、不导出报告，也不签发恢复令牌。若有不可用项，查看 `unavailable_count` 和 `per_target`。

```powershell
python -X utf8 -B .\scripts\clean_cache.py verify --manifest "<备份目录>\manifest.json" --format json
```

**恢复**　先用备份目录中的真实清单预览，核对缺失、冲突和不可用项。省略 `--confirm-token` 时只读预览，可在游戏运行时查看。

```powershell
python -X utf8 -B .\scripts\clean_cache.py rollback --manifest "<备份目录>\manifest.json" --format json
```

确认要补回缺失文件后，正常退出游戏和启动器。核对最新预览中的 `can_execute` 和 `restore_token`。若目标文件或清单发生变化，先重新预览。

```powershell
python -X utf8 -B .\scripts\clean_cache.py rollback --manifest "<备份目录>\manifest.json" --confirm-token "<RESTORE-令牌>" --format json
```

宿主代为操作时先取得本轮 A 项授权。只有预览后进入 `waiting_confirmation` 才请求独立的写入确认。预览令牌不能替代用户授权。详见[操作流程](../references/m4_actions.md)。

## 结果与故障处理

- 默认在终端输出脱敏 Markdown，`--format json` 切换终端输出格式。令牌、清单、本机路径和原始 stderr 请留在本机。
- `plan`、`apply` 和 `rollback` 的 `--output` 始终另存脱敏 Markdown（`.md`），即使终端输出 JSON 也一样。`--force` 只允许覆盖导出的报告。`--no-redact` 仅用于不导出文件的本机 JSON 调试。`verify` 不接受这三个选项。
- 备份时 `ok` 目标逐文件核验，`not_found` 目标按空目录处理。只有完整备份通过校验并写出 `verified` 清单后才开始删除。清理后首次进入游戏可能出现着色器重新编译引起的短暂卡顿。

| 退出码 | 处理方式 |
|---|---|
| `0` | 预览成功、备份校验通过、无文件可清的 `noop`、清理或恢复完成。核对 `action` 和实际计数。恢复会保留冲突项。 |
| `2` | 参数、路径、进程、空间、令牌或清单预检失败，或清理前扫描不完整。核对提示，状态变化时重新预览。 |
| `3` | 未预期异常。检查实际结果和备份，删除阶段可能已经尝试回滚。 |
| `4` | `verify` 发现不可用项、备份或删除前复核失败、删除因 I/O 异常中止、保留改动项或恢复不完整。查看 `status` 与失败明细，核实源文件和备份现状。 |
