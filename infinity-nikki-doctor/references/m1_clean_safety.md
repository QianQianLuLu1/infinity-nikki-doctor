# M1 通用着色器缓存安全清理、备份与回滚规范

只读诊断入口 `run_diagnosis.py` 不调用缓存清理工具。用户可以独立运行 `clean_cache.py`，完整命令示例见[缓存模块说明](../scripts/clean_README.md)。通过助手操作时，先批准本轮清单中的预览项。只有状态进入 `waiting_confirmation` 才需要再确认写入。仅查看、没有待处理文件或预检未通过时，不进入写入步骤。详见[本轮授权与执行](m4_actions.md)。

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

- `plan` 与 `apply` 优先用 `--targets` 指定确切目录。可选 `DirectX:D3DSCache`、`NVIDIA:DXCache`、`NVIDIA:VkCache`、`NVIDIA:GLCache`、`AMD:DXCache`、`AMD:GLCache`、`Intel:ShaderCache`。同时指定 `--groups` 会拒绝。预览和执行使用完全相同的编号。
- 故障方案只在有着色器编译或 PSO 失败证据时提议。DirectX 或缺少接口信息时先考虑系统 D3DSCache，再根据唯一显卡选择相应 DX 或 Intel 缓存。Vulkan 只匹配 NVIDIA VkCache，OpenGL 仅匹配对应厂商的 GLCache。接口明确但无法匹配时不列清理项。旧帖、目录体积或驱动资料均不构成清理依据。
- `--groups` 支持 `DirectX,NVIDIA,AMD,Intel` 的子集（默认全部 4 组，大小写不敏感，重复项去重）。NVIDIA 分组含 DX、Vk 和 GL 三个目录，AMD 分组含 DX 和 GL 两个目录。
- **Steam `steamapps\shadercache` 永不进入自动清理白名单**：诊断报告中仅做 LIST 清单展示，绝不往任何 `steamapps` 目录写入、删除或创建备份。
- 路径安全兜底：每个候选目标在解析后必须精确等于 `Path(local_appdata).resolve() / 白名单相对路径`；若目标根目录本身是符号链接或 Windows Reparse Point/Junction，直接标记 `skipped_link` 跳过整个目标。
- 遍历过程中遇以下对象一律跳过并计数，绝不跟随、绝不删除：
  - 符号链接、Junction / Reparse Point（防止链接指向外部“重要文件”目录造成误删）；
  - 反作弊命名目录（`EasyAntiCheat`、`BattlEye`、含 `anticheat`/`xigncode` 等段的目录）；
  - 权限不足或读取异常的目录（记录到 `errors_count`，状态降级 `partial`）。

## 2. 清理与恢复的范围

清理与恢复不修改游戏安装目录、`Saved\PSOVersion.ini`、`Saved\PaperBin`、`*.upipelinecache`、`pak` 或 Steam `steamapps`。独立的诊断探针可以读取 `PSOVersion.ini` 中的 `PreCompiledPSOVersion`，不会更改文件或只读属性。

缓存操作不接触反作弊目录、进程或服务，不更改注册表、页面文件或图形系统策略，不结束游戏和后台进程。

## 3. 二次确认与无状态确认令牌（Confirm Token）

### 3.1 `plan`（Dry-Run 预览）
```powershell
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan --groups "DirectX,NVIDIA" --format json
```
- 零文件写入（除非显式指定 `--output <已存在目录下的.md>` 导出脱敏 Markdown 预览）。
- 输出包含：每个白名单目标是否存在、文件数、总字节（MB/GB）、跳过链接/反作弊计数、游戏运行预检结果、预估所需备份盘可用空间，以及本次的 `confirm_token`。

### 3.2 令牌校验范围
- `CLEAN-` 令牌由以下规范字段做 JSON 序列化（键排序、无空格分隔符）后的 SHA-256 前 16 位大写十六进制得出：
  - `normcase(resolve(local_appdata))`
  - 排序后的规范 `groups`
  - 每个目标 `(target_rel_posix, file_count, total_bytes, status, inventory)` 列表。目录摘要包含排序后的文件名、大小和修改时间，备份前再次核对。链接、硬链接和重解析点均跳过
- `RESTORE-` 令牌取决于清单摘要及各文件的目标目录、相对路径和恢复动作。两种令牌都没有定时过期机制。`CLEAN-` 只核对扫描摘要，逐文件内容由备份和删除时的哈希校验保护。
- `apply` 需要 `--backup-dir` 及 `--confirm-token`，并重扫与 `plan` 相同的 `--targets` 或 `--groups`。令牌不匹配时返回 `2`。恢复时省略令牌表示预览，提供令牌才请求写入。
- 令牌不能证明授权。宿主展示目标、数量、大小、备份位置和风险后，按本轮确认语核实用户选择。预览或目标变化时重新预览并确认，不直接用 stderr 中的令牌重试。

