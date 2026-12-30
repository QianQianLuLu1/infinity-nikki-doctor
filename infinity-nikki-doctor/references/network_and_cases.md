# 网络排查、版本与个人记录

## 先确定现象

| 玩家遇到的情况 | 分支 | 先做的一步 |
|---|---|---|
| 游戏仍开着，登录失败 | `login_fail` | 核对错误码、国服或国际服、当时的维护公告。隐去账号和验证码 |
| 游玩中掉线或返回登录页 | `disconnect` | 记下时间和时区，确认其他应用是否也同时断网 |
| 延迟或 ping 升高 | `high_latency` | 对照同一场景的游戏内延迟、丢包率和帧率，分清网络和画面问题 |

已经退回桌面时先排查退出。读条不动、启动器下载停滞、窗口无响应和低帧率均有各自分支。蓝屏、意外重启、断电或严重硬件异常优先，暂停游戏测试和主动检查。

`--region cn` 表示国服，`--region global` 表示国际服，仅在玩家已确认时指定。`connection_scope` 接受 `game`、`all`、`unsure`，`network_env` 接受 `on`、`off`、`unsure`。无需提供网络名、地址、线路账号、密码、令牌或日志全文。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom disconnect --region global --incident-at "2026-12-25T20:31:00+08:00" --answer "connection_scope=game,network_env=off" --format json
```

优先使用玩家提供的游戏内读数。按 [性能诊断](performance.md) 对齐截图、文字、CSV 或 JSON 中的 `game_ping_ms`、`fps` 和 `packet_loss_pct`。只提供其中一项也可说明其范围，不补齐未知项。丢包率和帧率同时变化时分别核对网络与设备，不能仅凭相关性定位服务端、运营商或设备。无需发出新请求或修改网络设置。

网络分诊默认只查本机事件。`--crash-days` 控制从现在往前查询的天数，默认 7 天，允许 1–90 天。`--incident-at` 用于对齐故障时间，不会移动查询窗口。将示例时间替换为实际时间和时区。

脚本对 WLAN 8003 和 DNS 1014 事件各取最近最多 40 条，只统计故障前后各 10 分钟内的无线断开及对应官网解析超时。缺少可信时间时不关联，区服未知时不匹配域名。`events_available` 和 `incomplete` 提示读取限制。没有相关事件也可能发生过短时波动。有无线断开事件时，还需确认当时是否使用 Wi-Fi。

3.0 上线维护分别核对 [国服公告](https://infinitynikki.nuanpaper.com/news/1183) 与 [国际服公告](https://infinitynikki.infoldgames.com/zh-TW/news/156)，不跨区服套用。3.0 期间 [国服 12 月 16 日预告](https://infinitynikki.nuanpaper.com/news/1199) 和 [国际服 12 月 15 日预告](https://infinitynikki.infoldgames.com/en/news/673) 写法不同，换算到 UTC 都是 2026 年 12 月 16 日 02:00 至 03:00。只按玩家确认的区服和带时区的故障时间引用对应一条。[国服完成公告](https://infinitynikki.nuanpaper.com/news/1200) 只说明更新已结束，未写精确开服时间。计划维护不能直接证明当时的网络故障由停服导致。

## 单独批准的官网连接检查

1. 优先离线排查。有必要且宿主具备该能力时，用 `prepare_delivery(report, capabilities={"network_check": True})` 生成新方案，交付前展示域名、端口、一次连接、隐私影响和局限。不能随意替换域名或选择其他端口。
2. 国服只允许 `infinitynikki.nuanpaper.com`，国际服只允许 `infinitynikki.infoldgames.com`。DNS 服务商和目标站点可以看到正常连接元数据。解析和 TCP 连接各等候最多 4 秒，宿主调用设 12 秒上限。不发送 HTTP、账号、日志或诊断内容。
3. 仅在收到玩家本人单独的 `执行 A1` 或英文清单的 `Run A1` 后按 [授权流程](m4_actions.md) 调用 `approve_plan`、`start_next`。确认唯一运行项为 `network_check`，再调用 `network_delivery(report, plan, current_plan_id=scope["current_plan_id"])`。它返回本轮结果，不能再回填、重放或自动重试。没有联网能力、未确认区服或没有批准时保留离线建议。
4. 检查器仅以固定参数调用 `scripts/check_network.ps1`，校验全部解析结果，遇非公网地址则跳过。只连接第一个已核对地址的 TCP 443，不二次解析、不输出地址。结果仅保留区服、DNS 与 TCP 状态及成功连接的毫秒数。连接成功只代表该时刻官网可达，不能判断登录服务可用、游戏服务器异常、丢包率或游戏延迟。失败时记录失败阶段，不改 DNS、防火墙、代理、路由或加速器。

宿主按需查看公开公告与从玩家电脑发起主动连接是两个独立操作。两者均不外发玩家诊断内容。

## 官方资料与个人记录如何使用

诊断完成后才产生 `knowledge`。它不参与打分、硬件档位、修复授权或复测结论。两种语言的 HTML 和 Markdown 分栏展示。未匹配到资料时按原诊断继续。需要公开原文时由宿主遵循[资料核验规范](official_verification.md)检索。

| 字段 | 来源与适用范围 |
|---|---|
| `drivers` | `assets/driver_issues.json`。核对唯一独显、型号系列、版本、故障类型和触发条件。排除设备冲突、已有历史标记或已换驱动的故障。`conditional` 为待核对条件，`listed_fixed` 为该版列为已修复，`caution` 为兼容性提醒。厂商通用说明不能归为游戏特有缺陷 |
| `versions` | `assets/version_notes.json` 和 `assets/official_links.json`。匹配玩家版本或有效快照记录，以及对应症状、特定场景和交互条件。功能说明只提示核对入口，触发条件未确认时先询问。计划维护还要求相同区服和带时区的故障时间，含开始、不含结束。实际开服时间另查 |
| `personal` | 只读本轮指定的本机摘要。按分支、已知场景及已知主次版本筛选，跳过系统异常和未来记录，每份保留最近一条适用结果，相同内容去重。只列场景、版本、改动、时长、次数、是否同场景及结果 |
| `case_outcomes` | 仅在点选个人摘要后出现，按单项改动分别列出有效轮次、次数、分钟数、仍然复现及暂未复现轮次。没有合格样本时为空，不提供百分比 |
| `refresh` | 新游戏版本、驱动未收录或对应不明、文件缺失或超过 30 天未复核时给出提示。只核对与当前问题有关的官网全文，离线时说明局限。发布或页面日期不代表玩家安装日期 |

对照驱动版本时优先采用同一编号体系。NVIDIA 例如 `32.0.15.7602` 对应 `576.02`。AMD 仅使用已核实的商用版号和 Windows 驱动对应表。Intel 核对完整版本。矛盾或不能对应时保留未知。`reviewed_on` 为资料维护日期，`published_at` 为来源页面日期。`AMD_2421` 采用页面元数据日期，不能作为该驱动的上市日期。

## 个人摘要与连续复测

`--case-summary` 始终只使用本次指定的文件。不要从[本机健康档案](health_history.md)自动补选个人案例。更新体检只对照版本、硬件、驱动、画质、公告和可比的个人表现，不提高诊断置信度。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario world --game-version 3.0 --case-summary "D:\Docs\case1.json" --case-summary "D:\Docs\case2.json" --format html --output "D:\Docs\cases.html"
```

