"""Classify a player-confirmed fragment. Never store free text, run OCR or issue actions."""
from __future__ import annotations

import re

FREQUENCY = {"once": ("第一次", "Once"), "sometimes": ("偶尔", "Occasional"), "often": ("经常", "Often"),
             "always": ("每次都出现", "Every time")}
ATTEMPTS = {"verify_files": ("校验游戏文件", "Verified files"), "cache_clean": ("清理缓存", "Cleared caches"),
            "driver": ("更换驱动", "Changed driver"), "runtime": ("安装或修复运行库", "Installed or repaired runtime"),
            "rt_off": ("关闭光追", "Disabled ray tracing"), "texture_down": ("降低贴图质量", "Reduced textures"),
            "shadow_down": ("降低阴影", "Reduced shadows"), "overlay_off": ("关闭悬浮窗", "Disabled overlay"),
            "restart": ("重启电脑", "Restarted PC")}
SOURCES = {"screenshot": ("玩家截图", "Player screenshot"), "text": ("玩家描述", "Player description")}
REGIONS = {"cn": ("国服", "Mainland China"), "global": ("国际服", "Global")}

# Stable, non-executable labels. Generic Windows and engine codes have no game-specific semantics.
GUIDES = {
    "0x887A0005": ("ms_dxgi_error_doc", "图形设备不可用。对照同一时刻的显卡重置事件与驱动变更，不能直接认定显卡损坏。",
                   "Graphics device unavailable. Check adapter resets and driver changes at that time. This does not establish hardware damage."),
    "0x887A0006": ("ms_dxgi_error_doc", "图形设备执行命令时挂起。核对同一场景的渲染错误及当时的光追设置。",
                   "The graphics device hung. Compare render errors and ray tracing in the same scene."),
    "0x887A0007": ("ms_dxgi_error_doc", "图形设备被重置。对照 Windows 显示事件和游戏报错时间。",
                   "The graphics device was reset. Match Windows display events to the game failure."),
    "0x887A0020": ("ms_dxgi_error_doc", "驱动报告内部错误。先核对故障时的驱动版本和厂商说明。",
                   "The driver reported an internal error. Check its incident-time version and vendor notes."),
    "0xC000007B": ("ms_ntstatus_erref_doc", "程序或模块格式无效。核对出错文件、程序位数和安装渠道，不能仅凭错误码断定缺少 VC++。",
                   "Invalid image format. Match the module, architecture and install channel before considering VC++."),
    "0xC0000135": ("ms_ntstatus_erref_doc", "程序未找到所需 DLL。核对组件名称和位数，避免单独下载 DLL。",
                   "A required DLL was not found. Check the component and architecture. Avoid individual DLL downloads."),
    "0xC0000005": ("ms_ntstatus_erref_doc", "程序访问内存时出错。核对故障模块与是否在同一场景复现，不能据此判定内存条故障。",
                   "Access violation. Check the faulting module and scene. It does not establish faulty RAM."),
    "0xC0000017": ("ms_ntstatus_erref_doc", "内存分配失败。对照当时的系统提交量、可用内存和页面文件。",
                   "Allocation failed. Check incident-time commit, free RAM and paging."),
    "0xC000012F": ("ms_ntstatus_erref_doc", "映像格式异常。先确认模块属于游戏、系统还是运行库。",
                   "Invalid image. Identify whether the module belongs to the game, Windows or a runtime."),
    "0xC0000221": ("ms_ntstatus_erref_doc", "映像校验不符。按模块所属渠道核对完整性。",
                   "Image checksum mismatch. Verify integrity through the component's own provider."),
    "0xC0000428": ("ms_ntstatus_erref_doc", "无法验证文件哈希。核对来源和签名，保留系统签名检查。",
                   "Image hash verification failed. Check the source and signature. Keep verification enabled."),
    "VCRUNTIME140.dll": ("ms_vc_redist_official_doc", "核对出错程序位数及微软 VC++ v14 运行库的安装状态。",
                         "Check the failing app's architecture and Microsoft VC++ v14 installation."),
    "MSVCP140.dll": ("ms_vc_redist_official_doc", "核对微软 VC++ v14 运行库与程序架构，只用匹配的官方安装包。",
                     "Match Microsoft VC++ v14 to the app architecture and use Microsoft's matching installer."),
    "UE GPU crash": ("epic_gpu_crash_guide_en", "UE 报告图形崩溃。查看同次报错中的设备移除原因和显存预算。",
                     "UE reported a GPU crash. Check the removal reason and VRAM budget for this incident."),
    "Out of video memory": ("epic_gpu_crash_guide_en", "图形内存分配失败。区分显存预算和系统可用内存，再判断是否需要降低贴图。",
                            "Graphics allocation failed. Compare VRAM budget with available system RAM before lowering textures."),
    "Pak/IoStore": ("steam_verify_integrity", "资源包读取或校验出错。先确认安装渠道和磁盘空间，再用相应客户端校验。",
                    "Package read or integrity error. Check install channel and free space before client verification."),
    "Win32 112": ("ms_win32_codes", "磁盘空间不足。分别检查下载目录和解压目标所在盘。",
                  "Insufficient disk space. Check both download and extraction volumes."),
    "Win32 3": ("ms_win32_codes", "系统找不到路径。核对启动器里的游戏位置和安装盘是否可用。",
                "Path not found. Check the game location in the launcher and availability of the install drive."),
    "Win32 5": ("ms_win32_codes", "访问被拒绝。先确认失败步骤，核对文件权限和系统保护记录，保持防护开启。",
                "Access denied. Check the affected step, file permissions and protection history. Keep protection on."),
    "Win32 23": ("ms_win32_codes", "数据校验出错。记下是在下载、解压还是读取时出现，核对磁盘记录和官方校验结果。",
                 "Data error during a CRC check. Identify download, extraction or read stage and review drive events and client verification."),
    "Win32 32": ("ms_win32_codes", "文件被其他进程占用。保存工作后确认是否有重复启动或仍在更新。",
                 "A file is in use. Save your work and check for another running copy or an update in progress."),
    "WinHTTP 12002": ("ms_winhttp_codes", "请求超时。记录是下载还是登录时发生，核对同时段的连接与维护公告。",
                      "Request timed out. Identify download versus sign-in, then check connection and maintenance timing."),
    "WinHTTP 12007": ("ms_winhttp_codes", "域名解析失败。对照同一时段的 DNS 事件，不直接更改 DNS。",
                      "Name resolution failed. Compare DNS events at that time before changing anything."),
    "WinHTTP 12029": ("ms_winhttp_codes", "无法建立连接。核对区服、维护和其他程序是否同时断网。",
                      "Connection failed. Check region, maintenance and connectivity in other apps."),
    "WinHTTP 12030": ("ms_winhttp_codes", "连接中断或安全协议不兼容。核对故障时间、启动器版本及同一时段的连接记录。",
                      "Connection interrupted or incompatible security protocol. Check the time, launcher version and connection events."),
    "WinHTTP 12037": ("ms_winhttp_codes", "证书不在有效期内。核对系统日期、时间与时区，保留证书验证。",
                      "Certificate outside its validity period. Check the system clock and time zone. Keep certificate checks enabled."),
    "WinHTTP 12175": ("ms_winhttp_codes", "服务器证书检查出现错误。核对系统时间和官方入口，保留安全验证。",
                      "Server certificate check failed. Verify the system clock and official entry point. Keep security checks enabled."),
    "WSA 10051": ("ms_winsock_codes", "网络不可达。核对同时段其他应用是否也断网，记录当时的连接方式。",
                  "Network unreachable. Check other apps at the same time and note the connection type."),
    "WSA 10053": ("ms_winsock_codes", "本机软件中止了已有连接。核对掉线前后的系统事件，不能据此认定某个程序冲突。",
                  "Local software aborted a connection. Review events at disconnection. This does not identify a particular app."),
    "WSA 10061": ("ms_winsock_codes", "连接被拒绝。核对登录或更新阶段、区服和维护公告。",
                  "Connection refused. Check whether it happened during sign-in or update and review regional maintenance."),
    "WSA 10065": ("ms_winsock_codes", "目标主机不可达。检查同一时刻的连接记录和其他应用表现。",
                  "Host unreachable. Compare connection events with other applications at that time."),
    "WSA 10054": ("ms_winsock_codes", "现有连接被重置。核对掉线时间和其他程序的连接状态。",
                  "The connection was reset. Compare disconnect timing with other applications."),
    "WSA 10060": ("ms_winsock_codes", "套接字连接超时。区分登录失败与游玩中断线，核对区服和维护。",
                  "Socket timeout. Identify sign-in versus disconnection, then check region and maintenance."),
}

