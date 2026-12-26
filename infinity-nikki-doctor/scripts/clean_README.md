# `scripts/clean_*.py` — M1 通用着色器缓存安全清理模块（已实现）

本组模块负责通用着色器缓存预览、备份、清理与回滚。诊断入口 `run_diagnosis.py` 仅读取证据，只有指定 `--output` 或 `--summary-out` 时才分别导出报告或脱敏摘要。用户独立使用 `clean_cache.py` 时按预览、确认令牌和备份规范操作。宿主 Agent 另须先取得清单授权才能预览，再取得本次预览的独立确认才能写入。

## 1. 文件职责与权限隔离（均在 `scripts/` 下；AST 静态红线强制）

| 文件 | 职责 | 特殊权限边界（其它模块严格禁止） |
|---|---|---|
| `clean_safety.py` | 白名单目标构造、只读扫描、游戏运行预检、`CLEAN-`/`RESTORE-` 令牌、`shutil.disk_usage` 空间预检 | **禁 `open()`、禁任何写/删/建目录调用**；唯一可用 `shutil.disk_usage` 模块 |
| `clean_backup.py` | 枚举目标文件、复制到全新时间戳目录、双向 SHA-256 复核、写 `manifest.json` 与 `audit_log.json` | 仅本模块与 `clean_restore.py` 可调 `shutil.copyfile`；仅可用 `open(..., "x")` **排他新建** `manifest.json`/`audit_log.json`（绝不覆盖已有清单），及 `open(..., "rb")` 算哈希；可用 `mkdir`；**禁 `unlink`/`rmdir`/`shutil`** 其它删除/移动函数 |
| `clean_restore.py` | 严格 `validate_manifest`、Dry-Run 预览、纯增量恢复 | **零删除**：不调 `unlink`/`rmdir`，不覆盖已有不同内容文件，不调 `os.utime`；可用 `mkdir`（仅白名单缓存根下）与 `shutil.copyfile` |
| `clean_cleaner.py` | 核对已验证 manifest 后逐文件复核删除、自底向上删空子目录、异常中止后自动回滚 | **全 `scripts/` 唯一允许调用 `.unlink()` 与 `.rmdir()` 的模块**；**禁 import `shutil`、禁 `open()`** |
| `clean_report_clean.py` | 将 `plan`/`apply`/`rollback` 结果渲染为 Markdown（输入已脱敏） | 纯函数，零 I/O |
| `clean_cache.py` | CLI 入口（`plan` / `apply` / `rollback`） | 禁 `open()` 写入；`--output` 导出脱敏 Markdown 复用 `scripts/report_writer.py: write_report_file` |

## 2. 清理白名单（精确 7 个相对路径，仅限 `%LOCALAPPDATA%` 下）

- `DirectX`：`D3DSCache`
- `NVIDIA`：`NVIDIA/DXCache`、`NVIDIA/VkCache`、`NVIDIA/GLCache`
- `AMD`：`AMD/DXCache`、`AMD/GLCache`
- `Intel`：`Intel/ShaderCache`

**永不纳入清理范围**：Steam `steamapps\shadercache`（只在诊断报告里只读 LIST）、游戏安装目录 `X6Game` 内任何文件（含 `PSOVersion.ini`、`PaperBin`、`.upipelinecache`、`pak`）、任何反作弊目录/进程/服务。遇到符号链接 / Junction / Reparse Point 一律跳过不跟随。

## 3. 子命令与退出码

```text
# 以下命令在 PowerShell 中执行；<SKILL_DIR> 替换为 Skill 根目录绝对路径；
# 必须带 -B（CLI 内部已设 sys.dont_write_bytecode，双保险防止在 Skill 目录生成 __pycache__）；
# clean_cache.py 的所有参数必须写在子命令 plan / apply / rollback 之后

# 1. Dry-Run 预览（默认推荐，零写入）
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan --groups "DirectX,NVIDIA" --output "D:\Reports\m1_plan.md"

# 2. 确认游戏已退出后执行 apply（--backup-dir 与 --confirm-token 必填）
python -B "<SKILL_DIR>\scripts\clean_cache.py" apply --backup-dir "D:\NikkiCacheBackups" --confirm-token "CLEAN-XXXXXXXXXXXXXXXX"

# 3. 回滚：不带令牌先预览（退出码 0，零写入），再带 RESTORE- 令牌纯增量恢复
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "<备份目录>\manifest.json"
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "<备份目录>\manifest.json" --confirm-token "RESTORE-XXXXXXXXXXXXXXXX"
```

公共参数：`--game-path`、`--format {markdown,json}`（默认 `markdown`）、`--output`、`--force`、`--no-redact`（仅限 `--format json` 且无 `--output` 的本机终端模式）、`--groups`（默认 `DirectX,NVIDIA,AMD,Intel`）。

退出码：
- `0`：`plan` 预览；`apply` 完整成功或无文件可清的幂等 `noop`（不建备份目录、不写文件）；`rollback` 预览；`rollback` 全部完成恢复。
- `2`：参数/路径/空间/游戏正在运行/令牌不匹配/manifest 任何字段校验失败 —— **stdout 为空、磁盘零写入**，stderr 中文原因。
- `4`：执行期已识别的安全中止或部分未完成 —— 备份或哈希不一致未进入删除、删除中 `OSError` 已中止并触发自动回滚、回滚后仍有未恢复文件、或存在备份后修改而保留未删的文件。stdout 输出**已脱敏**审计结果。
- `3`：未预期代码异常（删除阶段同样先尽力回滚）。

`stdout` 不打印真实未脱敏的 `backup_root` 或 `manifest.json` 绝对路径；真实路径只打印到执行者本机终端的 `stderr` 并标注“请勿外发”。

## 4. 安全语义与限制（用户须知）

- **状态确认令牌**：`CLEAN-<16位大写hex>` 由规范化 `local_appdata`、分组和每个目标 `(target_rel_posix, file_count, total_bytes, status)` 计算的确定性哈希生成，不存任何令牌文件。`apply` 执行前实时重扫比对，不一致即拒绝。
- **先备份后删，哈希双复核**：只有所有目标扫描为 `ok` 且每个文件源/副本两次 SHA-256 全部一致、成功以 `"x"` 写入 `status="verified"` 的 `manifest.json` 后，`clean_cleaner.py` 才会被调用。
- **回滚纯增量、幂等**：只恢复当前缺失且备份哈希一致的文件；同名不同内容的文件绝不覆盖（记 `conflict`）；重复执行第二次恢复 0 个文件。恢复后 `mtime` 为恢复时刻（不调 `os.utime`）。
- **反作弊与零遥测**：不读反作弊目录内容、不动反作弊进程/服务，不联网、不上报。
