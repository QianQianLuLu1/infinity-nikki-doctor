"""Symptom branches and hypotheses for the adaptive triage (M4/T1).

Design intent: v0.3.0 ran one fixed pipeline no matter what the user reported. This table
lets the planner pick *which branch* a report belongs to, *which evidence is worth
collecting* for that branch, and *which hypotheses* are even in play — so a "启动就崩"
report no longer pays for GPU-timeout instrumentation, and a "玩一会儿崩" report does not
pretend a missing-VC++ hypothesis is relevant.

Pure data + pure lookups. No I/O, no subprocess.
"""

from __future__ import annotations

from typing import Any

# Evidence flags are produced by `planner.build_evidence_flags(snapshot)` from an
# already-collected snapshot; branches only declare which flags they care about.
BRANCHES: dict[str, dict[str, Any]] = {
    "launch_fail": {
        "label": "启动即失败 / 黑屏白屏",
        "keywords": ["启动", "打不开", "进不去", "黑屏", "白屏", "0xc000007b", "闪一下就退", "点开始",
                     "打开游戏", "一打开", "一进游戏", "登录就", "登录时", "初始化失败", "launch crash"],
        "skip_probes": ["deep_sampling", "dump_structure_parse"],
        "questions": [
            {
                "key": "screen_state",
                "text": "点开始后是整块黑屏/白屏，还是直接退回桌面没有任何画面？",
                "options": {
                    "black": {"label": "黑屏或白屏", "branch": None},
                    "desktop": {"label": "直接退回桌面", "branch": "launch_fail"},
                },
            },
            {
                "key": "error_popup",
                "text": "有没有弹出报错框（例如缺少 DLL、0xc000007b、驱动相关提示）？",
                "options": {
                    "dll": {"label": "提示缺少 DLL 或 0xc000007b", "branch": None},
                    "driver": {"label": "提示显卡驱动相关", "branch": None},
                    "none": {"label": "没有报错框", "branch": None},
                },
            },
        ],
        "hypotheses": [
            {
                "id": "missing_runtime",
                "label": "运行库/系统组件缺失（VC++、.NET、DirectX DLL）",
                "prior": 34,
                "cost": "low",
                "evidence": ["missing_runtime"],
            },
            {
                "id": "engine_driver_blacklist",
                "label": "引擎内置驱动黑名单提示（驱动版本与 D3D12 不匹配）",
                "prior": 30,
                "cost": "low",
                "evidence": ["driver_blacklist"],
            },
            {
                "id": "user_engine_ini_conflict",
                "label": "核对 Engine.ini 自定义设置的生效时间",
                "prior": 22,
                "cost": "low",
                "evidence": ["engine_ini"],
            },
            {
                "id": "background_gpu_contention",
                "label": "核对启动时的后台显卡占用",
                "prior": 18,
                "cost": "medium",
                "evidence": ["bg_gpu"],
            },
            {
                "id": "adapter_selection",
                "label": "显卡识别或渲染设备选择需核对",
                "prior": 20,
                "cost": "medium",
                "evidence": ["integrated_only", "wrong_adapter"],
            },
        ],
    },
    "update_fail": {
        "label": "更新/下载失败或卡在校验",
        "keywords": ["更新失败", "无法更新", "更新卡", "更新时", "更新中", "下载", "校验", "检查下载数据", "download failed", "update failed", "装不上"],
        "skip_probes": ["dump_structure_parse", "crash_events_query", "event_log_parse"],
        "questions": [
            {
                "key": "stage",
                "text": "卡在哪一步：还在下载、检查下载数据、还是已经装完但打不开？",
                "options": {
                    "download": {"label": "下载阶段", "branch": "update_fail"},
                    "verify": {"label": "检查下载数据/校验阶段", "branch": "update_fail"},
                    "after": {"label": "装完了打不开", "branch": "launch_fail"},
                },
            },
            {
                "key": "network_env",
                "text": "当前是否开着加速器、VPN 或代理？",
                "options": {
                    "on": {"label": "开着", "branch": None},
                    "off": {"label": "没开", "branch": None},
                },
            },
        ],
        "hypotheses": [
            {
                "id": "network_or_cdn",
                "label": "网络/CDN 或 DNS 导致资源下载校验失败",
                "prior": 38,
                "cost": "low",
                "evidence": ["download_failure"],
            },
            {
                "id": "insufficient_disk",
                "label": "磁盘空间不足导致解包/校验中断",
                "prior": 30,
                "cost": "low",
                "evidence": ["low_disk"],
            },
            {
                "id": "client_corruption",
                "label": "客户端文件损坏（需官方修复工具校验）",
                "prior": 28,
                "cost": "medium",
                "evidence": ["client_repair_needed"],
            },
        ],
    },
    "crash_in_play": {
        "label": "游玩中崩溃",
        "keywords": ["玩一会", "玩着", "突然闪退", "中途", "跑图", "游玩中", "游戏中", "游玩时", "随机闪退", "更新后闪退", "更新后崩溃"],
        "skip_probes": [],
        "questions": [
            {
                "key": "timing",
                "text": "大概玩多久会崩：几分钟内、十几分钟，还是每次位置不同？",
                "options": {
                    "minutes": {"label": "几分钟内", "branch": None},
                    "tens": {"label": "十几分钟以上", "branch": None},
                    "random": {"label": "位置和时间都不固定", "branch": None},
                },
            }
        ],
        "hypotheses": [
            {
                "id": "vram_over_budget",
                "label": "显存用量可能超出预算",
                "prior": 36,
                "cost": "low",
                "evidence": ["vram_over"],
            },
            {
                "id": "gpu_timeout",
                "label": "显卡驱动超时/设备移除",
                "prior": 32,
                "cost": "medium",
                "evidence": ["gpu_signature", "tdr_4101"],
            },
            {
                "id": "background_gpu_contention",
                "label": "后台程序可能占用较多显卡资源",
                "prior": 24,
                "cost": "medium",
                "evidence": ["bg_gpu"],
            },
            {
                "id": "system_memory_pressure",
                "label": "系统内存/页面文件压力过大",
                "prior": 20,
                "cost": "low",
                "evidence": ["pagefile_disabled", "memory_pressure"],
            },
        ],
    },
    "crash_rt": {
        "label": "开光追或高画质时崩溃",
        "keywords": ["光追", "光线追踪", "ray tracing", "raytracing", "高画质", "极致画质", "开满"],
        "skip_probes": [],
        "questions": [
            {
                "key": "rt_toggle",
                "text": "关掉光线追踪后还会崩吗？",
                "options": {
                    "fixed": {"label": "关了就不崩", "branch": "crash_rt"},
                    "still": {"label": "关了照样崩", "branch": "crash_rt"},
                    "untested": {"label": "还没试过", "branch": "crash_rt"},
                },
            }
        ],
        "hypotheses": [
            {
                "id": "raytracing_path",
                "label": "闪退可能与光追渲染路径有关",
                "prior": 40,
                "cost": "low",
                "evidence": ["rt_signature"],
            },
            {
                "id": "vram_over_budget",
                "label": "高画质下显存超出预算",
                "prior": 34,
                "cost": "low",
                "evidence": ["vram_over"],
            },
            {
                "id": "gpu_timeout",
                "label": "显卡驱动超时",
                "prior": 26,
                "cost": "medium",
                "evidence": ["gpu_signature", "tdr_4101"],
            },
        ],
    },
    "crash_scene": {
        "label": "特定场景/过场崩溃",
        "keywords": ["特定场景", "特定地图", "某个地图", "某个场景", "同一位置", "固定地点", "过场", "传送", "进图", "切图", "剧情", "区域", "关卡"],
        "skip_probes": [],
        "questions": [
            {
                "key": "reproducible",
                "text": "每次到同一个位置都崩，还是只是偶尔？",
                "options": {
                    "always": {"label": "固定位置必崩", "branch": None},
                    "sometimes": {"label": "偶尔", "branch": None},
                },
            }
        ],
        "hypotheses": [
            {
                "id": "scene_or_version_issue",
                "label": "场景或交互相关异常（需核对版本及公告）",
                "prior": 38,
                "cost": "low",
                "evidence": ["scene_sig"],
            },
            {
                "id": "resource_pack_incomplete",
                "label": "区域资源包未下载完整（3.0 资源管理）",
                "prior": 26,
                "cost": "medium",
                "evidence": ["download_failure"],
            },
            {
                "id": "cache_corruption",
                "label": "着色器编译或图形管线创建异常",
                "prior": 24,
                "cost": "medium",
                "evidence": ["cache_signature"],
            },
        ],
    },
    "crash_on_exit": {
        "label": "退出游戏时弹窗/崩溃",
        "keywords": ["退出游戏时", "退出时", "退出后", "关游戏", "关闭游戏", "退出游戏就", "退出游戏弹", "退游戏时", "on exit"],
        "skip_probes": ["deep_sampling"],
        "questions": [
            {
                "key": "ini_history",
                "text": "首次出现问题前，是否调整过游戏的图像设置或配置文件？",
                "options": {
                    "yes": {"label": "调整过", "branch": None},
                    "no": {"label": "没调整过", "branch": None},
                    "unknown": {"label": "记不清", "branch": None},
                },
            }
        ],
        "hypotheses": [
            {
                "id": "user_engine_ini_conflict",
                "label": "核对 Engine.ini 自定义设置的生效时间",
                "prior": 40,
                "cost": "low",
                "evidence": ["engine_ini"],
            },
            {
                "id": "system_file_damage",
                "label": "系统组件缺失或异常，需进一步核对",
                "prior": 22,
                "cost": "medium",
                "evidence": ["system_dll_missing"],
            },
            {
                "id": "gpu_driver_too_old",
                "label": "驱动版本与当前版本不匹配",
                "prior": 20,
                "cost": "medium",
                "evidence": ["driver_blacklist"],
            },
        ],
    },
    "app_hang": {
        "label": "游戏卡死或无响应",
        "keywords": ["卡死", "无响应", "未响应", "不响应", "画面卡住", "画面冻结", "卡住了", "卡住不动", "没反应", "冻住", "apphang", "not responding", "frozen", "freezes"],
        "skip_probes": [],
        "questions": [
            {"key": "hang_outcome", "text": "卡住以后，游戏自己恢复了、一直没反应，还是退回了桌面？",
             "options": {
                 "recovered": {"label": "过一会儿可以继续玩", "branch": "app_hang"},
                 "stuck": {"label": "一直无响应，需要手动关闭", "branch": "app_hang"},
                 "exit": {"label": "自动退回桌面", "branch": "crash_in_play"},
                 "black": {"label": "屏幕变黑后恢复", "branch": "gpu_timeout"},
             }},
            {"key": "stall_duration", "text": "画面大约停了多久？",
             "options": {"short": {"label": "不到一分钟"}, "long": {"label": "一分钟以上"}, "unknown": {"label": "不确定"}}},
        ],
        "hypotheses": [
            {"id": "app_hang", "label": "游戏未及时响应 Windows", "prior": 34, "cost": "low", "evidence": ["app_hang"]},
            {"id": "system_memory_pressure", "label": "系统可用内存紧张", "prior": 24, "cost": "low", "evidence": ["memory_pressure"]},
            {"id": "background_gpu_contention", "label": "核对出错时的后台显卡占用", "prior": 18, "cost": "low", "evidence": ["bg_gpu"]},
            {"id": "gpu_timeout", "label": "显示驱动超时", "prior": 15, "cost": "medium", "evidence": ["tdr_4101", "gpu_signature"]},
        ],
    },
    "loading_stall": {
        "label": "加载进度停滞",
        "keywords": ["卡加载", "加载卡住", "加载界面", "卡读条", "loading stuck", "stuck loading"],
        "skip_probes": [],
        "questions": [
            {"key": "loading_stage", "text": "停在启动器下载或校验、游戏登录界面，还是进入地图时？",
             "options": {"launcher": {"label": "启动器下载或校验", "branch": "update_fail"},
                         "login": {"label": "登录或进入游戏时", "branch": "loading_stall"},
                         "scene": {"label": "进入地图或传送时", "branch": "loading_stall"}}},
            {"key": "loading_progress", "text": "等了一段时间后，进度条或画面有变化吗？",
             "options": {"moving": {"label": "缓慢前进"}, "stuck": {"label": "一直不动"},
                         "unresponsive": {"label": "Windows 提示未响应", "branch": "app_hang"},
                         "exit": {"label": "退回桌面", "branch": "crash_in_play"}}},
            {"key": "stall_duration", "text": "加载大约停了多久？",
             "options": {"short": {"label": "不到一分钟"}, "long": {"label": "一分钟以上"}, "unknown": {"label": "不确定"}}},
        ],
        "hypotheses": [
            {"id": "resource_pack_incomplete", "label": "场景资源下载未完成", "prior": 30, "cost": "low", "evidence": ["download_failure"]},
            {"id": "client_corruption", "label": "资源文件读取或校验失败", "prior": 25, "cost": "low", "evidence": ["client_repair_needed"]},
            {"id": "app_hang", "label": "加载时程序无响应", "prior": 20, "cost": "low", "evidence": ["app_hang"]},
            {"id": "insufficient_disk", "label": "安装盘可用空间不足", "prior": 16, "cost": "low", "evidence": ["low_disk"]},
        ],
    },
    "gpu_timeout": {
        "label": "黑屏后恢复或显卡驱动超时",
        "keywords": [ "黑一下", "黑屏恢复", "黑屏后恢复", "花屏", "驱动停止响应", "掉驱动", "TDR", "device removed", "dxgi_error_device", "gpu crashed", "设备已移除", "设备丢失", "0x887a0005", "0x887a0006", "0x887a0007"],
        "skip_probes": [],
        "questions": [
            {
                "key": "overclock",
                "text": "最近有没有超频、降压，或打开内存的 XMP、EXPO？",
                "options": {
                    "yes": {"label": "有调过", "branch": None},
                    "no": {"label": "全默认", "branch": None},
                },
            }
        ],
        "hypotheses": [
            {
                "id": "gpu_timeout",
                "label": "显卡驱动超时（TDR）/设备移除",
                "prior": 40,
                "cost": "low",
                "evidence": ["tdr_4101", "gpu_signature"],
            },
            {
                "id": "hardware_instability",
                "label": "硬件稳定性问题（供电/散热/PCIe 链路告警）",
                "prior": 26,
                "cost": "medium",
                "evidence": ["whea"],
            },
            {
                "id": "background_gpu_contention",
                "label": "其他 3D 应用并发提交命令",
                "prior": 22,
                "cost": "medium",
                "evidence": ["bg_gpu"],
            },
        ],
    },
    "performance": {
        "label": "掉帧与间歇性卡顿",
        "keywords": ["掉帧", "卡顿", "帧时间", "低帧率", "stutter", "low fps"],
        "skip_probes": ["dump_structure_parse"],
        "questions": [
            {"key": "performance_pattern", "text": "是一直帧率低、偶尔卡一下，还是玩久了才变卡？",
             "options": {"steady": {"label": "持续低帧率"}, "spikes": {"label": "间歇性卡顿"},
                         "later": {"label": "越玩越卡"}, "first": {"label": "首次进入场景"}}},
            {"key": "performance_scope", "text": "只有在特定场景才会这样吗？",
             "options": {"specific": {"label": "特定场景"}, "all": {"label": "多个场景"}, "unsure": {"label": "暂不确定"}}},
        ],
        "hypotheses": [
            {"id": "system_memory_pressure", "label": "系统可用内存紧张", "prior": 22, "cost": "low", "evidence": ["memory_pressure"]},
            {"id": "vram_over_budget", "label": "显存用量超出预算", "prior": 22, "cost": "low", "evidence": ["vram_over"]},
            {"id": "background_gpu_contention", "label": "后台程序可能占用显卡", "prior": 15, "cost": "low", "evidence": ["bg_gpu"]},
        ],
    },
    "unknown": {
        "label": "暂时无法判断出错阶段",
        "keywords": [],
        "skip_probes": [],
        "questions": [
            {
                "key": "crash_shape",
                "text": "当时在下载、启动还是游玩？游戏最后退出了吗？",
                "options": {
                    "launch": {"label": "启动就退", "branch": "launch_fail"},
                    "play": {"label": "玩着突然退", "branch": "crash_in_play"},
                    "performance": {"label": "仍能操作，但掉帧或卡顿", "branch": "performance"},
                    "freeze": {"label": "卡住或无响应", "branch": "app_hang"},
                    "loading": {"label": "加载进度停滞", "branch": "loading_stall"},
                    "black": {"label": "黑屏后恢复", "branch": "gpu_timeout"},
                    "update": {"label": "下载或校验中断", "branch": "update_fail"},
                    "login": {"label": "登录失败", "branch": "login_fail"},
                    "disconnect": {"label": "回到登录界面", "branch": "disconnect"},
                    "latency": {"label": "网络延迟高", "branch": "high_latency"},
                },
            },
        ],
        "hypotheses": [
            {"id": "gpu_timeout", "label": "显卡驱动超时", "prior": 26, "cost": "medium", "evidence": ["tdr_4101", "gpu_signature"]},
            {"id": "vram_over_budget", "label": "显存超预算", "prior": 24, "cost": "low", "evidence": ["vram_over"]},
            {"id": "missing_runtime", "label": "运行库缺失", "prior": 18, "cost": "low", "evidence": ["missing_runtime"]},
        ],
    },
}

