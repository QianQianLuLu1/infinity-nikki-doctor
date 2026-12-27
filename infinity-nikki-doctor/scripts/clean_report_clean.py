"""Pure Markdown renderer for M1 clean_cache plan / apply / verify / rollback results.

Input `result` must already be redacted by Redactor in the CLI layer.
Pure function: no filesystem access, no `open`, no `mkdir`.
"""

from __future__ import annotations

from typing import Any

from scripts import SKILL_VERSION


def _cell(value: Any) -> str:
    if value is None:
        return "—"
    s = str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()
    return s if s else "—"


def _fmt_mb(b: Any) -> str:
    if isinstance(b, (int, float)):
        return f"{b / (1024 ** 2):.2f} MB"
    return "—"


def _game_check_lines(gc: dict[str, Any] | None) -> list[str]:
    gc = gc or {}
    st = gc.get("status")
    if st == "ok" and gc.get("is_running") is False:
        desc = "**未检测到游戏/官方启动器运行**"
    elif st == "ok" and gc.get("is_running") is True:
        names = "、".join(f"`{_cell(n)}`" for n in (gc.get("matched_process_names") or []))
        desc = f"**检测到游戏/官方启动器正在运行**：{names}（apply 拒绝执行，绝不代为结束进程）"
    else:
        desc = "**进程状态未知**（CIM 查询不可用；plan 降级展示，apply/回滚执行拒绝继续）"
    return [
        "### 游戏与官方启动器运行预检",
        "",
        f"- 预检结论：{desc}",
        f"- 已扫描进程数：{_cell(gc.get('scanned_process_count'))}；匹配规则：进程名去 `.exe` 小写后以 `x6game` 或 `infinitynikki` 开头。",
        "",
    ]


def _target_table(targets: list[dict[str, Any]], extra_header: str = "", extra_row: str = "") -> list[str]:
    lines = [
        "| 分组 | 目标名称 | 脱敏路径 | 文件数 | 体积 | 扫描状态 |" + extra_header,
        "|---|---|---|---:|---:|---|" + extra_row,
    ]
    for t in targets:
        st = str(t.get("status") or "unknown")
        if t.get("skipped_links"):
            st += f"（跳过链接 {t['skipped_links']}）"
        if t.get("skipped_protected"):
            st += f"（跳过反作弊命名项 {t['skipped_protected']}）"
        lines.append(
            f"| {_cell(t.get('group') or t.get('vendor_group'))} | {_cell(t.get('name'))} | `{_cell(t.get('path') or t.get('target_root'))}` | "
            f"{t.get('file_count', 0)} | {_fmt_mb(t.get('total_bytes'))} | {_cell(st)} |"
        )
    lines.append("")
    return lines


