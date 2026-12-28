"""List the official material to recheck before release. No HTTP calls or date updates."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "infinity-nikki-doctor"))

from scripts.collect_tier_map import load_tier_map, load_official_links
from scripts.error_guidance import GUIDES
from scripts.knowledge import _catalog, _season

REPAIR_LINKS = ("ms_powercfg", "ms_gpu_pref", "ms_paging", "ms_sfc_repair")
REFERENCE_HOSTS = {"dev.epicgames.com", "learn.microsoft.com", "support.microsoft.com",
                   "help.steampowered.com", "aka.ms"}


def checklist(today, game_version=None):
    """Return human-checkable source lines and outstanding maintenance reasons."""
    lines, due = [], []

    def review(name, reviewed):
        try:
            age = today - date.fromisoformat(reviewed)
        except (ValueError, TypeError):
            due.append(f"{name} · 复核日期缺失或格式不正确")
            return
        if not timedelta() <= age <= timedelta(days=30):
            due.append(f"{name} · 请重新核对复核日期与原文")
        lines.append(f"{name} · 记录的复核日期 {reviewed} · 距今 {age.days} 天")

    base = load_tier_map()
    review("Windows 配置表", base.get("baseline_reviewed_on"))
    if (len(base.get("tiers") or []) != 3 or not _season(base.get("baseline_applicable_version"))
            or urlsplit(base.get("baseline_source_url", "")).hostname != "infinitynikki.nuanpaper.com"):
        due.append("配置表档位、版本或来源缺失")
    lines.append(f'  游戏 {base.get("baseline_applicable_version")} · {base.get("baseline_source_url")}')
    if game_version and _season(game_version) != _season(base.get("baseline_applicable_version")):
        due.append(f"游戏 {game_version} · 请核对配置表适用范围")
    for key, label in (("version_notes", "游戏公告"), ("driver_issues", "驱动资料")):
        data, rows = _catalog(key)
        if not rows:
            due.append(f"{label} · 目录缺失或未通过结构与来源检查")
            continue
        review(label, data["reviewed_on"])
        if key == "version_notes" and game_version and _season(game_version) > _season(data["through_version"]):
            due.append(f"游戏 {game_version} · 超出公告覆盖版本")
        for row in rows:
            version = row.get("game_version") or ", ".join(row["versions"])
            lines.append(f'  {row["id"]} · {version} · {row["published_at"]} · {row["url"]}')
    links = load_official_links()
    lines.append(f"报错标签 {len(GUIDES)} 个 · 发布前逐项核对错误含义、组件和修复步骤")
    for key in sorted({row[0] for row in GUIDES.values()} | set(REPAIR_LINKS)):
        url = (links.get(key) or {}).get("url", "")
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in REFERENCE_HOSTS or parts.username or parts.password:
            due.append(f"{key} · 请核对官方出处")
        else:
            lines.append(f"  {key} · {url}")
    return lines, due


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-version", help="本次需要支持的游戏版本，例如 3.0")
    args = parser.parse_args(argv)
    if args.game_version is not None and not _season(args.game_version):
        parser.error("请使用数字和点组成的游戏版本")
    lines, due = checklist(date.today(), args.game_version)
    print("本地复核清单。未联网、未改动日期，需人工核对适用版本和原文。")
    print(*lines, sep="\n")
    if due:
        print("待复核", *due, sep="\n")
    return 1 if due else 0


if __name__ == "__main__":
    raise SystemExit(main())
