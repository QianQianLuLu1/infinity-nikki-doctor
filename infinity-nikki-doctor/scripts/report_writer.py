"""Report export writer for run_diagnosis.py and M1 clean_cache.py.

Export already-redacted content from the CLI (--output) or a reviewed delivery.
It re-validates all path safety rules immediately before opening, uses atomic
exclusive creation ('x') unless --force is explicitly supplied, never creates
parent directories, and never writes side files (logs, manifests, backups, caches).

Scope note (M1): dedicated cache backup and rollback implementation files live under
`scripts/clean_backup.py` (verified backups + exclusive `manifest.json`/`audit_log.json`)
and `scripts/clean_restore.py` (pure additive file restoration into allowlisted cache
roots). Those backup/restore duties are intentionally separate from report
export so report exporting never creates folders or touches cache payloads.
"""

from __future__ import annotations

import os
from pathlib import Path

from scripts.validate import OUTPUT_SUFFIX_BY_FORMAT, ValidationError, validate_output_target


def write_report_file(
    target: Path | str,
    content: str,
    force: bool = False,
    game_root: Path | str | None = None,
    steam_libraries: list[str] | None = None,
    local_appdata: str | Path | None = None,
    fmt: str = "markdown",
) -> Path:
    """Validate and write one UTF-8 report file (Markdown or HTML); return the resolved path."""
    if fmt not in OUTPUT_SUFFIX_BY_FORMAT:
        raise ValidationError("只能导出报告或脱敏摘要")
    if fmt == "summary" and force:
        raise ValidationError("脱敏摘要只能写入新文件")
    validated = validate_output_target(
        str(target),
        game_root=game_root,
        steam_libraries=steam_libraries,
        force=force,
        no_redact=False,
        local_appdata=local_appdata,
        fmt=fmt,
    )
    mode = "w" if force else "x"
    with open(validated, mode=mode, encoding="utf-8", newline="\n") as fh:
        fh.write(content)
        if not content.endswith("\n"):
            fh.write("\n")
    return validated


def export_delivery(report: dict, target: Path | str, *, game_root=None, steam_libraries=None) -> Path:
    """Save a reviewed plan or its separate result. Never overwrite an earlier edition."""
    from scripts.report_html_report import render_html_report
    from scripts.report_redact import Redactor

    if (report.get("redaction") or {}).get("applied") is not True:
        raise ValidationError("需先取得已脱敏的诊断报告")
    local = os.environ.get("LOCALAPPDATA") or ""
    safe = Redactor(game_root=game_root, steam_libraries=steam_libraries, local_appdata=local).redact_data(report)
    return write_report_file(target, render_html_report(safe), game_root=game_root,
                             steam_libraries=steam_libraries, local_appdata=local, fmt="html")


def export_summary(report: dict, target: Path | str, *, game_root=None, steam_libraries=None) -> Path:
    """Call only for a new, explicitly requested summary. Ignore every old authorization."""
    import json
    from scripts.collect_summary import MAX_BYTES
    from scripts.diagnosis_summary import build_summary
    payload = json.dumps(build_summary(report), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(payload.encode("utf-8")) + 1 > MAX_BYTES:
        raise ValidationError("摘要超出 32 KB，未写入文件")
    return write_report_file(target, payload,
                             game_root=game_root, steam_libraries=steam_libraries,
                             local_appdata=os.environ.get("LOCALAPPDATA"), fmt="summary")