GUIDES["VCRUNTIME140_1.dll"] = GUIDES["VCRUNTIME140.dll"]
_ALIASES = {"ERROR_PATH_NOT_FOUND": "Win32 3", "ERROR_ACCESS_DENIED": "Win32 5",
            "ERROR_CRC": "Win32 23", "ERROR_SHARING_VIOLATION": "Win32 32",
            "ERROR_WINHTTP_CONNECTION_ERROR": "WinHTTP 12030", "ERROR_WINHTTP_SECURE_FAILURE": "WinHTTP 12175",
            "ERROR_WINHTTP_SECURE_CERT_DATE_INVALID": "WinHTTP 12037", "WSAENETUNREACH": "WSA 10051",
            "WSAECONNABORTED": "WSA 10053", "WSAECONNREFUSED": "WSA 10061", "WSAEHOSTUNREACH": "WSA 10065",
            "DXGI_ERROR_DEVICE_REMOVED": "0x887A0005", "DXGI_ERROR_DEVICE_HUNG": "0x887A0006",
            "DXGI_ERROR_DEVICE_RESET": "0x887A0007", "DXGI_ERROR_DRIVER_INTERNAL_ERROR": "0x887A0020",
            "STATUS_INVALID_IMAGE_FORMAT": "0xC000007B", "STATUS_DLL_NOT_FOUND": "0xC0000135",
            "EXCEPTION_ACCESS_VIOLATION": "0xC0000005", "STATUS_ACCESS_VIOLATION": "0xC0000005",
            "WSAECONNRESET": "WSA 10054", "WSAETIMEDOUT": "WSA 10060",
            "ERROR_DISK_FULL": "Win32 112", "GPU Crashed or D3D Device Removed": "UE GPU crash",
            "Pak file is corrupt": "Pak/IoStore",
            "Corrupt pak": "Pak/IoStore", "IoStore read failed": "Pak/IoStore"}
