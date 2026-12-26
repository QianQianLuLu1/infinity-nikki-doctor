# 社区高频信号、置信度与缓存清理边界（【社区高频】）

本文件收录玩家社区多帖复现、或社区现象与引擎通用机制相印证的信号。它们**不是游戏官方定论**，报告中必须标注 `【社区高频】`（或与【官方确认】/【技术推断】交叉时如实标注主导等级），措辞用“可能与……相关”“建议对照测试”，禁止写成“肯定是 XX 导致”。

## 1. 覆盖层与硬件监控后台
- **MSI Afterburner / RivaTuner Statistics Server（RTSS）**：
  - 社区大量反馈与 UE 官方 Issue **UE-148289**（`Opening Project with MSI Afterburner/Riva Tuner running causes GPU Crashed or D3D Device Removed crash`）方向一致。
  - 本 Skill 将其标为 `【社区高频】` 并在证据中附 Epic 官方 Issue 跟踪链接佐证，交叉到 GPU Device Removed 签名时提高排查优先级。
  - 建议动作：完全退出 MSI Afterburner 与 RTSS 后重启游戏做对照测试（由用户手动退出；Skill 进程只读扫描，**绝不 `taskkill` 或终止任何进程**）。
- **Discord 覆盖层、Xbox Game Bar、OBS/录屏软件、Overwolf、NVIDIA App/GeForce Experience 游戏内覆盖（NVIDIA Overlay / ShadowPlay）及其他叠加层**：
  - 社区高频与静默退出、切屏崩溃、GPU Device Reset 相关联。
  - 注意：进程存在**不等于**覆盖层已注入游戏，因此只作为“建议退出后台或关闭覆盖层开关做对照”的低-中权重线索。
  - **不误报原则**：NVIDIA 常驻后台容器服务进程（如普通 `nvcontainer` 服务实例，非明确 Overlay 前端）或普通显卡驱动服务进程**不**等同于覆盖层；匹配白名单只针对明确的覆盖层/监控前端进程名（如 `NVIDIA Share`、`RTSS`、`RTSSHooksLoader64`、`MSIAfterburner`、`Discord`、`GameBar` 相关进程、`obs64`/`obs32` 等），并把匹配进程名数量如实报告。
- **远程控制软件虚拟显示适配器（如 GameViewer / Sunlogin 向日葵 Oray / ToDesk Osmium 等虚拟屏驱动）**：
  - 真机常见多显示器/远程办公 PC 同时存在 1 张物理独显与多个 `virtual_remote` 虚拟显示适配器。虚拟屏适配器本身不代表独显故障，但若用户通过远控串流玩游戏，帧缓冲采集链路可能改变图形呈现路径；报告如实区分物理独显与虚拟适配器数量，不把它们误报成多块物理显卡。

## 2. 着色器 / 管线缓存（PSO / DXCache）与通用缓存清理边界
- **社区高频现象**：卡在固定加载百分比、进入特定区域闪退、版本更新或更换显卡驱动后首次启动极慢或边玩边编译卡顿，社区常与 PSO/着色器缓存不匹配或损坏关联（`【社区高频】`）。
- **机制背景**：Windows DirectX 与显卡厂商维护通用驱动级着色器缓存：
  - `%LOCALAPPDATA%\D3DSCache`（DirectX）
  - `%LOCALAPPDATA%\NVIDIA\DXCache`、`%LOCALAPPDATA%\NVIDIA\VkCache`、`%LOCALAPPDATA%\NVIDIA\GLCache`（NVIDIA）
  - `%LOCALAPPDATA%\AMD\DXCache`、`%LOCALAPPDATA%\AMD\GLCache`（AMD）
  - `%LOCALAPPDATA%\Intel\ShaderCache`（Intel）
  此外 Steam 在各游戏库维护 `steamapps\shadercache`，仅作只读展示。

### 2.1 为什么通用缓存体积大 ≠ 缓存损坏（M2 防误报纪律）
- 通用着色器缓存是系统/驱动的正常持久化缓存，几个 GB 体积本身完全正常。
- 因此 M2 的 `cache_corruption` 维度评分**绝不单凭 `D3DSCache`/`DXCache` 体积大就给高分**；只有当日志/崩溃上下文出现着色器编译失败、`CreateGraphicsPipelineState` 失败、`PSO` 报错或 Pak 读取异常签名，或者驱动刚发生变更（`driver_changed_since_log=true`）且有 GPU/加载异常时，才把“缓存不匹配”作为对照线索之一（缓存目录存在仅作低权重辅助信息）。