NETWORK_BRANCHES = {
    "login_fail": ("登录失败", "Sign-in failure"),
    "disconnect": ("游玩中掉线", "Lost connection"),
    "high_latency": ("游戏网络延迟高", "High network latency"),
}

for _key, _labels in NETWORK_BRANCHES.items():
    BRANCHES[_key] = {
        "label": _labels[0], "keywords": [],
        "skip_probes": ["general_shader_cache_list", "game_private_cache_metadata", "game_config_ini_readonly",
                        "dump_structure_parse", "runtime_libraries", "background_gpu_usage", "wer_report_scan",
                        "game_logs_and_crashes", "crash_context_parse", "ue_log_parse", "blame_ranker_top3",
                        "crash_classification", "guide_cards", "quality_budget"],
        "questions": [
            {"key": "connection_scope", "text": "同一时间其他应用的网络也异常吗？",
             "options": {"game": {"label": "只影响游戏"}, "all": {"label": "多个应用"}, "unsure": {"label": "不清楚"}}},
            {"key": "network_env", "text": "当时使用了游戏加速器或代理吗？",
             "options": {"on": {"label": "有"}, "off": {"label": "没有"}, "unsure": {"label": "不清楚"}}},
        ],
        "hypotheses": [
            {"id": "connection_path", "label": "本机连接或线路波动", "prior": 20, "cost": "low", "evidence": ["near_network"]},
            {"id": "service_status", "label": "服务维护或区域异常", "prior": 15, "cost": "low", "evidence": []},
        ],
    }