## 4. 备份与 `manifest.json` 校验机制（先备份验证、后删源文件）

### 4.1 备份目录要求（`--backup-dir`）
- 必须显式传入一个**已经存在的普通目录**（本工具不会替用户创建最外层 `--backup-dir` 父目录，避免误建路径）。
- 不能是符号链接 / Junction / Reparse Point。
- 选择独立的备份位置，避开游戏安装目录、`X6Game`、`steamapps`、七个通用缓存目录、Windows 和反作弊目录。不能直接选择 `%LOCALAPPDATA%` 根目录。备份盘应有足够空间并能在恢复时访问。
- 工具会在该目录下新建唯一子目录：`nikki_cache_backup_<YYYYMMDD_HHMMSS>_<6位随机hex>/`，不会直接往用户的目录根散落文件。
- **可用空间预估**：备份目标所在盘 `shutil.disk_usage(...).free` 必须 `>= 待备份总字节 × 1.15 + 64 MiB`。不满足时在**删除源文件之前**拒绝（退出码 2）。

### 4.2 备份与双向哈希校验流程
1. 在已验证备份子目录内逐目标收集普通文件清单（`relpath` 纯相对 POSIX 路径、大小、SHA-256），跳过符号链接/reparse/反作弊项。
2. 使用 `shutil.copyfile` 复制到备份目录 `<target_rel_posix>/<relpath>`（例如 `<备份子目录>/D3DSCache/sub/a.bin`、`<备份子目录>/NVIDIA/DXCache/c.bin`）；复制前对源文件算 SHA-256，复制完成后对**源文件再次算哈希**并对**备份副本算哈希**，要求**三者一致**且源文件大小不变（证明复制完整且源文件在复制期间未被改动）。若扫描时目标根不存在（`not_found`），视为 0 文件的空缓存目标，以 `scan_status="ok"`、`files=[]` 如实记入 manifest；若扫描为 `partial`/`truncated`/`skipped_link`，整批备份返回 `backup_failed`（退出码 4），绝不进入删除。
3. 校验通过且清单编码为 UTF-8 后不超过 16 MiB，才以排他模式新建 `manifest.json`。删除前按恢复时的规则重新读取清单，与刚生成的记录核对，再复查所有备份副本的大小和 SHA-256。
4. 备份或回读失败时返回 `4`，源缓存保持原样。回读时发生的错误可能留下清单，即使文件内含 `verified` 也不能单凭这个字段认定副本完整。请检查本机提示，缩小范围或换用可靠的备份盘后重新预览。
5. 尝试新建 `audit_log.json`。成功清理后可用 `audit_log_written` 核对是否写入。后续恢复不会改写它。
6. 备份完成后，删除前再次只读核对进程名。若此时游戏或启动器已打开，或无法确认其状态，返回 `process_recheck_failed` 和退出码 `4`，保留已校验的备份及所有源文件。确认退出后请重新预览。

### 4.3 `manifest.json` 核心字段
- `schema_version: "m1.manifest.v1"`、`status: "verified"`、`created_at_utc`、`skill_version`
- `local_appdata`、`groups`、`backup_root`
- `targets[]`：`target_key`、`target_rel_posix`、`target_root`、`scan_status`（恒为 `"ok"`）、`files[]`（`relpath`、`size_bytes`、`sha256`）、`subdirs[]`（非根相对子目录 POSIX 路径列表，用于自底向上 `rmdir` 空目录）、`backed_up_bytes`、`skipped_links`、`skipped_protected`
- `total_files`、`total_bytes`

## 5. 删除阶段安全规则与异常自动回滚

`scripts/clean_cleaner.py` 负责删除已备份的缓存文件。
1. **只删 manifest 中列出的文件**：不遍历删除清单外的“新文件”或“陌生文件”。
2. 删前对每个源文件及其父目录链重新 `lstat` 安全复核（父链无链接/Junction 逃逸）：
   - 已不存在 → 记入 `skipped_missing`（幂等友好，外部已删，不视为失败）；
   - 是符号链接/reparse、非普通文件、或父链包含链接，或当前 SHA-256/体积与 manifest 不一致 → 记入 `skipped_modified`，**保留不删**；
   - 仅当全部一致时才调用 `Path.unlink()` 删除该单个文件。
3. 文件处理完后，自底向上对非根目录、非 reparse 的子目录尝试 `rmdir()`：仅当目录已为空时才会成功（非空目录 `rmdir` 自动失败跳过，不强行清空）。**缓存根目录本身永远保留**，避免句柄占用或权限重置问题。
4. **绝不调用 `shutil.rmtree`**。

