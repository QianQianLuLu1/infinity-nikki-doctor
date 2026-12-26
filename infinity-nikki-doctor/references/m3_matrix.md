# M3 真机能力矩阵（执行与解读）

M3 的 8 项新能力依赖本机的注册表布局、WER 策略、是否产生过转储、显卡栈等条件，**单机通过不等于通用可用**。本文件给出：矩阵生成方式、状态判定标准、填写模板及实测局限。

## 一、怎么生成

```powershell
# 默认带 3 秒深挖采样，输出 Markdown 到 stdout
python -B scripts/matrix_run.py

# 更快（跳过 --deep），或指定游戏路径/时间窗
python -B scripts/matrix_run.py --no-deep --game-path "D:\Games\InfinityNikki" --crash-days 30

# 机器可读；或导出到文件（父目录须已存在，默认不覆盖已有文件）
python -B scripts/matrix_run.py --json
python -B scripts/matrix_run.py --output "D:\Docs\nikki_matrix.md"
```

脚本只跑**同一条只读诊断流水线**，不新增采集、不起子进程、不联网；`--output` 走与主 CLI 相同的后缀与隐私校验。

## 二、状态判定标准

| 状态 | 判定 | 处理 |
|---|---|---|
| `ok` | 该能力取到有效数据（`ok`/`found`/`classified`/`installed`） | 无需处理 |
| `degraded` | 本机无对应证据：`not_found`、`partial`、`skipped`、`unavailable`、`insufficient_evidence` | **不算缺陷**。例如未崩溃过就没有 `.dmp`；未加 `--deep` 就是 `skipped` |
| `fail` | 渲染或模块抛异常（如 HTML 渲染失败） | 需排查，附 `evidence` 字段定位 |

`coverage_pct` 只统计 `ok` 项占比，用于跨机对比"这台机器的证据丰富度"，不是质量分。

## 三、按机型复核

| 机型 / 场景 | 系统版本 | GPU / 驱动 | 覆盖 | 关键差异项 | 结论 |
|---|---|---|---|---|---|
| 当前实测环境 | 据实填写 | 据实填写 | 有效项 / 总项 | 缺失项及原因 | 覆盖范围与未验证项 |

区分有崩溃史的独显台式机、双显卡笔记本、纯核显或虚拟屏、无 WER 权限、未安装游戏等场景。检查混合显卡选择、虚拟屏排除和权限降级。没有相应机器就标未实测。仅在用户要求导出时将脱敏结果交付到 Skill 外，勿外发 stderr 路径。

单机环境检查只能验证该设备上的采集能力。缺少真实崩溃样本时，需将转储解析和六维归因标为未完成实机验证。
