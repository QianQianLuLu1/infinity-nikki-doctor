"""Unit tests for redaction and Markdown report rendering."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT))

from scripts.parse_blame_ranker import rank_top_reasons
from scripts.report_markdown_report import render_markdown_report
from scripts.report_redact import Redactor, redact_text

LINKS_PATH = SKILL_ROOT / "assets" / "official_links.json"


def build_sample_snapshot_and_report() -> tuple[dict, dict]:
    links = json.loads(LINKS_PATH.read_text(encoding="utf-8"))
    snapshot = {
        "storage": {
            "install_dir": r"D:\玩家游戏目录\Infinity Nikki",
            "path_analysis": {"is_ascii": False, "non_ascii_count": 6, "cjk_char_count": 6, "special_chars_found": []},
            "drive": "D:",
            "file_system": "NTFS",
            "total_gb": 931.5,
            "free_gb": 45.25,
            "free_bytes": 45 * (1024 ** 3),
            "min_recommended_free_gb": 60,
            "meets_60gb_recommendation": False,
            "media_type": "SSD",
            "unit_note": "GB 按 1024³ 字节计算",
            "reason": None,
        },
        "gpu": {
            "adapters": [
                {
                    "name": "NVIDIA GeForce RTX 5070",
                    "vendor": "NVIDIA",
                    "ven": "10DE",
                    "dev": "2F04",
                    "gpu_kind": "discrete",
                    "pnp_device_id": r"PCI\VEN_10DE&DEV_2F04&SUBSYS_2F046688&REV_A1\4&3B8C1234&0&0008",
                    "driver_version": "15.6.5.199",  # 4-part non-IP-looking driver version test
                    "driver_date": "2026-11-24",
                    "driver_age_days": 31,
                    "wmi_adapter_ram_bytes": 4293918720,
                    "wmi_adapter_ram_capped_note": "WMI AdapterRAM 32 位截断说明",
                },
                {
                    "name": "GameViewer Virtual Display Adapter",
                    "vendor": "unknown",
                    "ven": None,
                    "dev": None,
                    "gpu_kind": "virtual_remote",
                    "pnp_device_id": r"ROOT\DISPLAY\0000",
                    "driver_version": "15.6.5.199",
                    "driver_date": "2026-02-28",
                    "driver_age_days": 300,
                    "wmi_adapter_ram_bytes": None,
                    "wmi_adapter_ram_capped_note": None,
                },
            ],
            "physical_adapter_count": 1,
            "virtual_adapter_count": 1,
            "has_discrete_gpu": True,
            "has_integrated_gpu": False,
            "only_integrated": False,
            "has_basic_display_only": False,
            "user_gpu_preference": {
                "entries": [{"exe_key": r"D:\玩家游戏目录\Infinity Nikki\X6Game\Binaries\Win64\X6Game-Win64-Shipping.exe", "value": "GpuPreference=2;"}],
                "explicit_high_performance_found": True,
                "note": "仅反映 Windows 图形设置",
            },
        },
        "system": {
            "os_caption": "Microsoft Windows 11 Pro",
            "os_version": "10.0.22631",
            "os_build": "22631",
            "os_architecture": "64-bit",
            "total_ram_gb": 32.0,
            "free_ram_gb": 18.5,
            "pagefile": {
                "policy": "manual",
                "automatic_managed_raw": False,
                "auto_managed_but_static_entries_present": False,
                "allocated_total_mb": 49152,
                "current_usage_mb": 3047,
                "peak_usage_mb": 3938,
                "configured_max_total_mb": 49152,
                "usage_entries": [{"name": r"D:\pagefile.sys", "allocated_mb": 49152, "current_usage_mb": 3047, "peak_usage_mb": 3938}],
                "setting_entries": [{"name": r"d:\pagefile.sys", "initial_mb": 49152, "maximum_mb": 49152}],
            },
        },
        "processes": {
            "scanned_process_count": 200,
            "matched_rule_count": 1,
            "total_matched_instances": 1,
            "items": [
                {
                    "key": "rtss",
                    "category": "硬件监控叠加层（RTSS）",
                    "process_names": ["RTSS"],
                    "instance_count": 1,
                    "weight_tier": "high",
                    "evidence_level": "本机证据",
                    "advice": "核对故障时是否开启悬浮窗",
                }
            ],
            "note": "仅按进程名匹配，Skill 从不结束进程",
        },
        "shader_caches": [
            {
                "vendor_group": "DirectX",
                "name": "DirectX 通用着色器缓存 (D3DSCache)",
                "path": r"C:\Users\RealUserName\AppData\Local\D3DSCache",
                "steam_lib_index": None,
                "exists": True,
                "file_count": 12,
                "total_bytes": 2048,
                "total_mb": 0.0,
                "total_gb": 0.0,
                "latest_mtime_utc": "2026-12-20T08:00:00+00:00",
                "status": "ok",
                "skipped_links": 0,
                "skipped_protected": 0,
                "errors_count": 0,
                "truncated": False,
                "elapsed_ms": 2,
            }
        ],
        "game_layout": {
            "available": True,
            "x6game_dir": r"D:\玩家游戏目录\Infinity Nikki\X6Game",
            "saved_dirs": [
                {
                    "location_label": "游戏安装目录下 X6Game\\Saved",
                    "path": r"D:\玩家游戏目录\Infinity Nikki\X6Game\Saved",
                    "PSOVersion_ini": {"exists": True, "size_bytes": 128, "mtime_utc": "2026-12-01T00:00:00+00:00", "is_link": False},
                    "PaperBin": {"exists": True, "file_count": 50, "total_bytes": 1024 * 1024, "total_mb": 1.0, "latest_mtime_utc": "2026-12-01T00:00:00+00:00", "status": "ok"},
                    "upipelinecache_files": [],
                    "upipelinecache_count": 0,
                    "upipelinecache_total_bytes": 0,
                }
            ],
            "saved_dirs_found": 1,
            "read_only_metadata_only": True,
            "note": "仅展示元数据，未做任何修改",
        },
        "game_discovery": {
            "found": True,
            "source": "explicit",
            "install_dir": r"D:\玩家游戏目录\Infinity Nikki",
            "x6game_dir": r"D:\玩家游戏目录\Infinity Nikki\X6Game",
            "steam_libraries": ["H:\\steam"],
            "notes": ["使用 --game-path 指定"],
        },
    }
    top = rank_top_reasons(snapshot, top_n=3)
    report = {
        "schema_version": "m0.v1",
        "skill_version": "0.1.0",
        "mode": "M0_READ_ONLY",
        "generated_at_utc": "2026-12-25T08:00:00+00:00",
        "redaction": {"applied": True, "forced_on_markdown": True, "policy": "默认脱敏"},
        "write_policy": {"default_zero_write": True, "game_directory_modified": False, "caches_cleaned": False},
        "system": snapshot["system"],
        "gpu": snapshot["gpu"],
        "storage": snapshot["storage"],
        "processes": snapshot["processes"],
        "shader_caches": snapshot["shader_caches"],
        "game_layout": snapshot["game_layout"],
        "game_discovery": snapshot["game_discovery"],
        "top_reasons": top,
        "advice_summary": {"immediate": ["关闭光追后重启"], "needs_confirmation": ["手动验证完整性"], "official": ["官网核对驱动"]},
        "probes": [{"name": "test_probe", "status": "ok", "elapsed_ms": 12, "note": "完成；IP 测试 192.168.1.100 应被掩码"}],
        "scope_notice": {"covered": "只读环境与缓存清单", "not_covered": "日志深度解析（M2）与清理（M1）"},
    }
    return snapshot, report


def make_redactor() -> Redactor:
    return Redactor(
        game_root=r"D:\玩家游戏目录\Infinity Nikki",
        steam_libraries=["H:\\steam"],
        local_appdata=r"C:\Users\RealUserName\AppData\Local",
        user_profile=r"C:\Users\RealUserName",
        appdata=r"C:\Users\RealUserName\AppData\Roaming",
        username="RealUserName",
        computer_name="DESKTOP-SECRETPC",
    )


class TestRedactionAndReport(unittest.TestCase):
    def test_empty_evidence_gives_one_next_check_in_both_views(self):
        from scripts.report_html_report import render_html_report
        report = {"top_reasons": [], "redaction": {"applied": True}}
        for view in (render_html_report(report), render_markdown_report(report)):
            self.assertIn("证据不足，暂时无法排列可能原因", view)
            self.assertNotIn("社区高频", view)
        self.assertIn("Insufficient evidence to rank possible causes", render_html_report(report, lang="en"))

    def test_ipv6_and_cpp_qualified_symbols(self):
        source = ("FPlatformMisc::RequestExit(1) UE::Core::FLog 12:33:12 "
                  "地址是2001:db8::1，另有[::1]:443 和 fe80::dead:beef。")
        result = Redactor().redact(source)
        self.assertIn("FPlatformMisc::RequestExit(1) UE::Core::FLog 12:33:12", result)
        self.assertEqual(result.count("<IP>"), 3)
        for literal in ("2001:db8::1", "::1", "fe80::dead:beef"):
            self.assertNotIn(literal, result)

    def test_markdown_sections_complete(self):
        _snap, report = build_sample_snapshot_and_report()
        redacted = make_redactor().redact_data(report)
        links = json.loads(LINKS_PATH.read_text(encoding="utf-8"))
        md = render_markdown_report(redacted, links)

        # Same narrative as the HTML report: conclusion -> evidence chain -> device -> appendices.
        # This report carries neither triage nor actions, so the ten present sections number 一 to 十.
        headings = (
            "## 一、可能原因与崩溃维度区分",
            "## 二、M2 崩溃证据关联（日志 / CrashContext / WER / 事件日志）",
            "## 三、版本化官方口径对照与时间线",
            "## 四、你的设备与建议档位",
            "## 五、官方资料核验与来源索引",
            "## 六、三档行动建议与 M1 引导步骤卡",
            "## 七、环境检查明细",
            "## 八、通用着色器缓存只读清单与 M1 Dry-Run 入口",
            "## 九、游戏私有缓存只读元数据",
            "## 十、探针执行审计、证据分级与合规声明",
        )
        starts = []
        for heading in headings:
            self.assertIn(heading, md)
            starts.append(md.index(heading))
        self.assertEqual(starts, sorted(starts), "Markdown 章节应按 结论 → 证据链 → 设备 → 附录 排列")
        self.assertIn("可能原因", md)
        self.assertIn("通用着色器缓存只读清单", md)
        self.assertNotIn("Start-Process", md)
        self.assertNotIn("os.startfile", md)

        for tag in ("【官方资料】", "【本机证据】", "【技术推断】"):
            self.assertIn(tag, md)

        for item in links.values():
            self.assertIn(item["url"], md)

    def test_pii_redaction_matrix(self):
        _snap, report = build_sample_snapshot_and_report()
        report["probes"].append({
            "name": "pii_probe",
            "status": "ok",
            "elapsed_ms": 1,
            "note": (
                "用户 RealUserName 使用 C:\\Users\\RealUserName\\Documents\\私人文档\\log.txt 与 "
                "C:\\Users\\RealUserName\\AppData\\Local\\D3DSCache，机器名 DESKTOP-SECRETPC，"
                "SteamID=76561198012345678，IP=192.168.1.100 与 203.0.113.8:8080，MAC=00:11:22:AA:BB:CC，"
                "GUID=123e4567-e89b-12d3-a456-426614174000，SID=S-1-5-21-111111111-222222222-333333333-1001，"
                "实例=4&3B8C1234#SN12345"
            ),
        })
        redactor = make_redactor()
        redacted = redactor.redact_data(report)
        md = render_markdown_report(redacted, json.loads(LINKS_PATH.read_text(encoding="utf-8")))
        js = json.dumps(redacted, ensure_ascii=False)

        forbidden_literals = [
            "RealUserName",
            "DESKTOP-SECRETPC",
            "私人文档",
            "玩家游戏目录",
            "76561198012345678",
            "192.168.1.100",
            "203.0.113.8",
            "00:11:22:AA:BB:CC",
            "123e4567-e89b-12d3-a456-426614174000",
            "S-1-5-21-111111111",
            "4&3B8C1234",
        ]
        for lit in forbidden_literals:
            self.assertNotIn(lit, md, f"Markdown 泄露敏感原值：{lit}")
            self.assertNotIn(lit, js, f"JSON 泄露敏感原值：{lit}")

        for placeholder in ("<STEAM_ID>", "<IP>", "<MAC>", "<GUID>", "<SID>", "<非ASCII目录>", "%LOCALAPPDATA%"):
            self.assertIn(placeholder, md, f"缺少预期占位符 {placeholder}")

        # GPU model name and Chinese cache label must NOT be mistaken for non-ASCII paths.
        self.assertIn("NVIDIA GeForce RTX 5070", md)
        self.assertIn("DirectX 通用着色器缓存 (D3DSCache)", md)

        # 4-part driver version like 15.6.5.199 must be preserved, not masked as <IP>.
        nvidia_adapter = next(a for a in redacted["gpu"]["adapters"] if a["vendor"] == "NVIDIA")
        self.assertEqual(nvidia_adapter["driver_version"], "15.6.5.199")
        self.assertIn("15.6.5.199", md)

        # PNP device ID keeps vendor/device IDs but masks trailing instance segment.
        pnp_redacted = nvidia_adapter["pnp_device_id"]
        self.assertIn("VEN_10DE&DEV_2F04", pnp_redacted)
        self.assertTrue(pnp_redacted.endswith("<ID>"))

    def test_non_ascii_folder_masked_in_path(self):
        redactor = make_redactor()
        # Case A: under known game_root -> whole root replaced by <GAME_ROOT> (strongest protection).
        out_a = redactor.redact_data({"path": r"D:\玩家游戏目录\Infinity Nikki\X6Game"})
        self.assertEqual(out_a["path"], r"<GAME_ROOT>\X6Game")
        self.assertNotIn("玩家游戏目录", out_a["path"])

        # Case B: non-ASCII folder outside mapped roots -> segment replaced with <非ASCII目录>.
        out_b = redactor.redact_data({"path": r"E:\私人游戏目录\OtherApp\bin"})
        self.assertNotIn("私人游戏目录", out_b["path"])
        self.assertIn("<非ASCII目录>", out_b["path"])

    def test_m2_crash_evidence_redaction_version_protection_and_official_stance(self):
        from scripts.parse_blame_ranker import classify_crash_dimensions
        from scripts.report_guide_cards import build_guide_cards

        _snap, report = build_sample_snapshot_and_report()
        links = json.loads(LINKS_PATH.read_text(encoding="utf-8"))
        issues_doc = json.loads((SKILL_ROOT / "assets" / "official_known_issues.json").read_text(encoding="utf-8"))
        report["official_known_issues"] = issues_doc["items"]

        report["crash_evidence"] = {
            "evidence_available": True,
            "corroborated_signature_count": 1,
            "window_minutes": 10,
            "sources_summary": {
                "ue_logs": {"available": True, "files_scanned": 2, "files_with_crash": 1, "status": "ok", "obfuscated_log_observed": True, "obfuscated_line_ratio": 0.98},
                "crash_contexts": {"available": True, "context_count": 1, "rejected_unsafe_xml": 1, "dumps_metadata_count": 1},
                "wer": {"available": True, "status": "ok", "reports_scanned": 5, "relevant_reports": 1, "appcrash_count": 1, "livekernel_count": 0, "filtered_unrelated_count": 4, "permission_denied_count": 0},
                "event_log": {"query_ok": True, "window_days": 7, "events_scanned_raw": 10, "relevant_events": 1, "filtered_unrelated_count": 8, "kernel_power_41_count": 1},
            },
            "signatures": [
                {
                    "rule_id": "dxgi_device_removed",
                    "category": "gpu_crash",
                    "title": "DXGI 设备移除",
                    "evidence_level": "官方资料",
                    "weight": 40,
                    "total_count": 3,
                    "first_seen_utc": "2026-12-24T10:00:00+00:00",
                    "last_seen_utc": "2026-12-24T10:05:00+00:00",
                    "source_types": ["ue_log", "crash_context"],
                    "corroborated": True,
                    "excerpts": [
                        r"[2026.12.24-10.00.00:000]LogD3D12RHI: Error: DXGI_ERROR_DEVICE_REMOVED (0x887A0005) at C:\Users\RealUserName\Desktop\玩家私密目录\crash.log user player_secret_12345@example.com id 0123456789abcdef0123456789abcdef guid 123e4567-e89b-12d3-a456-426614174000",
                    ],
                }
            ],
            "adapter_runtime_info": {
                "name": "NVIDIA GeForce RTX 3080",
                "driver_version_internal": "32.0.15.4617",
                "driver_version_unified": "546.17",
            },
            "memory_budget": {"local_used_mb": 15320, "local_budget_mb": 14200},
            "vram_over_subscription": True,
            "driver_comparison": {
                "driver_changed_since_log": True,
                "log_driver_version": "32.0.15.4617",
                "current_wmi_driver_version": "32.0.15.6094",
                "current_driver_tail": "15.6094",
                "note": "版本号末两段比对",
            },
            "driver_changed_since_log": True,
            "timeline": [{"time_utc": "2026-12-24T10:05:00+00:00", "kind": "ue_log", "summary": "GPU 设备移除"}],
            "clusters": [{"start_utc": "2026-12-24T10:00:00+00:00", "end_utc": "2026-12-24T10:05:00+00:00", "event_count": 3, "source_kinds": ["crash_context", "ue_log"], "cross_source": True}],
            "official_issue_matches": [
                {
                    "issue_id": "official_1_0_raytracing_crash",
                    "game_version": "1.0",
                    "title": "部分 PC 开启光追闪退",
                    "status": "fixed_in_version_notes",
                    "fixed_in_version": "1.0",
                    "matched_basis": ["关键词匹配"],
                    "source_link_key": "game_1_0_patch_notes",
                    "guidance": "官方已在 1.0 版本说明列为修复，请确认游戏已更新至最新版本",
                },
                {
                    "issue_id": "official_1_5_region_material_lighting",
                    "game_version": "1.5",
                    "title": "特定区域场景问题",
                    "status": "acknowledged_in_statement",
                    "fixed_in_version": None,
                    "matched_basis": ["标签匹配"],
                    "source_link_key": "game_1_5_statement",
                    "guidance": "官方说明曾提及该类问题，请核对最新官方公告",
                },
            ],
            "symptom_hints_matched": [{"tag": "raytracing", "label": "光线追踪相关提示"}],
            "dumps_metadata": {"count": 1, "total_mb": 12.5, "latest_mtime_utc": "2026-12-24T10:05:00+00:00"},
            "context_excerpts_summary": [],
            "crash_context_insights": {
                "context_count": 1,
                "occurred_range": {"start_utc": "2026-12-24T10:00:00+00:00", "end_utc": "2026-12-24T10:00:00+00:00"},
                "engine_version": "5.4.4",
                "build_version": "350574",
                "rhi_summary": {"feature_levels_seen": ["SM5"], "distinct_user_driver_versions_chronological": ["617.42"], "multi_driver_recurrence": False},
                "aggregates": {"gpu_crash_context_count": 1},
                "obfuscation_note": "检测到 _XYP_ 私有编码行，未做逆向解密",
            },
            "privacy_and_time_notes": ["时间戳按 UTC 归一"],
        }
        report["crash_classification"] = classify_crash_dimensions({"crash_evidence": report["crash_evidence"]})
        report["guide_cards"] = build_guide_cards({"crash_evidence": report["crash_evidence"]}, links)

        redacted = make_redactor().redact_data(report)
        md = render_markdown_report(redacted, links)
        js = json.dumps(redacted, ensure_ascii=False)

        for lit in (
            "RealUserName", "玩家私密目录", "player_secret_12345@example.com",
            "0123456789abcdef0123456789abcdef", "123e4567-e89b-12d3-a456-426614174000",
        ):
            self.assertNotIn(lit, md, f"M2 Markdown 泄露敏感值：{lit}")
            self.assertNotIn(lit, js, f"M2 JSON 泄露敏感值：{lit}")

        self.assertIn("<EMAIL>", md)
        self.assertIn("<ID_32HEX>", md)
        self.assertIn("0x887A0005", md)
        # Driver versions must NOT be masked as IP addresses.
        self.assertIn("32.0.15.4617", md)
        self.assertIn("546.17", md)
        # Official status distinction in Section 7.
        self.assertIn("fixed_in_version_notes", md)
        self.assertIn("acknowledged_in_statement", md)
        self.assertIn("无（原文未标修复版本）", md)
        # Honest _XYP_ note and SM5 hint.
        self.assertIn("_XYP_", md)
        self.assertIn("SM5", md)
        # Dry-Run entry present in Section 4.
        self.assertIn("clean_cache.py plan", md)
        self.assertNotIn("M1 预告（当前未实现）", md)
        # ms-settings URI in inline code, all URLs present.
        self.assertIn("`ms-settings:display-advancedgraphics`", md)
        for item in links.values():
            self.assertIn(item["url"], md)
        self.assertNotIn("Start-Process", md)
        self.assertNotIn("os.startfile", md)

        # 官方 URL 路径中的 UUID（如 MS-ERREF）在脱敏数据（含引导卡内部链接）中原样保留，正文独立 GUID 仍被掩码
        redactor = make_redactor()
        erref_url = links["ms_ntstatus_erref_doc"]["url"]
        self.assertIn("596a1078-e883-4972-9bbc-49e60bebca55", erref_url)
        erref_urls_in_cards = [
            link.get("url")
            for card in redacted["guide_cards"]
            for link in card.get("links", [])
            if "ms-erref" in str(link.get("url", ""))
        ]
        self.assertTrue(erref_urls_in_cards)
        self.assertTrue(all(u == erref_url for u in erref_urls_in_cards), f"脱敏破坏了引导卡官方 URL：{erref_urls_in_cards}")
        self.assertNotIn("ms-erref/<GUID>", md)
        self.assertIn("596a1078-e883-4972-9bbc-49e60bebca55", md)
        self.assertEqual(
            redactor.redact(f"独立设备标识 123e4567-e89b-12d3-a456-426614174000 与链接 {erref_url}"),
            f"独立设备标识 <GUID> 与链接 {erref_url}",
        )

    def test_redact_text_helper_and_unredacted_internal_only(self):
        r = make_redactor()
        txt = redact_text(r"报错路径 C:\Users\RealUserName\AppData\Local\D3DSCache", r)
        self.assertNotIn("RealUserName", txt)
        self.assertIn("%LOCALAPPDATA%", txt)


if __name__ == "__main__":
    unittest.main()