只接受玩家主动选择的 1 至 8 份不同的 `diagnosis_summary.v1`、`diagnosis_summary.v2` 或 `diagnosis_summary.v3`，每份至多 32 KiB。拒绝完整报告、未知字段、链接和不合规路径。不能与 `--no-redact`、`--no-triage` 或 `--quality-goal` 合用。不会扫描目录、创建资料库或带入下一份摘要。导出报告会包含展示的个人记录，分享前需核对。本轮与上次对比时用 `--compare-with`。只比较两份已有摘要时用 `--compare-summaries OLD NEW`，不重新采集。历史记录均不携带权限。

个人复测统计要求问题分支一致、已知场景一致、玩家确认同场景、游戏版本字符串完全一致。必须有开始时间、覆盖完整时长的诊断时间、正数次数和明确结果，并早于本次报告。相同开始时间的重复记录只计一次，有冲突的整轮排除。排除系统异常、未知或同时多项改动、恢复操作及结果尚未核实的修复。普通回顾可以包含不可比记录，保留其条件和局限。只有这些点选的样本，不能推算总体修复率，也不影响优先级和授权。

维护驱动和游戏版本资料时，核对官方全文、原文地址、发布日期、适用版本及触发条件，记录核验日期并复核双语摘要。资料随包维护，运行时不下载或覆盖。
