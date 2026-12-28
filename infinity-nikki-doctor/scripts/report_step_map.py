"""Short, inert illustrations. The full steps and conditions remain available as text."""
from scripts.report_html_shared import esc

# All path coordinates are fixed. No SVG file references, text markup or event handlers.
_PICTURES = {
    "clock": "M12 2a10 10 0 1 1 0 20 10 10 0 0 1 0-20M12 6v6l4 2",
    "note": "M5 3h14v18H5zM9 8h6M9 12h6M9 16h3",
    "screen": "M2 4h20v13H2zM8 21h8M12 17v4M5 8h5",
    "sliders": "M2 6h4m4 0h12M6 4h4v4H6zM2 17h12m4 0h4M14 15h4v4h-4z",
    "check": "M12 2l9 4v5q0 7-9 11-9-4-9-11V6zM8 12l3 3 5-6",
    "chart": "M3 3v17h19M6 15l4-6 4 3 7-8",
    "folder": "M2 5h8l2 3h10v12H2zM3 11h18",
    "search": "M10 3a7 7 0 1 1 0 14 7 7 0 0 1 0-14M15 15l6 6",
    "dialog": "M3 4h18v13h-9l-6 4v-4H3zM7 9h10M7 13h6",
    "pause": "M12 2a10 10 0 1 1 0 20 10 10 0 0 1 0-20M9 8v8M15 8v8",
    "world": "M12 2a10 10 0 1 1 0 20 10 10 0 0 1 0-20M2 12h20M12 2q-8 10 0 20 8-10 0-20",
    "chip": "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
}

# One short label per stage. Use exact IDs and structured choices, never infer from localized text.
_RECORD = (("clock", "时间与时区", "Time and zone"), ("screen", "当时的画面", "Last screen"),
           ("note", "记下报错", "Note the error"))
_CHART = (("clock", "标出时段", "Mark the time"), ("screen", "确认场景", "Check scene"),
          ("chart", "对照曲线", "Compare traces"))
_GRAPHICS = (("screen", "设置 · 图像", "Graphics"), ("note", "记下原值", "Note values"))
_APPROVE = ("dialog", "单独确认", "Confirm first")
_REVIEW = ("search", "核对清单", "Check list")
_AGAIN = ("dialog", "再次确认", "Confirm again")
_PATHS = {
    "record_incident": _RECORD, "record_stall": _RECORD, "record_scene": _RECORD,
    "system_support": (("pause", "暂停游戏", "Pause play"), ("note", "保留错误码", "Save codes"),
                       ("dialog", "联系设备支持", "Device support")),
    "check_stability": (("clock", "异常时间", "When"), ("note", "近期改动", "Changes"),
                        ("search", "核对记录", "Check records")),
    "network_context": (("world", "确认区服", "Region"), ("clock", "故障时间", "Incident time"),
                        ("note", "核对公告", "Read notices")),
    "check_service": (("screen", "启动器公告", "Launcher news"), ("world", "确认区服", "Region"),
                      ("clock", "维护时段", "Maintenance")),
    "network_check": (_APPROVE, ("world", "解析官网", "Website DNS"), ("check", "连接 443", "TCP 443")),
    "driver_install": (("chip", "型号和版本", "GPU and driver"), ("search", "厂商说明", "Vendor notes"),
                       ("check", "核对回退方法", "Check rollback")),
    "quality_settings": (*_GRAPHICS, ("sliders", "逐项调整", "One at a time")),
    "performance_check": _CHART,
    "shadow_down": (*_GRAPHICS, ("sliders", "阴影降一档", "Shadows −1")),
    "texture_down": (*_GRAPHICS, ("sliders", "贴图降一档", "Textures −1")),
    "rt_off": (*_GRAPHICS, ("sliders", "核对光追", "Check RT")),
    "cache_clean": (_REVIEW, _AGAIN, ("check", "备份并校验", "Back up and verify")),
    "cache_verify": (("folder", "选清单", "Select manifest"), ("check", "核对副本", "Verify copies"),
                     ("note", "查看结果", "Check totals")),
    "cache_restore": (("check", "校验备份", "Verify backup"), _AGAIN, ("folder", "只补缺失", "Missing only")),
    "preview": (("folder", "确认范围", "Check scope"), _REVIEW, ("search", "仅查看", "View only")),
    "monitor_check": (("dialog", "确认开始", "Confirm start"), ("clock", "最多两分钟", "Up to 2 min"),
                      ("chart", "对照卡顿", "Match stutter")),
    "sensors": (_APPROVE, ("chip", "本机读数", "Local sensors"), ("chart", "对照同一时段", "Align times")),
    "deep_check": (("dialog", "在聊天确认", "Confirm in chat"), ("clock", "采样 5 秒", "Sample 5 s"),
                   ("chart", "查看负载", "Check load")),
    "diagnostics_compare": (("clock", "出错时间", "Incident time"), ("note", "对应记录", "Match logs"),
                            ("search", "比对报错", "Compare errors")),
    "launcher_repair": (("screen", "确认安装渠道", "Find launcher"), ("folder", "核对文件", "Check files"),
                        ("check", "按渠道校验", "Verify there")),
    "steam": (("screen", "Steam 库", "Steam Library"), ("folder", "已安装文件", "Installed Files"),
              ("check", "验证完整性", "Verify integrity")),
    "official": (("screen", "官方启动器", "Launcher"), ("folder", "菜单", "Menu"),
                 ("check", "资源检测", "Resource check")),
    "resource_manage": (("screen", "官方启动器", "Launcher"), ("folder", "资源管理", "Resources"),
                        ("search", "核对区域", "Check region")),
    "runtime_install": (("note", "报错模块", "Module"), ("search", "核对位数", "Architecture"),
                        ("check", "微软签名", "MS signature")),
    "identify_module": (("screen", "报错窗口", "Error dialog"), ("note", "文件名", "File name"),
                        ("search", "核对位数", "Architecture")),
}


def step_map(item, lang):
    key = item.get("id")
    if key in ("cache_clean", "cache_restore") and item.get("allow_write") is not True:
        key = "preview"
    if key == "launcher_repair" and item.get("launcher") in ("steam", "official"):
        key = item["launcher"]
    if key in ("quality_tier_adjust", "performance_check") and item.get("change") in ("texture_down", "rt_off", "shadow_down"):
        key = item["change"]
    if key == "monitor_check" and item.get("sensor_source"):
        key = "sensors"
    if item.get("kind") == "repair":
        path = (_REVIEW, _APPROVE, ("check", "核对实际结果", "Verify outcome"))
    else:
        path = _PATHS.get(key)
    if not path:
        return ""
    parts = []
    for number, (name, zh, en) in enumerate(path, 1):
        label = en if lang == "en" else zh
        parts.append(f'<li><svg viewBox="0 0 24 24" aria-hidden="true"><path d="{_PICTURES[name]}"></path>'
                     f'</svg><span><b aria-hidden="true">{number}</b>{esc(label)}</span></li>')
    title = "Step guide" if lang == "en" else "步骤示意"
    return f'<figure class="step-map" aria-label="{title}"><ol>{"".join(parts)}</ol></figure>'