_LABELS = {k.casefold(): v for k, v in {**{code: code for code in GUIDES}, **_ALIASES}.items()}
_PATTERN = re.compile(r"(?<![a-z0-9_])(?:" + "|".join(re.escape(k) for k in sorted(_LABELS, key=len, reverse=True))
                      + r")(?![a-z0-9_])", re.I | re.ASCII)


def read_popup(text):
    """Extract at most three known labels from a short fragment, discarding the rest."""
    if not isinstance(text, str) or len(text) > 512:
        raise ValueError("只提供已核实的简短报错片段")
    text = re.sub(r"(?ai)\b(WinHTTP|WSA|Win32)(?:\s+error)?[\s:：=]+(?=\d)", r"\1 ", text)
    return list(dict.fromkeys(_LABELS[m[0].casefold()] for m in _PATTERN.finditer(text)))[:3]


def single_code(label):
    """Validate a standalone command-line tag, never a fragment containing personal data."""
    if not isinstance(label, str) or len(label) > 64:
        return None
    tag = re.sub(r"(?ai)^(WinHTTP|WSA|Win32)(?:\s+error)?[\s:：=]+(?=\d)", r"\1 ", label.strip())
    return _LABELS.get(tag.casefold())


def normalize_case(data):
    if not isinstance(data, dict) or not data.keys() <= {"source", "codes", "frequency", "tried", "region"}:
        raise ValueError("请只填写核实过的报错标签、频率、区服和已尝试项目")
    result = {}
    for key, choices in (("source", SOURCES), ("frequency", FREQUENCY), ("region", REGIONS)):
        if key in data:
            value = data[key]
            if not isinstance(value, str) or value not in choices:
                raise ValueError("请核对报错来源、频率和区服")
            result[key] = value
    for key, choices, limit in (("codes", GUIDES, 3), ("tried", ATTEMPTS, len(ATTEMPTS))):
        values = data.get(key, [])
        if (not isinstance(values, list) or len(values) > limit or not all(isinstance(v, str) and v in choices for v in values)
                or len(values) != len(set(values))):
            raise ValueError("请仅使用已识别的标签")
        if values:
            result[key] = list(values)
    if result.get("codes") and not result.get("source"):
        raise ValueError("请区分截图与文字")
    return result


def describe_case(assessment, case, en):
    """Clues inform follow-up questions, never permission, cause ranking or repair eligibility."""
    if not case or any(assessment["scope"].get(k) for k in ("system_stop", "fatal_hardware_error")):
        return
    hints = []
    if "frequency" in case:
        hints.append(FREQUENCY[case["frequency"]][en])
    if "region" in case:
        hints.append(REGIONS[case["region"]][en])
    if "tried" in case:
        hints.append(("Tried " if en else "试过") + (", " if en else "、").join(ATTEMPTS[k][en] for k in case["tried"]))
    codes = case.get("codes", [])
    if codes:
        hints.insert(0, SOURCES[case["source"]][en] + " · " + " / ".join(codes))
        assessment["limitations"].append("Player-provided errors are clues only. Check timing against the logs." if en else
                                         "玩家提供的报错只作线索，需对照这次故障时间和日志。")
        for code in codes:
            assessment["factors"].append(code + " · " + GUIDES[code][1 + en])
        if assessment["status"] == "insufficient" and not assessment.get("rule_ids"):
            assessment["direction"] = (("Match the error time to the game and Windows records." if en else
                                        "按报错时间核对同一时刻的游戏日志和 Windows 事件。") if assessment.get("incident_at") else
                                       ("Check the most recent error time and time zone to locate the matching records."
                                        if en else "先确认最近一次报错的大致时间和时区，再定位对应记录。"))
    if hints:
        if codes and not assessment.get("rule_ids") and assessment["status"] == "insufficient":
            assessment["basis"].insert(0, " · ".join(hints))
        else:
            assessment["basis"].append(" · ".join(hints))
