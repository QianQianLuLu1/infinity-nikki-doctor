# M1 通用着色器缓存安全清理、备份与回滚规范

本文件说明 M1 白名单、备份与恢复规则。只读诊断入口 `run_diagnosis.py` 不调用清理工具。用户可独立运行 `clean_cache.py`。宿主 Agent 须先取得本轮清单授权才能预览，再取得对此次预览及备份位置的明确确认。执行 `apply` 时必须提供 `--backup-dir` 和匹配的 `--confirm-token`，备份校验通过才可清理。

## 1. 严格白名单范围

仅允许清理当前 `%LOCALAPPDATA%`（或当前进程环境中 `LOCALAPPDATA` 指向目录）下的 7 个精确相对路径：

| 分组（`--groups` 取值） | 相对路径（相对于 LocalAppData） | 说明 |
|---|---|---|
| `DirectX` | `D3DSCache` | DirectX 通用着色器缓存 |
| `NVIDIA` | `NVIDIA\DXCache` | NVIDIA DirectX 着色器缓存 |
| `NVIDIA` | `NVIDIA\VkCache` | NVIDIA Vulkan 着色器缓存 |
| `NVIDIA` | `NVIDIA\GLCache` | NVIDIA OpenGL 着色器缓存 |
| `AMD` | `AMD\GLCache` | AMD OpenGL 着色器缓存 |
| `AMD` | `AMD\DXCache` | AMD DirectX 着色器缓存 |
| `Intel` | `Intel\ShaderCache` | Intel 着色器缓存 |

- `--groups` 支持 `DirectX,NVIDIA,AMD,Intel` 的子集（默认全部 4 组，大小写不敏感，重复项去重）。NVIDIA 分组含 DX、Vk 和 GL 三个目录，AMD 分组含 DX 和 GL 两个目录。
- **Steam `steamapps\shadercache` 永不进入自动清理白名单**：诊断报告中仅做 LIST 清单展示，绝不往任何 `steamapps` 目录写入、删除或创建备份。
- 路径安全兜底：每个候选目标在解析后必须精确等于 `Path(local_appdata).resolve() / 白名单相对路径`；若目标根目录本身是符号链接或 Windows Reparse Point/Junction，直接标记 `skipped_link` 跳过整个目标。
- 遍历过程中遇以下对象一律跳过并计数，绝不跟随、绝不删除：
  - 符号链接、Junction / Reparse Point（防止链接指向外部“重要文件”目录造成误删）；
  - 反作弊命名目录（`EasyAntiCheat`、`BattlEye`、含 `anticheat`/`xigncode` 等段的目录）；
  - 权限不足或读取异常的目录（记录到 `errors_count`，状态降级 `partial`）。

## 2. 明确永不触碰的对象

1. 游戏安装目录、`X6Game` 下的一切内容：包括 `Saved\PSOVersion.ini`（**永不读取内容、永不修改内容或只读属性**）、`Saved\PaperBin`、`*.upipelinecache`、`pak`、配置文件等。
2. Steam `steamapps` 目录与任何反作弊目录、进程、服务。
3. 注册表、页面文件策略、TDR/MPO/HAGS 策略；不结束任何游戏或后台进程。

## 3. 二次确认与无状态确认令牌（Confirm Token）

### 3.1 `plan`（Dry-Run 预览）
```powershell
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan --groups "DirectX,NVIDIA" --format json
```
- 零文件写入（除非显式指定 `--output <已存在目录下的.md>` 导出脱敏 Markdown 预览）。
- 输出包含：每个白名单目标是否存在、文件数、总字节（MB/GB）、跳过链接/反作弊计数、游戏运行预检结果、预估所需备份盘可用空间，以及本次的 `confirm_token`。

### 3.2 令牌生成与防竞态原理
- `CLEAN-` 令牌由以下规范字段做 JSON 序列化（键排序、无空格分隔符）后的 SHA-256 前 16 位大写十六进制得出：
  - `normcase(resolve(local_appdata))`
  - 排序后的规范 `groups`
  - 每个目标 `(target_rel_posix, file_count, total_bytes, status)` 列表
