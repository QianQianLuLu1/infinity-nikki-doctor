"""Read-only loader for the tier map asset (`assets/tier_map.json`).

Why this is a `collect_` module and not a `parse_` one: the red-line AST audit requires every
`scripts/parse_*.py` module to be a pure function with no filesystem I/O. Parsing logic stays
pure; only this loader touches disk.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_TIER_MAP_PATH = Path(__file__).resolve().parents[1] / "assets" / "tier_map.json"
_CACHE: dict[str, Any] | None = None


def load_tier_map(force_reload: bool = False) -> dict[str, Any]:
    """Load (and cache) the tier map; a missing or malformed file degrades to an empty map."""
    global _CACHE
    if _CACHE is not None and not force_reload:
        return _CACHE
    try:
        doc = json.loads(_TIER_MAP_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    for field in ("tiers", "scale_keys"):
        items = doc.get(field)
        doc[field] = [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
    for field in ("level_labels", "gpu_reference"):
        if not isinstance(doc.get(field), dict):
            doc[field] = {}
    _CACHE = doc
    return doc


def load_official_links() -> dict[str, Any]:
    path = _TIER_MAP_PATH.with_name("official_links.json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
