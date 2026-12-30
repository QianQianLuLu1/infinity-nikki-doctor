# M1 通用着色器缓存安全清理、备份与回滚规范

`scripts/run_diagnosis.py` 只读诊断，不调用清理工具。手动操作可直接使用 [scripts/clean_cache.py 命令示例](../scripts/clean_README.md)。由助手代办清理或恢复时，先批准预览，只有进入 `waiting_confirmation` 才需单独确认写入。仅查看、没有待处理文件或预检未通过时到此结束。详见[本轮授权与执行](m4_actions.md)。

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
- Steam `steamapps\shadercache` 仅在诊断中列出。清理器不在 `steamapps` 中写入、删除或创建备份。
- 每个目标解析后应与 `Path(local_appdata).resolve() / 白名单相对路径` 一致。根目录或路径中发现链接或重解析点时，整个目标标记为 `skipped_link`。
- 扫描跳过以下项目并记录数量。
  - 符号链接、硬链接及 Junction 等重解析点。
  - 反作弊目录，如 `EasyAntiCheat`、`BattlEye`，以及名称含 `anticheat` 或 `xigncode` 等受保护片段的目录。
  - 无法读取的项目。读取错误计入 `errors_count`，扫描可能标为 `partial`。

## 2. 清理与恢复的范围

清理与恢复不修改游戏安装目录、`Saved\PSOVersion.ini`、`Saved\PaperBin`、`*.upipelinecache`、`pak` 或 Steam `steamapps`。独立的诊断探针可以读取 `PSOVersion.ini` 中的 `PreCompiledPSOVersion`，不会更改文件或只读属性。

缓存操作不接触反作弊目录、进程或服务，不更改注册表、页面文件或图形系统策略，不结束游戏和后台进程。

## 3. 预览和确认令牌

### 3.1 `plan`（Dry-Run 预览）
```powershell
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan --groups "DirectX,NVIDIA" --format json
```
- 游戏或启动器运行中、进程状态未知时也可预览。`plan` 不修改缓存或生成备份，显式指定 `--output` 时才另存脱敏 Markdown。
- 预览列出目标状态、文件数、大小、跳过的链接和受保护项、进程检查结果、预计备份空间和 `confirm_token`。若计划清理，请在游戏和启动器均退出、扫描完整后核对最新预览。

### 3.2 令牌校验范围
- `CLEAN-` 令牌由以下规范字段做 JSON 序列化（键排序、无空格分隔符）后的 SHA-256 前 16 位大写十六进制得出：
  - `normcase(resolve(local_appdata))`
  - 排序后的规范 `groups`
  - 每个目标 `(target_rel_posix, file_count, total_bytes, status, inventory)` 列表。目录摘要包含排序后的文件名、大小和修改时间，备份前再次核对。链接、硬链接和重解析点均跳过
- `RESTORE-` 令牌取决于清单摘要及各文件的目标目录、相对路径和恢复动作。两种令牌都没有定时过期机制。`CLEAN-` 只核对扫描摘要，逐文件内容由备份和删除时的哈希校验保护。
- `apply` 接收 `--backup-dir` 和 `--confirm-token`，按 `plan` 的 `--targets` 或 `--groups` 重扫。令牌不匹配或扫描不完整（`scan_degraded=true`）时，预检返回 `2`，不创建备份。`rollback` 不带令牌时只预览，带令牌才请求恢复。
- 令牌不能证明授权。宿主展示目标、数量、大小、备份位置和风险后，按本轮确认语核实用户选择。预览或目标变化时重新预览并确认，不直接用 stderr 中的令牌重试。

## 4. 备份与 `manifest.json` 校验机制（先备份验证、后删源文件）

### 4.1 备份目录要求（`--backup-dir`）
- `--backup-dir` 指向已存在的普通目录。脚本只创建其下的备份子目录。
- 不能是符号链接 / Junction / Reparse Point。
- 选择独立的备份位置，避开游戏安装目录、`X6Game`、`steamapps`、七个通用缓存目录、Windows 和反作弊目录。不能直接选择 `%LOCALAPPDATA%` 根目录。备份盘应有足够空间并能在恢复时访问。
- 工具会在该目录下新建唯一子目录：`nikki_cache_backup_<YYYYMMDD_HHMMSS>_<6位随机hex>/`，不会直接往用户的目录根散落文件。
- 有文件待清理时，所需可用空间为 `int(待备份总字节 × 1.15) + 64 MiB`。空间不足时返回 `2`。通过预检后若没有待清理文件，则返回 `noop`，不创建备份。