- **不包含 `elapsed_ms` 等波动字段**，因此同一稳定状态下的多次 `plan` 输出相同令牌。
- `apply` 执行时会**重新实时扫描**当前目标目录状态并重新计算令牌：
  - 若用户未传 `--confirm-token` 或令牌与当前状态不匹配（说明预览后缓存文件有新增/删除/体积变化），直接以退出码 `2` 拒绝，**不创建任何目录、不写任何文件、不删任何文件**，并在 stderr 给出当前最新预览令牌供重新确认。
- 宿主 Agent 仅在清单获批后运行预览。把本轮 `plan` 的目录、数量、大小、备份位置和影响展示给用户并**在对话中获得明确同意后**，才可把令牌传给 `apply`。令牌只核对范围和扫描摘要，不能证明授权。预览或备份位置一旦变化，须重新展示并确认，禁止拿 stderr 中的令牌重试。

## 4. 备份与 `manifest.json` 校验机制（先备份验证、后删源文件）

### 4.1 备份目录要求（`--backup-dir`）
- 必须显式传入一个**已经存在的普通目录**（本工具不会替用户创建最外层 `--backup-dir` 父目录，避免误建路径）。
- 不能是符号链接 / Junction / Reparse Point。
- 不得位于：游戏安装根、`X6Game`（含路径段 `x6game` 兜底拦截）、任何 `steamapps`（含路径段 `steamapps` 兜底拦截）、7 个通用缓存目标目录本身（或与这 7 个目标互相包含嵌套的位置）、`%LOCALAPPDATA%` **根本身**、`%SystemRoot%`（Windows 目录及子目录）、反作弊路径段内，也不得为符号链接 / Junction 或其内部路径。普通非白名单用户目录（如用户自建的 `%LOCALAPPDATA%\Temp\nikki_backup` 或 Steam 库根下不含 `steamapps` 段的位置）不在禁止之列。
- 工具会在该目录下新建唯一子目录：`nikki_cache_backup_<YYYYMMDD_HHMMSS>_<6位随机hex>/`，不会直接往用户的目录根散落文件。
- **可用空间预估**：备份目标所在盘 `shutil.disk_usage(...).free` 必须 `>= 待备份总字节 × 1.15 + 64 MiB`。不满足时在**删除源文件之前**拒绝（退出码 2）。

### 4.2 备份与双向哈希校验流程
1. 在已验证备份子目录内逐目标收集普通文件清单（`relpath` 纯相对 POSIX 路径、大小、SHA-256），跳过符号链接/reparse/反作弊项。
2. 使用 `shutil.copyfile` 复制到备份目录 `<target_rel_posix>/<relpath>`（例如 `<备份子目录>/D3DSCache/sub/a.bin`、`<备份子目录>/NVIDIA/DXCache/c.bin`）；复制前对源文件算 SHA-256，复制完成后对**源文件再次算哈希**并对**备份副本算哈希**，要求**三者一致**且源文件大小不变（证明复制完整且源文件在复制期间未被改动）。若扫描时目标根不存在（`not_found`），视为 0 文件的空缓存目标，以 `scan_status="ok"`、`files=[]` 如实记入 manifest；若扫描为 `partial`/`truncated`/`skipped_link`，整批备份返回 `backup_failed`（退出码 4），绝不进入删除。
3. **只有 100% 文件复制并通过校验后**，才用排他模式（`"x"`）写入 `manifest.json`（`"status": "verified"`）。`audit_log.json` 在 `apply` 结束时（含成功、部分保留或中止回滚结束）用排他模式 `"x"` **一次性写入**，完整记录备份与清理/回滚事件；后续 `rollback` 不会改写它。
4. 若备份阶段发生任何错误（权限拒绝、磁盘满、哈希不一致）：
   - **绝不进入删除阶段**，源缓存保持原样；
   - 不会生成 `status="verified"` 的 `manifest.json`（因此 `rollback` 也不会误信未完成的备份）；
   - 未完成的备份目录路径通过 stderr 告知用户，由用户自行决定是否删除。

