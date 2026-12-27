"""Tiny JSON-catalog i18n layer for the report skeleton (M3/T7).

Why not gettext: `.mo` compilation adds a build step for a two-language, report-only
vocabulary. A flat JSON catalog (i18next-style keys, `{name}` placeholders)
keeps the package pip-free. Adding a language also requires updating language
selection, localized report text outside the catalogs and the release manifest.

Fallback contract: unknown key -> fall back to the default catalog -> fall back to the key
itself. A missing/corrupt catalog never raises; it degrades to the default language.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_LANG = "zh-CN"
SUPPORTED_LANGS: tuple[str, ...] = ("zh-CN", "en")
_LANG_ALIASES = {
    "zh": "zh-CN",
    "zh-cn": "zh-CN",
    "zh_cn": "zh-CN",
    "zh-hans": "zh-CN",
    "zh-hans-cn": "zh-CN",
    "cn": "zh-CN",
    "chinese": "zh-CN",
    "en": "en",
    "en-us": "en",
    "en_us": "en",
    "en-gb": "en",
    "english": "en",
}

_ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"
_CACHE: dict[str, dict[str, str]] = {}


def normalize_lang(raw: str | None) -> str:
    """Normalize a user-supplied language tag; raise ValueError when unsupported."""
    if raw is None or str(raw).strip() == "":
        return DEFAULT_LANG
    key = str(raw).strip().lower().replace(" ", "")
    mapped = _LANG_ALIASES.get(key)
    if mapped is None:
        raise ValueError(f"不支持的语言：{raw}")
    return mapped


def load_catalog(lang: str) -> dict[str, str]:
    """Load (and cache) one catalog; returns {} if the file is missing or malformed."""
    if lang in _CACHE:
        return _CACHE[lang]
    path = _ASSETS_DIR / f"i18n_{lang}.json"
    data: dict[str, str] = {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data = {str(k): str(v) for k, v in raw.items()}
    except (OSError, ValueError, UnicodeError):
        data = {}
    _CACHE[lang] = data
    return data


def tr(lang: str | None, key: str, **fmt: Any) -> str:
    """Translate `key`; never raises and tolerates mismatched placeholders."""
    try:
        code = normalize_lang(lang)
    except ValueError:
        code = DEFAULT_LANG
    text = load_catalog(code).get(key)
    if text is None and code != DEFAULT_LANG:
        text = load_catalog(DEFAULT_LANG).get(key)
    if text is None:
        return key
    if fmt:
        try:
            return text.format(**fmt)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def catalog_completeness(lang: str) -> dict[str, Any]:
    """Compare a catalog against the default catalog's key set (used by tests/health checks)."""
    base = set(load_catalog(DEFAULT_LANG))
    cur = set(load_catalog(lang))
    return {
        "lang": lang,
        "keys": len(cur),
        "missing": sorted(base - cur),
        "extra": sorted(cur - base),
    }
def runtime_status(lang: str, item: dict) -> str:
    """Missing registry keys and unavailable probes do not establish absence."""
    if item.get("status") in ("unknown", "unavailable", "skipped", "error") or item.get("installed") is None:
        return tr(lang, "common.unknown")
    return tr(lang, "common.installed" if item["installed"] else "common.not_installed")