### 4.2 备份与双向哈希校验流程
1. 创建备份子目录后，重新枚举源缓存中的普通文件，核对相对路径、文件大小和修改时间组成的目录摘要。`not_found` 按空目标写入清单（`scan_status="ok"`、`files=[]`）。此阶段若目录内容变化或重扫不完整，返回 `backup_failed` 和退出码 `4`，保留源文件。
2. 用 `shutil.copyfile` 将文件复制到备份目录的 `<target_rel_posix>/<relpath>` 下，例如 `NVIDIA/DXCache/c.bin`。复制前后核对源文件的 SHA-256 和大小，再确认副本的 SHA-256 与源文件一致。
3. 校验通过且清单编码为 UTF-8 后不超过 16 MiB，才以排他模式新建 `manifest.json`。删除前按恢复时的规则重新读取清单，与刚生成的记录核对，再复查所有备份副本的大小和 SHA-256。
4. 备份或回读失败时返回 `4`，源缓存保持原样。回读失败后可能留下带 `verified` 标记的清单，仍需单独校验副本。
5. 删除前再次核对进程。若游戏或启动器已打开，或此时无法确认其状态，返回 `process_recheck_failed` 和退出码 `4`，保留已校验的备份及全部源文件。确认退出后重新预览。
6. 记录清理结果后，尝试新建 `audit_log.json`。可用 `audit_log_written` 核对写入结果。备份失败且已创建备份目录时也会尝试写入日志。后续恢复不改写它。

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
3. 处理完文件后，自底向上对清单中的普通子目录尝试 `rmdir()`，仅移除已空的目录。保留缓存根目录和非空子目录。
4. 若清理前目标根已变成链接或重解析点，保留该目录并记录到 `skipped_targets`。

**删除中断与部分清理**
- 删除文件时遇到意外异常会停止后续删除。文件已经不存在时记为 `skipped_missing`，继续处理。
- 删除中断后，`restore.restore_from_manifest` 尝试从已验证备份补回清单内缺失的文件，保留已有文件。
- 查看 `clean_result.rollback_result`。回滚无失败项时 `clean_result.status` 为 `aborted_rolled_back`，否则为 `aborted_rollback_incomplete`。引起中断的异常为 `OSError` 时返回 `4`，其他未预期异常返回 `3`。
- 删除未中断但有 `skipped_modified` 或 `skipped_targets` 时，`clean_result.status` 为 `partial`，退出码为 `4`。先检查保留的文件或目录，再决定是否恢复。

### 单独校验已有备份

在 Skill 根目录运行 `python -B .\scripts\clean_cache.py verify --manifest "<清单路径>" --format json`。`verify` 只接受 `--manifest` 和可选的 `--format`，不查询游戏进程、不写文件、不生成恢复令牌。只使用本人保留的备份。清单结构检查见下节。校验会比对副本与清单中的 SHA-256，并检查目标现状。冲突项保留，存在不可用项时返回 `4`。

## 6. `rollback` 预览与增量恢复

```powershell
# 1) 不带令牌时只读预览。退出码 0 表示预览完成，执行前还需核对进程和不可用项。
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "<备份目录>\manifest.json"

# 2) 带匹配令牌 = 执行恢复
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "<备份目录>\manifest.json" --confirm-token "RESTORE-..."
```

- **清单校验**　以下任一项不符时返回 `2`，不恢复文件。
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
- 再次预览时，已经恢复且内容相同的文件计入 `already_ok`。原有冲突继续保留。再次执行前请使用新预览的令牌。
- 写入前须确认游戏和启动器已退出。恢复文件沿用原相对路径和内容，修改时间为实际恢复时间。
- 若由助手代办，预览出现不可用项或进程检查未通过时，先解决问题并重新预览。仅在满足条件且确有缺失文件时确认写入。

## 7. 退出码速查（`clean_cache.py`）

| 退出码 | 含义 |
|---:|---|
| `0` | 预览成功、备份核验完整、清理成功或 `noop`、恢复完成且 `failed_count == 0`。恢复时保留冲突文件。预览可在游戏运行中或进程状态未知时返回 0 |
| `2` | 参数、路径、空间、初次扫描、进程、令牌或清单预检失败。清理和恢复写入前，`game_process_check.checked` 须为 `true` 且 `is_running` 为 `false` |
| `3` | 未预期内部异常。若发生在删除阶段，检查是否已尝试回滚及其结果 |
| `4` | `verify` 有不可用项、备份或删除前复核失败、删除因 `OSError` 中止、清理部分完成或恢复有失败项 |

## 8. 本地路径与脱敏边界
- 终端输出默认脱敏。`plan`、`apply` 和 `rollback` 可用 `--output` 另存脱敏 Markdown（`.md`），与终端格式无关。这三个子命令仅在本机调试且不导出时可用 `--format json --no-redact`。预览结果可能含确认令牌，分享前请移除令牌和可识别的路径。
- `apply` 生成备份后，或带令牌的 `rollback` 完成后，本机 stderr 会提示备份目录及 `manifest.json` 的完整路径。这些路径不写入导出的报告，请勿外发。