### 4.3 `manifest.json` 核心字段
- `schema_version: "m1.manifest.v1"`、`status: "verified"`、`created_at_utc`、`skill_version`
- `local_appdata`、`groups`、`backup_root`
- `targets[]`：`target_key`、`target_rel_posix`、`target_root`、`scan_status`（恒为 `"ok"`）、`files[]`（`relpath`、`size_bytes`、`sha256`）、`subdirs[]`（非根相对子目录 POSIX 路径列表，用于自底向上 `rmdir` 空目录）、`backed_up_bytes`、`skipped_links`、`skipped_protected`
- `total_files`、`total_bytes`

## 5. 删除阶段安全规则与异常自动回滚

`scripts/clean_cleaner.py` 是**全项目唯一包含 `unlink()` 与 `rmdir()` 的模块**：
1. **只删 manifest 中列出的文件**：不遍历删除清单外的“新文件”或“陌生文件”。
2. 删前对每个源文件及其父目录链重新 `lstat` 安全复核（父链无链接/Junction 逃逸）：
   - 已不存在 → 记入 `skipped_missing`（幂等友好，外部已删，不视为失败）；
   - 是符号链接/reparse、非普通文件、或父链包含链接，或当前 SHA-256/体积与 manifest 不一致 → 记入 `skipped_modified`，**保留不删**；
   - 仅当全部一致时才调用 `Path.unlink()` 删除该单个文件。
3. 文件处理完后，自底向上对非根目录、非 reparse 的子目录尝试 `rmdir()`：仅当目录已为空时才会成功（非空目录 `rmdir` 自动失败跳过，不强行清空）。**缓存根目录本身永远保留**，避免句柄占用或权限重置问题。
4. **绝不调用 `shutil.rmtree`**。

**删除中途故障自动回滚**：
- 若在删除某文件时发生非“文件已不存在”的异常，立即停止后续删除；
- 自动调用 `restore.restore_from_manifest` 从已验证备份恢复本次已删但当前缺失的文件（只补缺失项、不覆盖现有项）；
- 外层 `clean_result.status` 返回 `"aborted_rolled_back"`（回滚 `failed_count == 0`）或 `"aborted_rollback_incomplete"`（仍有未恢复项）；对于 `OSError` 返回退出码 `4`，对于其它未预期异常在回滚后返回退出码 `3`。结果与 stderr 中给出中止原因、`clean_result.rollback_result` 明细以及本地 `manifest.json` 路径。
- 若未发生删除中止，但存在 `skipped_modified > 0`（有文件因备份后被修改而保留未删），`clean_result.status = "partial"`，返回退出码 `4` 提醒用户缓存尚未清空且备份仍在可回滚。

## 6. `rollback` 纯增量恢复语义

```powershell
# 1) 无令牌 = Dry-Run 预览（退出码 0，零写入，输出 RESTORE-... 令牌）
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "<备份目录>\manifest.json"

# 2) 带匹配令牌 = 执行恢复
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "<备份目录>\manifest.json" --confirm-token "RESTORE-..."
```

- **Manifest 防篡改校验（任一失败整单退出码 2，零写入）**：
  - 文件名为 `manifest.json`、非链接、≤16 MiB；JSON 合法；
  - `schema_version == "m1.manifest.v1"` 且 `status == "verified"`；
  - 每个 `target_key`/`target_rel_posix` 属于 7 个固定白名单映射之一，且 `target_root` 解析后与当前 `local_appdata` 下对应白名单目录完全一致（防止把恢复目标改到 `C:\Windows` 或游戏目录）；
  - 每条 `relpath` 必须是不含 `..`、不含盘符、不以 `/` 开头、不含反作弊段的相对路径，且解析后位于对应 `target_root` 内，父目录链无符号链接/reparse 逃逸；
  - 每条 `sha256` 必须是 64 位十六进制字符串。
