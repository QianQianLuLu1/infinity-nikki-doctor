# 网络排查、版本与案例

## 先确定现象

| 玩家遇到的情况 | 分支 | 先做的一步 |
|---|---|---|
| 游戏仍开着，登录失败 | `login_fail` | 核对错误码、国服或国际服、当时的维护公告。隐去账号和验证码 |
| 游玩中掉线或返回登录页 | `disconnect` | 记下时间和时区，确认其他应用是否也同时断网 |
| 延迟或 ping 升高 | `high_latency` | 对照同一场景的游戏内延迟和帧率，分清网络和画面问题 |

已经退回桌面时先排查退出。读条不动、启动器下载停滞、窗口无响应和低帧率均有各自分支。蓝屏、意外重启、断电或严重硬件异常优先，暂停游戏测试和主动检查。

`--region cn` 表示国服，`--region global` 表示国际服，仅在玩家已确认时指定。`connection_scope` 接受 `game`、`all`、`unsure`，`network_env` 接受 `on`、`off`、`unsure`。无需提供网络名、地址、线路账号、密码、令牌或日志全文。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom disconnect --region global --incident-at "2026-12-25T20:31:00+08:00" --answer "connection_scope=game,network_env=off" --format json
```

普通诊断在本机检查已有记录。只统计故障前后各 10 分钟内的 WLAN 8003 事件及对应官网 DNS 1014 超时，每类最多检查最近 40 条。缺少可信时间时不关联，区服未知时不匹配域名。`events_available` 和 `incomplete` 提示读取限制。没有相关事件也可能发生过短时波动。有无线断开事件时，还需确认当时是否使用 Wi-Fi。

## 单独批准的官网连接检查

1. 优先离线排查。有必要且宿主具备该能力时，用 `prepare_delivery(report, capabilities={"network_check": True})` 生成新方案，交付前展示域名、端口、一次连接、隐私影响和局限。不能随意替换域名或选择其他端口。
2. 国服只允许 `infinitynikki.nuanpaper.com`，国际服只允许 `infinitynikki.infoldgames.com`。DNS 服务商和目标站点可以看到正常连接元数据。解析和 TCP 连接各等候最多 4 秒，宿主调用设 12 秒上限。不发送 HTTP、账号、日志或诊断内容。
3. 仅在收到玩家本人单独的 `执行 A1` 或英文清单的 `Run A1` 后按 [授权流程](m4_actions.md) 调用 `approve_plan`、`start_next`。确认唯一运行项为 `network_check`，再调用 `network_delivery(report, plan, current_plan_id=scope["current_plan_id"])`。它返回本轮结果，不能再回填、重放或自动重试。没有联网能力、未确认区服或没有批准时保留离线建议。
4. 检查器仅以固定参数调用 `scripts/check_network.ps1`，校验全部解析结果，遇非公网地址则跳过。只连接第一个已核对地址的 TCP 443，不二次解析、不输出地址。结果仅保留区服、DNS 与 TCP 状态及成功连接的毫秒数。连接成功只代表该时刻官网可达，不能判断登录服务可用、游戏服务器异常、丢包率或游戏延迟。失败时记录失败阶段，不改 DNS、防火墙、代理、路由或加速器。

宿主按需查看公开公告与从玩家电脑发起主动连接是两个独立操作。两者均不外发玩家诊断内容。

## 资料与案例如何使用

诊断完成后才产生 `knowledge`。它不参与打分、硬件档位、修复授权或复测结论。两种语言的 HTML 和 Markdown 分栏展示。未匹配到资料时按原诊断继续。需要公开原文时由宿主遵循[资料核验规范](official_verification.md)检索。

| 字段 | 来源与适用范围 |
|---|---|
| `drivers` | `assets/driver_issues.json`。核对唯一独显、型号系列、版本、故障类型和触发条件。排除设备冲突、已有历史标记或已换驱动的故障。`conditional` 为待核对条件，`listed_fixed` 为该版列为已修复，`caution` 为兼容性提醒。厂商通用说明不能归为游戏特有缺陷 |
| `versions` | `assets/version_notes.json` 和 `assets/official_links.json`。匹配玩家版本或有效快照记录，以及对应症状、特定场景。计划维护还要求相同区服和带时区的故障时间，含开始、不含结束。实际开服时间另查 |
| `public` | `assets/public_cases.json`。由维护者阅读公开原帖后概述，记录来源、页面日期、核验日期、已知版本、场景和结局。混合反馈、复现与未确认结果分开，不用单帖计算成功率或认定高频。版本未知时标明局限 |
| `personal` | 只读本轮指定的本机摘要。按分支、已知场景及已知主次版本筛选，跳过系统异常和未来记录，每份保留最近一条适用结果，相同内容去重。只列场景、版本、改动、时长、次数、是否同场景及结果 |
| `refresh` | 新游戏版本、驱动未收录或对应不明、文件缺失或超过 30 天未复核时给出提示。只核对与当前问题有关的官网全文，离线时说明局限。发布或页面日期不代表玩家安装日期 |

对照驱动版本时优先采用同一编号体系。NVIDIA 例如 `32.0.15.7602` 对应 `576.02`。AMD 仅使用已核实的商用版号和 Windows 驱动对应表。Intel 核对完整版本。矛盾或不能对应时保留未知。`reviewed_on` 为资料维护日期，`published_at` 为来源页面日期。`AMD_2421` 采用页面元数据日期，不能作为该驱动的上市日期。

## 个人摘要与连续复测

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario world --game-version 3.0 --case-summary "D:\Docs\case1.json" --case-summary "D:\Docs\case2.json" --format html --output "D:\Docs\cases.html"
```

只接受玩家主动选择的 1 至 8 份不同的 `diagnosis_summary.v1` 或 `diagnosis_summary.v2`，每份至多 32 KiB。拒绝完整报告、未知字段、链接和不合规路径。不能与 `--no-redact`、`--no-triage` 或 `--quality-goal` 合用。不会扫描目录、创建资料库、加入内置公开案例或带入下一份摘要。导出报告会包含展示的个人案例，分享前需核对。玩家明确要求按时间连续比较时才用 `--compare-with`。历史记录均不携带权限。

维护者新增公开条目时阅读完整原文，去掉用户名和个人信息，记录可回溯的原文地址和日期，核对双语摘要及反例。不可将测试样例、玩家摘要、搜索摘要或未证实的修复办法收入公开事实库。资料随包维护，运行时不下载或覆盖。