BRANCH_KEYS: tuple[str, ...] = tuple(BRANCHES)

# Every probe name that the diagnostic pipeline can emit, used for "planned vs skipped" diffing.
ALL_PROBES: tuple[str, ...] = (
    "system_cim_batch",
    "os_memory_pagefile",
    "cpu_info",
    "gpu_and_driver",
    "game_path_discovery",
    "disk_space_ascii_media",
    "overlay_processes",
    "runtime_libraries",
    "general_shader_cache_list",
    "game_private_cache_metadata",
    "game_config_ini_readonly",
    "system_policy",
    "background_gpu_usage",
    "crash_events_query",
    "game_logs_and_crashes",
    "dump_structure_parse",
    "ue_log_parse",
    "crash_context_parse",
    "wer_report_scan",
    "event_log_parse",
    "crash_correlator",
    "blame_ranker_top3",
    "crash_classification",
    "quality_budget",
    "device_card",
    "guide_cards",
    "deep_sampling",
)


BRANCH_EN = {
    "launch_fail": "Launch failure or blank screen", "update_fail": "Download or verification failed",
    "crash_in_play": "Crash during play", "crash_rt": "Crash with ray tracing or high graphics",
    "crash_scene": "Crash in a specific scene", "crash_on_exit": "Error on exit",
    "app_hang": "Game not responding", "loading_stall": "Loading stalled",
    "gpu_timeout": "Temporary black screen or driver timeout", "performance": "Low FPS or stutter",
    "unknown": "Symptom unclear", **{key: names[1] for key, names in NETWORK_BRANCHES.items()},
}


def branch_label(branch, en=False):
    key = branch if branch in BRANCHES else "unknown"
    return BRANCH_EN[key] if en else BRANCHES[key]["label"]


def branch_meta(branch: str) -> dict[str, Any]:
    return BRANCHES.get(branch) or BRANCHES["unknown"]
