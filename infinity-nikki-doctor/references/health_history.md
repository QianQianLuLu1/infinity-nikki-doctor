# 本机健康档案、更新体检与修复提醒

## 先确认玩家意图

健康档案默认关闭。玩家想回顾某一次诊断时，可以只使用本轮对话或一份指定的摘要。只有主动开启长期记录，才在每次使用后自动保存符合条件的本机脱敏摘要。开启前说明内容、位置、保留时间和退出方式。离线向导的复制文字只表达需求，不能代替本人确认。

- **开启**　取得玩家明确选择后调用 `enable`。只从此刻开始，不搜索旧文件、不补录历史。已暂停时用 `resume`。
- **暂停**　调用 `pause` 后停止追加、自动对照和提醒，保留期限内的记录仍可主动查看。
- **本次跳过**　命令加 `--no-history`，修复会话传 `use_history=False`。本轮不要调用档案读取、关联或写入函数。之后维持原开关。
- **查看**　`status` 返回开关与条数，`show` 按时间列出记录。可指定近 1–366 天。只在玩家要求时导出新文件。分享前核对时间、场景、设备和版本。
- **清除**　先调用 `clear()`，向玩家显示本机健康档案的条数、范围、清除后仍保留的开关状态。明确确认后把同次预览的 `confirm_token` 传给 `clear(confirmation=...)`。发生变化就重新预览。令牌留在本机。只清除档案和提醒，独立报告、手动摘要、命名画质方案和恢复备份均保留。若要停止后续保存，先暂停再预览清除。

### PowerShell 入口

在 Skill 目录按需选择一行。不要将管理命令连在一起自动执行。

```powershell
python -X utf8 -B scripts/health_history.py status
python -X utf8 -B scripts/health_history.py enable
python -X utf8 -B scripts/health_history.py show --days 30 --format html --output "$HOME\nikki-health.html"
python -X utf8 -B scripts/health_history.py pause
python -X utf8 -B scripts/health_history.py resume
python -X utf8 -B scripts/health_history.py clear
python -X utf8 -B scripts/health_history.py clear --confirm "<本次预览令牌>"
```

管理命令默认返回 JSON。查看支持 `--lang zh-CN|en` 和 `--format json|html|markdown`。只有 HTML 和 Markdown 可用 `--output` 新建文件。成功退出 0，参数、存储或确认范围错误退出 2。

## 数据范围

位置为 `%LOCALAPPDATA%\NikkiDoctor\HealthHistory\history.json`。按 UTC 记录时间滚动保留 12 个自然月，访问时处理到期记录。无后台常驻、系统通知或上传。文件是本地明文 JSON，能访问此用户目录的人也可能读到。上限 16 MiB，存储异常时先说明本次无法确认保存，保留原文件，不能为了继续而自动清空。

仅记录实际交付的脱敏结果。记录类型为诊断、复测反馈、画质建议、画质实测、更新体检及已结束的单项修复。只保留白名单内的时间、场景、版本、设备与驱动、症状分类、信号代码、可读设置、必要统计读数、结果与提醒状态。排除原始日志、用户自由文本、逐点曲线、截图、路径、恢复编号、操作清单、审批、令牌和嵌套历史。建议不算已修改，未测量不补零。故障时间相同的闪退只计一次，统计仅代表档案内有时间依据的记录。

只查看既有摘要或命名方案、仅列出故障候选、未脱敏调试、关闭分诊、预览修复、HTML 页面交互和单独缓存操作均不生成新的诊断记录。档案不授予任何权限，不自动作为个人案例样本或支持工单材料。

## 宿主交付边界

`scripts/run_diagnosis.py` 的命令行入口已处理自动关联和交付成功后的保存。`RepairSession` 在结束后处理自身的存档。二者都无需重复写入。调用纯 Python 接口时，只在最终结果可交付后处理一次。若玩家要求跳过，整段略过。

```python
from scripts import health_history
from scripts.update_check import review_delivery

# final_report 是已脱敏的最终对象。仅为常规诊断或独立画质建议关联体检和提醒。
final_report = review_delivery(final_report, health_history.active_entries())
# 交付给玩家后，在本轮结束时调用一次。返回非空文字时向玩家说明。
notice = health_history.save_completed(final_report)
```

玩家要用某条档案继续复测时，展示时间、版本、场景供选择。将选定的诊断或复测条目传给 `health_history.summary_from_entry(entry)`，用返回值调用 `retest_from_summary`。只选当轮，不把其他历史拼成同一次问题。无符合条件的基线时只整理玩家的反馈。系统异常优先暂停复测。

## 游戏更新体检

玩家明确说已更新、想查更新后的变化时，直接做轻量只读体检。游戏版本和区服可以留空。只使用玩家或启动器已确认的安装版本，不能从公告、驱动、文件时间或 Skill 版本猜测。

```powershell
python -X utf8 -B scripts/run_diagnosis.py --update-check --game-version 3.0 --region cn --format json
python -X utf8 -B scripts/run_diagnosis.py --update-check --game-version 3.0 --compare-with "$HOME\nikki-before.json" --format html --output "$HOME\nikki-update.html"
```

独立体检只读取必要的硬件信息、允许的画面设置和选定资料。可传 `--game-path`、`--vram-mb`、`--official-snapshot`。指定一份旧摘要时只用它作对照，旧摘要没有画质原值时保留未知。无须开启档案。已开启档案且允许本次使用时，下次常规诊断或画质咨询发现明确版本差异，也会在原报告中附加一次体检。首次记录、未知版本、仅精度差异（如 3.0 与 3.0.1）、已暂停、未选故障和严重系统异常均不自动触发。无后台轮询。

核对游戏版本、硬件、驱动、画质选项、官方公告和历史表现。逐项标为正常、需要关注、发现异常或暂未核实。对照可用的同区服同版本公告全文及近期核对的官方配置表，保留来源与日期。按 [官方资料核验](official_verification.md) 处理过期、离线或仅有摘要的情况。驱动通告须满足厂商、型号和版本条件。历史对比要求同设备、同驱动、同场景及可比口径。差异不代表更新导致故障，体检不触发修复、扫描日志、启动采样或改变原清单。

## 下次使用的跟进

仅在档案开启时关联待跟进操作。以操作名称和时间让玩家选中一条，宿主使用该条 `reminder.id`。这个编号只标识提醒，不能用来恢复设置。重启待核验和结果未核实的操作先复核实际状态，不能建议直接复测或重新执行。

用 `health_history.respond(key, reply)` 或 `python -X utf8 -B scripts/health_history.py respond <提醒编号> <选择>`。选择 `defer` 延后 7 天，`dismiss` 关闭该条，已核验的操作还可用 `done` 记录已复测但结果未说明，或 `recurred` 记录本人反馈仍复现。反馈不改变客观核验结果，也不提供执行权限。记录完整复测仍按 [玩家指引](player_guidance.md) 走。恢复原设置须按 [单项修复](windows_repairs.md) 重新预览确认。
