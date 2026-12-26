"""Read one explicitly selected local summary. No directory discovery or persistence."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from scripts.diagnosis_summary import validate_summary
from scripts.validate import ValidationError, validate_output_target

MAX_BYTES = 32 * 1024


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate key")
    return values


def load_summary(path: Path | str, *, game_root=None, steam_libraries=None):
    # Reuse all protected-root and link checks, permitting an existing input only.
    try:
        file = validate_output_target(str(path), game_root=game_root, steam_libraries=steam_libraries,
                                      force=True, fmt="summary", local_appdata=os.environ.get("LOCALAPPDATA"))
        meta = file.lstat()
        if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or not 0 < meta.st_size <= MAX_BYTES:
            raise ValueError("invalid file")
        with open(file, "rb") as stream:
            actual = os.fstat(stream.fileno())
            if not os.path.samestat(meta, actual):
                raise ValueError("file changed")
            data = stream.read(MAX_BYTES + 1)
        if not 0 < len(data) <= MAX_BYTES:
            raise ValueError("invalid length")
        return validate_summary(json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique))
    except (ValidationError, OSError, TypeError, ValueError, OverflowError, RecursionError):
        raise ValidationError("无法对比。请选择本工具导出的脱敏摘要（本机普通 JSON 文件，不超过 32 KB），不要选择完整报告或链接。") from None