- **恢复规则（Additive-Only，只补不删、绝不覆盖）**：
  - 对每个 manifest 文件，先验证备份目录中对应副本存在且 SHA-256 与 manifest 一致；
  - 目标文件**不存在**：在目标白名单目录内按原相对路径建子目录并 `shutil.copyfile` 复制，复制后复核哈希；
  - 目标文件**已存在且 SHA-256 相同**：跳过（计入 `already_ok`）；
  - 目标文件**已存在但 SHA-256 不同**（或位置已被链接/目录占用）：**绝不覆盖**，计入 `conflict_count` 并在 `conflicts` 中列出相对路径供用户判断（冲突属于用户磁盘现状的保护性保留，不触发退出码 4；只要所有“本可恢复的缺失文件”都恢复成功 `failed_count == 0` 即返回退出码 0）；
  - 备份副本缺失或哈希不符、或目标父目录链存在链接风险或 I/O 写入失败：计入 `failed_count`（写入 `failures` 明细，**不复制损坏内容**）。只要 `failed_count > 0`，`status = "partial"`，即使已尽力恢复了其余全部文件，仍返回退出码 `4`。
- **天然幂等**：对已全部恢复的文件，第二次执行恢复时它们命中 `already_ok`，第二次 `restored_count = 0`（若仍有不同内容冲突项，冲突计数保持原值且永不覆盖）。
- **时间戳说明**：恢复文件的内容字节与相对路径与备份完全一致，但文件修改时间（mtime）为恢复执行时刻（本工具不调用 `os.utime` 修改时间戳属性）。恢复前同样执行游戏运行预检（检测到游戏/启动器进程在运行，或进程查询不可用时以退出码 2 拒绝恢复）。
- **导出说明**：无论 stdout 的 `--format` 是 `markdown` 还是 `json`，`--output` 始终导出一份**已脱敏的 Markdown** 结果文件（通过 `report_writer.py` 导出，绝不包含真实未脱敏的 `backup_root` 或 `manifest.json` 路径）。

## 7. 退出码速查（`clean_cache.py`）

| 退出码 | 含义 |
|---:|---|
| `0` | `plan` 成功（只读预览如实展示 `game_process_check` 结果，`running`/`unknown` 仅提示不阻断只读预览；只有 `apply`/`rollback` 执行态在游戏运行或进程预检 `unknown` fail-closed 时返回 `2`）；`apply` 完整成功或 `noop`（无文件可清）成功；`rollback` 预览成功或恢复 `failed_count == 0`（冲突不覆盖不视为失败） |
| `2` | 参数、路径白名单（含 `--output` 禁写段）、备份目录（含不可等于 `%LOCALAPPDATA%` 根本身）、空间预估、游戏运行预检、确认令牌或 manifest 合法性校验失败（**stdout 为空、零写入/零删除**） |
| `3` | 未预期内部异常（若发生在删除阶段会先执行自动回滚再返回，并输出脱敏审计结果） |
| `4` | 执行期安全中止（如备份校验失败未删源、删除中途 `OSError` 已自动回滚）、`apply` 存在 `skipped_modified` 保留项，或回滚恢复存在 `failed_count > 0` 未恢复项 |

## 8. 本地路径与脱敏边界
- stdout 与 `--output` 导出的 `.md` 报告始终经过 `Redactor` 强脱敏（个人用户名、私人目录等已掩码）。
- 因 `apply` / `rollback` 后用户需要在本地找回备份目录与 `manifest.json`，**真实的本地备份目录路径与 `manifest.json` 完整路径会打印到 stderr**（明确标注“本机终端提示，请勿随报告外发”），该内容不写入导出的 `.md` 报告。
