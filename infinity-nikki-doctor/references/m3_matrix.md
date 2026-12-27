# M3 真机能力矩阵

`scripts/matrix_run.py` 用一次诊断结果汇总 17 项检查，适合比较不同机器上的采集条件和渲染能力。矩阵只覆盖指定项目，不能用来证明游戏稳定或某种修复有效。

## 运行方式

在包含 `SKILL.md` 的目录中运行。矩阵默认请求 3 秒短时采样，`--deep-seconds` 可指定 1–15 秒。宿主代为采样时先说明范围并取得授权，只需静态检查或未授权采样时使用 `--no-deep`。

```powershell
# 跳过短时采样，在终端显示 Markdown
python -X utf8 -B scripts/matrix_run.py --no-deep

# 使用默认短时采样，指定游戏根目录和事件日志查询天数
python -X utf8 -B scripts/matrix_run.py --game-path "D:\Games\InfinityNikki" --crash-days 30

# 在终端输出 JSON
python -X utf8 -B scripts/matrix_run.py --no-deep --json

# 将 Markdown 另存到已存在的交付目录
python -X utf8 -B scripts/matrix_run.py --no-deep --output "D:\Docs\nikki_matrix.md"
```

将示例路径替换为实际位置。`--crash-days` 的范围是 1–90 天，默认 7 天。`--output` 会保留终端输出，默认拒绝覆盖同名文件，显式指定 `--force` 才允许覆盖。矩阵入口始终按 Markdown 校验导出路径，即使指定 `--json` 也要求 `.md` 后缀。需要 JSON 时建议直接使用标准输出。`--lang` 传给诊断和渲染检查，矩阵表头仍为中文。

矩阵在当前 Python 进程内调用诊断流程。底层采集可启动系统自带的 Windows PowerShell 查询 CIM 和事件日志。脚本不联网，不修改游戏或系统设置。HTML 检查在内存中渲染，不会额外导出 HTML。

## 如何读结果

每行的 `status` 是检查状态，`grade` 是矩阵归类。`evidence` 指向用于判定的字段或函数，`note` 补充数量、状态等信息。

| `grade` | 对应的 `status` | 复核要点 |
|---|---|---|
| `ok` | `ok`、`found`、`classified`、`installed` | 检查满足该行判定条件。查看具体条目数量，例如转储解析探针正常时也可能是 `parsed=0`。 |
| `degraded` | `not_found`、`partial`、`unavailable`、`insufficient_evidence`、`skipped`、`not_installed`、`unknown` | 区分未启用、无样本、权限不足、组件缺失和部分读取。需要该项时再检查原因。 |
| `fail` | 其他状态，如 `error`、`timeout`、`fail` | 按 `evidence` 和探针信息定位查询、解析或渲染异常。 |

`summary.coverage_pct` 为 `ok` 行数占总行数的百分比，保留一位小数。跳过采样也会影响比例。跨设备比较时记录是否启用采样、系统版本、显卡与驱动、权限、是否安装游戏及有无真实崩溃样本。

## 人工复核记录

| 机型或场景 | 系统版本 | GPU 与驱动 | 检查选项 | 正常项 / 总项 | 受限原因与未验证项 |
|---|---|---|---|---|---|
| 当前实测环境 | 据实填写 | 据实填写 | 采样与时间窗 | 据实填写 | 记录缺失证据和影响 |

可分别核对独显台式机、双显卡笔记本、纯核显或虚拟屏、无 WER 读取权限、未安装游戏等场景。没有真实崩溃记录时，注明哪些解析与归因分支尚未在实机验证。分享前检查机器信息、盘符及错误输出，避免暴露本地路径。
