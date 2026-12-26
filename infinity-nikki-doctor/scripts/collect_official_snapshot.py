"""Read-only loader for the agent-provided official verification snapshot JSON.

The executing AI Agent performs web retrieval with its own host tools and writes the
snapshot outside the Skill root; this module only reads and structurally checks it.
It never performs network requests and never writes to disk (red-line AST compliant).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.validate import ValidationError

EXPECTED_SNAPSHOT_SCHEMA = "official_snapshot.v1"


def load_official_snapshot(path: Path) -> dict[str, Any]:
    """Load a validated-suffix .json snapshot and check top-level schema fields."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValidationError(f"--official-snapshot 读取失败（{type(exc).__name__}）") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError("--official-snapshot 不是合法的 JSON 文件") from exc
    if not isinstance(data, dict):
        raise ValidationError("--official-snapshot JSON 顶层必须是对象（dict）")
    if data.get("schema_version") != EXPECTED_SNAPSHOT_SCHEMA:
        raise ValidationError(
            f"--official-snapshot 的 schema_version 必须为 {EXPECTED_SNAPSHOT_SCHEMA}"
        )
    return data