**删除中途故障自动回滚**：
- 若在删除某文件时发生非“文件已不存在”的异常，立即停止后续删除；
- 自动调用 `restore.restore_from_manifest`，尝试从已验证的备份补回清单内当前缺失的文件，保留已有文件；
- 外层 `clean_result.status` 返回 `"aborted_rolled_back"`（回滚 `failed_count == 0`）或 `"aborted_rollback_incomplete"`（仍有未恢复项）；对于 `OSError` 返回退出码 `4`，对于其它未预期异常在回滚后返回退出码 `3`。结果与 stderr 中给出中止原因、`clean_result.rollback_result` 明细以及本地 `manifest.json` 路径。
- 若未发生删除中止，但存在 `skipped_modified > 0`（有文件因备份后被修改而保留未删），`clean_result.status = "partial"`，返回退出码 `4` 提醒用户缓存尚未清空且备份仍在可回滚。

### 单独校验已有备份

按玩家点选的 `manifest.json` 运行 `python -B .\scripts\clean_cache.py verify --manifest "<清单路径>" --format json`。清单只接受本机普通目录内的单链接文件，拒绝重复字段、目录编号与分组不符、路径越界和数量或大小不一致。逐份检查备份内容与清单 SHA-256，汇总缺失、已相同、冲突和不可用数量，不写文件或生成恢复令牌。完整性只能说明文件与这份清单一致，不能证明清单来自可信人员。仅使用玩家自己保留的备份。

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
  - 目标文件**不存在**：在目标白名单目录内按原相对路径建子目录并排他创建目标（`xb`）后复制，遇到刚生成的同名文件保留并记为冲突，复制完成后复核哈希；
  - 目标文件**已存在且 SHA-256 相同**：跳过（计入 `already_ok`）；
  - 目标文件**已存在但 SHA-256 不同**（或位置已被链接/目录占用）：**绝不覆盖**，计入 `conflict_count` 并在 `conflicts` 中列出相对路径供用户判断（冲突属于用户磁盘现状的保护性保留，不触发退出码 4；只要所有“本可恢复的缺失文件”都恢复成功 `failed_count == 0` 即返回退出码 0）；
  - 备份副本缺失或哈希不符、或目标父目录链存在链接风险或 I/O 写入失败：计入 `failed_count`（写入 `failures` 明细，**不复制损坏内容**）。只要 `failed_count > 0`，`status = "partial"`，即使已尽力恢复了其余全部文件，仍返回退出码 `4`。
- **天然幂等**：对已全部恢复的文件，第二次执行恢复时它们命中 `already_ok`，第二次 `restored_count = 0`（若仍有不同内容冲突项，冲突计数保持原值且永不覆盖）。
- **时间戳说明**：恢复文件的内容字节与相对路径与备份完全一致，但文件修改时间（mtime）为恢复执行时刻（本工具不调用 `os.utime` 修改时间戳属性）。恢复前同样执行游戏运行预检（检测到游戏/启动器进程在运行，或进程查询不可用时以退出码 2 拒绝恢复）。
- **导出说明**：无论 stdout 的 `--format` 是 `markdown` 还是 `json`，`--output` 始终导出一份**已脱敏的 Markdown** 结果文件（通过 `report_writer.py` 导出，绝不包含真实未脱敏的 `backup_root` 或 `manifest.json` 路径）。

## 7. 退出码速查（`clean_cache.py`）

| 退出码 | 含义 |
|---:|---|
| `0` | 预览成功、备份核验完整、清理成功或 `noop`、恢复完成且 `failed_count == 0`。恢复时保留冲突文件。预览可在游戏运行中或进程状态未知时返回 0 |
| `2` | 参数、路径、空间、进程、令牌或清单校验失败。清理和恢复写入前，`game_process_check.checked` 须为 `true` 且 `is_running` 为 `false` |
| `3` | 未预期内部异常。若发生在删除阶段，检查是否已尝试回滚及其结果 |
| `4` | 备份不可用、删除前复核失败未删源、删除中途因 `OSError` 中止并尝试回滚、`apply` 保留了已改动的文件，或恢复存在 `failed_count > 0` 的未恢复项 |

## 8. 本地路径与脱敏边界
- stdout 默认脱敏。仅在本机调试时允许使用 `--format json --no-redact`，不能同时指定 `--output`。显式导出的 `.md` 始终脱敏，但预览结果可能含确认令牌，分享前应移除令牌和可识别的路径。
- 因 `apply` / `rollback` 后用户需要在本地找回备份目录与 `manifest.json`，**真实的本地备份目录路径与 `manifest.json` 完整路径会打印到 stderr**（明确标注“本机终端提示，请勿随报告外发”），该内容不写入导出的 `.md` 报告。