### 2.2 M1 缓存清理已实现的范围与铁律（与只读诊断严格分离）
- `run_diagnosis.py` **永远只读**，只列清单（文件数、体积、最近修改时间 UTC、状态）并给出 M1 Dry-Run 入口命令文本，**绝不自动调用清理器**。
- 清理使用独立入口 `python -B scripts/clean_cache.py`。由宿主代为执行时，必须先取得本轮 A 项授权，核对预览后再取得单独的清理或恢复确认。
  1. **先 `plan` Dry-Run**：查看精确目标、文件数、体积、`game_process_check` 与 `CLEAN-` 确认令牌，向用户展示并取得**明确同意**。
  2. **范围严格限 7 个白名单目录**：`D3DSCache`、`NVIDIA\DXCache`、`NVIDIA\VkCache`、`NVIDIA\GLCache`、`AMD\DXCache`、`AMD\GLCache`、`Intel\ShaderCache`；可用 `--groups` 限定分组子集。
  3. **Steam `steamapps\shadercache` 永不进入自动清理白名单**（只展示；如需处理由用户在 Steam 客户端内自行决定），绝不向任何 `steamapps` 路径写入/删除/建备份。
  4. **先备份、三方哈希校验、后删除**：`apply` 必须指定已存在且位置合法的 `--backup-dir` 和当前实时匹配的 `CLEAN-` 令牌；工具在备份子目录中复制并验证（源复制前、源复制后、备份副本三方 SHA-256 一致）成功、写入 `manifest.json` 后才开始删除；备份失败退出码 `4` 且源文件一个不动。
  5. **保护性跳过与故障自动回滚**：备份后被修改的文件记入 `skipped_modified` 保留不删（退出码 `4`）；符号链接/Junction、反作弊目录跳过；删除中途 `PermissionError` 等 I/O 错误立即停止并**自动从备份增量回滚**。缓存根目录本身保留（只清空内部文件与空子目录）。
  6. **纯增量回滚**：`rollback` 先无令牌预览拿 `RESTORE-` 令牌再执行；只恢复当前缺失且备份哈希完好的文件，绝不覆盖已存在的不同内容文件（记为 `conflict`），天然幂等。

### 2.3 清理通用缓存的预期代价（必须如实告知用户）
- 清理通用着色器缓存属于**低风险可回滚对照手段**，不是“官方认证的根治方法”（标注 `【社区高频】`）。
- 清理后的第一次或前几次游戏启动，显卡驱动需要**重新编译着色器**：可能出现首次启动变慢、进入新场景短暂卡顿（shader compilation stutter），属预期现象，通常运行一阵后重新生成缓存即缓解。
- 如果闪退根因是显卡超频不稳、内存余量不足、运行库损坏或官方版本 bug，清缓存不会解决这些问题；所以报告总是把官方修复/完整性校验、驱动核对、内存与覆盖层排查放在前面或并列呈现。

## 3. 游戏私有缓存与 `PSOVersion.ini` 偏方（高风险提示区，永不自动执行）
- **涉及对象**：游戏目录下 `X6Game\Saved\PSOVersion.ini`、`X6Game\Saved\PaperBin`、`*.upipelinecache`。
- **社区流传偏方**：把 `PSOVersion.ini` 中 `PreCompiledPSOVersion=1` 改为 `0` 并将文件设为“只读”，试图强制重新编译 PSO 管线缓存；或删除 `PaperBin` 目录。
- **为什么本 Skill 只提示风险、绝不动手**
  1. 这些对象位于**游戏安装目录内**，改写/删除属于修改游戏目录文件，触碰本工具合规红线，并可能影响反作弊或完整性校验。
  2. 可能副作用包括：每次启动重新编译导致启动/加载持续变慢、游戏版本更新后文件被官方覆盖回滚、文件校验异常或启动失败。
  3. “只读”属性修改同样是对游戏目录的写入变更，**M1/M2 永不执行**。
  4. 官方 1.0 已把特定光追闪退列为已修复版本项：对于旧社区偏方，报告明确劝阻继续修改 `PSOVersion.ini`，引导走官方更新与正常画质开关。
- **Skill 展示内容**：仅展示 `PSOVersion.ini` 的“是否存在、字节大小、最后修改时间（UTC）、是否链接”元数据（内容永不 `open` 读取，属性永不修改），以及 `PaperBin` 与 `*.upipelinecache` 的存在性/体积/最新 mtime 元数据。