def render_clean_markdown(result: dict, links: dict | None = None) -> str:
    """Render an M1 clean_cache plan/apply/verify/rollback result dict into Markdown."""
    result = result or {}
    action = result.get("action") or result.get("subcommand") or "plan"
    lines: list[str] = []
    red = result.get("redaction") or {}
    red_txt = "已脱敏（分享前请复核）" if red.get("applied", True) else "未脱敏（仅限本机查看，请勿外传）"

    title_map = {
        "verify": "备份完整性检查",
        "plan": "M1 通用缓存清理预览（Dry-Run，不修改缓存）",
        "apply": "M1 通用缓存安全清理执行结果",
        "rollback": "M1 通用缓存回滚恢复结果",
    }
    lines.append(f"# 《无限暖暖》通用着色器缓存安全清理 · {_cell(title_map.get(action, action))}")
    lines.extend(["", "由 Nikki Doctor · 暖暖诊所 生成。玩家社区工具，与游戏官方无隶属关系。", ""])
    lines.append(f"- **生成时间（UTC）**：{_cell(result.get('generated_at_utc'))}；**Skill 版本**：{_cell(result.get('skill_version', SKILL_VERSION))}；**退出码**：`{_cell(result.get('exit_code'))}`")
    lines.append(f"- **隐私处理**：{red_txt}；真实备份目录与 `manifest.json` 绝对路径仅在执行终端 stderr 中显示，不写入本报告。")
    lines.append("- **白名单边界**：仅限 `%LOCALAPPDATA%` 下 `D3DSCache`、`NVIDIA\\DXCache`、`NVIDIA\\VkCache`、`NVIDIA\\GLCache`、`AMD\\DXCache`、`AMD\\GLCache`、`Intel\\ShaderCache` 七个通用缓存目录。**永不触碰**游戏安装目录、Steam `steamapps`、游戏私有缓存（`PSOVersion.ini` / `PaperBin` / `.upipelinecache`）与任何反作弊目录/进程。")
    lines.append("")

    if action == "verify":
        lines.extend(["## 文件核验", "",
                      f"- 缺失且有已校验的备份可补回　{result['would_restore']}",
                      f"- 已存在且内容一致　{result['already_ok']}",
                      f"- 目标冲突，保留现有文件　{result['conflict_count']}",
                      f"- 备份损坏、缺失或无法验证　{result['unavailable_count']}",
                      "", "本次没有修改文件。恢复须在备份可用时重新预览并单独确认。"])
        return "\n".join(lines) + "\n"

    lines.extend(_game_check_lines(result.get("game_process_check")))

    if action == "plan":
        lines.append("## 一、待清理目标预览")
        lines.append("")
        lines.extend(_target_table(result.get("targets") or []))
        lines.append(f"- **合计待清理文件**：{result.get('total_files', 0)} 个，约 **{_fmt_mb(result.get('total_bytes'))}**（{result.get('total_bytes', 0)} 字节）。")
        lines.append(f"- **预估所需备份空间（含 15% 余量 + 64 MiB 安全垫）**：{_fmt_mb(result.get('required_backup_space_bytes'))}（目标文件数 > 0 时执行前会再次用 `disk_usage` 实查备份盘可用空间）。")
        lines.append(f"- **状态确认令牌**：`{_cell(result.get('confirm_token'))}`")
        if result.get("scan_degraded"):
            lines.append("- **扫描不完整**  部分目录达到扫描上限或无法读取。请先检查原因，或缩小 `--groups` 范围后重新预览。")
        if result.get("total_files") == 0:
            lines.append("- **未发现可清理文件**  无需执行清理。预检通过且仍无可清理文件时，`apply` 返回 `noop`，不创建备份。")
        lines.append("")
        lines.append("## 二、下一步安全操作指引")
        lines.append("")
        lines.append("1. 确认上方列表与体积符合预期，并**手动退出游戏与官方启动器**。")
        lines.append("2. 选择一个**已存在、非链接、不在游戏安装目录/Steam `steamapps`/缓存根/Windows 目录及 `%LOCALAPPDATA%` 根内**的备份父目录（例如本机其它数据盘的专用备份目录）。")
        lines.append("3. 如决定清理，将下方占位符替换为本次预览的分组和备份目录，使用当前 `CLEAN-` 令牌。")
        lines.append("")
        lines.append("   ```text")
        selection = ("--targets " + ",".join(result["selected_targets"]) if result.get("selected_targets")
                     else '--groups "<与预览相同的分组>"')
        lines.append(f"   python -B .\\scripts\\clean_cache.py apply {selection} --backup-dir \"<已存在的备份父目录>\" --confirm-token \"{_cell(result.get('confirm_token'))}\"")
        lines.append("   ```")
        lines.append("")
        lines.append("4. `apply` 会重新检查路径、缓存状态、进程和空间。预检未通过时返回 `2`。备份文件通过双向 SHA-256 校验并写入清单后才会逐一复核、删除。备份失败时返回 `4`，保留源文件。")
        lines.append("5. 清理后如需回滚，使用 `manifest.json` 先执行不带令牌的 `rollback --manifest <路径>` 预览（得到 `RESTORE-` 令牌），确认后再携带 `--confirm-token` 执行纯增量恢复。")
        lines.append("")

    elif action == "apply":
        lines.append("## 一、执行结果总览")
        lines.append("")
        status = result.get("status")
        reason = result.get("reason") or result.get("summary_note") or ""
        lines.append(f"- **执行状态**：`{_cell(status)}`")
        if reason:
            lines.append(f"- **结果说明**：{_cell(reason)}")
        bsum = result.get("backup_summary") or {}
        if bsum:
            lines.append(f"- **备份阶段**：写入备份文件 {bsum.get('backed_up_files', 0)} 个（{_fmt_mb(bsum.get('backed_up_bytes'))}），双向 SHA-256 校验通过并写入 verified `manifest.json` 后才进入清理；后续回滚始终以 `manifest.json` 为唯一依据。")
        if result.get("error"):
            lines.append(f"- **中止原因**：{_cell(result.get('error'))}")
        lines.append("")
        if result.get("targets"):
            lines.append("## 二、目标当前状态（清理后/预览重扫）")
            lines.append("")
            lines.extend(_target_table(result.get("targets") or []))

        csum = result.get("clean_result")
        if csum:
            lines.append("## 三、清理执行明细")
            lines.append("")
            lines.append("| 指标 | 数值 |")
            lines.append("|---|---:|")
            lines.append(f"| 清单记录文件总数 | {_cell(csum.get('total_files_in_manifest'))} |")
            lines.append(f"| 本次已删除文件数 | **{csum.get('deleted_file_count', 0)}** |")
            lines.append(f"| 本次删除释放字节（按清单字节计） | **{_fmt_mb(csum.get('deleted_bytes'))}** |")
            lines.append(f"| 删除时已不存在（外部已删，跳过） | {csum.get('skipped_missing', 0)} |")
            lines.append(f"| 备份后被修改/异常保留未删（`skipped_modified`） | {csum.get('skipped_modified', 0)} |")
            lines.append(f"| 已移除空子目录（保留所选缓存根目录） | {csum.get('removed_empty_dirs', 0)} |")
            lines.append("")
            smi = csum.get("skipped_modified_items") or []
            if smi:
                lines.append("保留未删文件摘要（相对路径）：")
                for it in smi[:20]:
                    lines.append(f"- `{_cell(it.get('path'))}` — {_cell(it.get('reason'))}")
                lines.append("")
            rb = csum.get("rollback_result")
            if rb:
                lines.append("### 异常中止后的自动增量回滚结果")
                lines.append("")
                lines.append(f"- 回滚状态：`{_cell(rb.get('status'))}`；恢复文件数：**{_cell(rb.get('restored_count'))}**；未能恢复数：**{_cell(rb.get('failed_count'))}**；同名不同内容冲突未覆盖数：{_cell(rb.get('conflict_count'))}")
                lines.append("")

        if status in ("noop", "backup_failed", "process_recheck_failed"):
            return "\n".join(lines) + "\n"
        lines.append("## 四、如何回滚本次清理")
        lines.append("")
        lines.append("1. 先在终端 stderr 提示中找到真实的备份目录与 `manifest.json` 路径（本地路径仅本机使用）。")
        lines.append("2. 运行预览命令（退出码 0，零写入）：`clean_cache.py rollback --manifest \"<manifest.json 路径>\"`。")
        lines.append("3. 核对预览中的 `would_restore`、`conflict_count`、`unavailable_count`，确认游戏未运行后携带 `RESTORE-` 令牌执行：`clean_cache.py rollback --manifest \"<manifest.json 路径>\" --confirm-token \"<RESTORE-令牌>\"`。")
        lines.append("4. 回滚是**纯增量**操作：只补不存在的文件，已存在同哈希跳过，已存在不同哈希文件记为冲突**绝不覆盖**，也不删除任何文件。")
        lines.append("")

    else:  # rollback
        lines.append("## 一、回滚结果总览")
        lines.append("")
        lines.append(f"- **模式**：{_cell(result.get('mode'))}（{_cell(result.get('action_label'))}）")
        if result.get("restore_token"):
            lines.append(f"- **回滚确认令牌**：`{_cell(result.get('restore_token'))}`")
        lines.append(f"- **清单总文件数**：{result.get('total_files', 0)}")
        if result.get("mode") == "preview":
            lines.append(f"- 预计需恢复（当前缺失且备份校验通过）：**{result.get('would_restore', 0)}** 个")
            lines.append(f"- 已存在且 SHA-256 一致（跳过）：{result.get('already_ok', 0)} 个")
            lines.append(f"- 目标已存在不同内容文件（冲突，绝不覆盖）：{result.get('conflict_count', 0)} 个")
            lines.append(f"- 无法恢复（备份缺失/哈希不符或目标父链含链接）：{result.get('unavailable_count', 0)} 个")
            lines.append("")
            if result.get("can_execute"):
                lines.append(f"> 确认执行上述恢复请使用 `--confirm-token \"{_cell(result.get('restore_token'))}\"`。执行时会再次核对实时 `RESTORE-` 令牌与游戏未运行。")
            else:
                lines.append("> 未执行任何恢复写入。若当前有冲突或备份不可用项，请阅读下方明细；未通过校验的项不会写入。")
        else:
            lines.append(f"- **已恢复文件数**：**{result.get('restored_count', 0)}**（约 {_fmt_mb(result.get('restored_bytes'))}）")
            lines.append(f"- 已存在同哈希跳过（幂等保证）：{result.get('already_ok', 0)} 个")
            lines.append(f"- 冲突未覆盖数：{result.get('conflict_count', 0)} 个；**未能恢复失败数：{result.get('failed_count', 0)} 个**")
        lines.append("")
        details = result.get("item_details") or []
        if details:
            lines.append("### 状态非完全一致的文件摘要（前若干条，路径为相对路径）")
            lines.append("")
            lines.append("| 目标相对根 | 文件相对路径 | 分类动作 | 原因 |")
            lines.append("|---|---|---|---|")
            for it in details[:50]:
                if it.get("action") == "already_ok":
                    continue
                lines.append(f"| `{_cell(it.get('target_rel_posix'))}` | `{_cell(it.get('relpath'))}` | {_cell(it.get('action'))} | {_cell(it.get('reason'))} |")
            lines.append("")
        fails = result.get("failures") or []
        if fails:
            lines.append("### 未能恢复明细")
            lines.append("")
            for it in fails[:50]:
                lines.append(f"- `{_cell(it.get('path'))}` — {_cell(it.get('reason'))}")
            lines.append("")

    lines.append("## 安全机制与限制声明")
    lines.append("")
    lines.append("- **状态令牌**  `CLEAN-` 核对所选分组和扫描摘要，`RESTORE-` 核对清单和恢复计划。不匹配时返回 `2`，请重新预览。分享报告前移除令牌和个人信息。")
    lines.append("- **绝不修改游戏私有文件**：`PSOVersion.ini`、`PaperBin`、`.upipelinecache`、`pak` 等游戏私有文件不在本工具清理/恢复白名单内；Steam 的 `steamapps\\shadercache` 也仅作只读参考，从不纳入清理。")
    lines.append("- **时间戳说明**：回滚恢复不调用 `os.utime` 改写时间戳属性，恢复后文件修改时间为恢复时刻（内容按 SHA-256 保证一致）。")
    lines.append("- **清理效果**  重新编译着色器可能造成短暂卡顿。是否改善故障需要结合日志和同场景复测判断。")
    lines.append("")

    for _k, item in (links or {}).items():
        if isinstance(item, dict) and item.get("url") and _k in ("epic_pso_doc", "steam_verify_integrity", "ms_dxgi_error_doc", "nvidia_drivers_official", "amd_drivers_official", "intel_drivers_official"):
            u = str(item["url"])
            u_disp = f"`{_cell(u)}`" if u.lower().startswith("ms-settings:") else u
            lines.append(f"- {_cell(item.get('label', _k))}：{u_disp}")
    lines.append("")
    return "\n".join(lines)
