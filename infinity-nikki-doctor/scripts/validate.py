"""CLI argument and path-safety validation (pure logic, zero side effects)."""

from __future__ import annotations

import os
import stat as stat_module
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

# Exact directory segment names associated with anti-cheat systems.
# Any path containing these segments is refused for both input probing and output writing.
PROTECTED_AC_SEGMENTS = frozenset({
    "easyanticheat",
    "battleye",
    "beservice",
    "anticheat",
    "anti-cheat",
})

# Substrings matched inside a single path segment (defensive variants).
PROTECTED_AC_SUBSTRINGS = (
    "easyanticheat",
    "battleye",
    "xigncode",
)


class ValidationError(Exception):
    """Raised when user-supplied parameters violate safety or format rules."""


def validate_incident_at(raw: str | None) -> str | None:
    """A user-specified incident needs an explicit offset to match local and UTC logs."""
    if raw is None:
        return None
    try:
        value = raw.strip()
        timestamp = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        if timestamp.tzinfo is None or len(value) < 16 or value[10] != "T":
            raise ValueError
        return timestamp.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, AttributeError):
        raise ValidationError("--incident-at 需要含时区的 ISO 时间，例如 2026-12-24T20:07:12+08:00") from None


def is_protected_dirname(name: str) -> bool:
    """Return True if a single directory/file name belongs to protected anti-cheat paths."""
    if not name:
        return False
    low = name.strip().lower()
    if low in PROTECTED_AC_SEGMENTS:
        return True
    return any(sub in low for sub in PROTECTED_AC_SUBSTRINGS)


def is_protected_path(path: str | Path) -> tuple[bool, str]:
    """Check all segments of a path against anti-cheat directory protection rules."""
    try:
        parts = Path(path).parts
    except (TypeError, ValueError):
        return True, "路径格式无效"
    for part in parts:
        seg = part.rstrip(":\\/")
        if is_protected_dirname(seg):
            return True, f"路径包含受保护目录段，按合规红线拒绝访问"
    return False, ""


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def is_within(child: Path, parent: Path) -> bool:
    """Case-insensitive containment check for Windows paths."""
    try:
        child_norm = Path(os.path.normcase(str(child)))
        parent_norm = Path(os.path.normcase(str(parent)))
        return child_norm == parent_norm or child_norm.is_relative_to(parent_norm)
    except (OSError, ValueError):
        return False


def local_path(raw: str) -> Path:
    """Reject explicit network shares and device paths before the first filesystem lookup."""
    path = Path(raw).expanduser()
    if any(value.replace("\\", "/").startswith("//") for value in (raw, str(path))):
        raise ValidationError("仅支持本机文件和目录，不接受共享路径或设备路径")
    return path


def validate_game_path(raw: str) -> Path:
    """Validate --game-path and normalize an X6Game folder to its install root."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("--game-path 不能为空")
    if "\x00" in raw or _has_control_chars(raw):
        raise ValidationError("--game-path 不能包含控制字符")

    protected, reason = is_protected_path(raw)
    if protected:
        raise ValidationError(f"--game-path 被拒绝：{reason}")

    try:
        resolved = local_path(raw).resolve()
    except (OSError, RuntimeError) as exc:
        raise ValidationError("--game-path 路径解析失败") from exc

    if not resolved.exists():
        raise ValidationError("--game-path 指向的目录不存在")
    if not resolved.is_dir():
        raise ValidationError("--game-path 必须指向目录，不能是文件")

    if resolved.name.lower() == "x6game":
        parent = resolved.parent
        protected_parent, reason = is_protected_path(parent)
        if protected_parent:
            raise ValidationError(f"--game-path 被拒绝：{reason}")
        resolved = parent

    return resolved


def build_forbidden_output_roots(
    game_root: Path | str | None = None,
    steam_libraries: Iterable[str | Path] | None = None,
    local_appdata: str | Path | None = None,
) -> list[tuple[Path, str]]:
    """Collect directory roots where writing a report file is forbidden."""
    roots: list[tuple[Path, str]] = []

    def _add(p: Path, label: str) -> None:
        resolved = p.resolve()
        roots.append((resolved, label))

    if game_root:
        gr = Path(game_root)
        _add(gr, "游戏安装目录")
        _add(gr / "X6Game", "游戏 X6Game 目录")

    for lib in steam_libraries or []:
        if lib:
            _add(Path(lib) / "steamapps", "Steam 库 steamapps 目录")

    la = Path(local_appdata) if local_appdata else Path(
        os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
    )
    for sub in CLEAN_WHITELIST:
        _add(la / sub, "通用着色器缓存目录")

    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    _add(system_root, "Windows 系统目录")
    return roots


def validate_output_target(
    raw: str,
    game_root: Path | str | None = None,
    steam_libraries: Iterable[str | Path] | None = None,
    force: bool = False,
    no_redact: bool = False,
    local_appdata: str | Path | None = None,
    fmt: str = "markdown",
) -> Path:
    """Validate --output path against overwrite, directory, and redaction rules."""
    if no_redact:
        raise ValidationError("--no-redact 不允许与 --output 同时使用（导出的报告必须脱敏）")
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("--output 不能为空")
    if "\x00" in raw or _has_control_chars(raw):
        raise ValidationError("--output 不能包含控制字符")

    candidate = local_path(raw)
    if fmt in ("summary", "monitor"):
        if (is_protected_path(candidate)[0]
                or any(":" in part for part in candidate.parts if part != candidate.anchor)
                or ".." in candidate.parts):
            raise ValidationError("摘要请使用本机普通目录下的 JSON 文件")
        if any(is_reparse_or_link(directory) for directory in reversed(candidate.absolute().parents)):
            raise ValidationError("摘要目录不存在或经过链接，请使用已存在的普通目录")
        if candidate.is_symlink() or (candidate.exists() and is_reparse_or_link(candidate)):
            raise ValidationError("摘要不能使用链接或重解析点")
    expected_suffix = OUTPUT_SUFFIX_BY_FORMAT.get(fmt, ".md")
    if fmt == "monitor" and candidate.suffix.lower() in {".csv", ".json"}:
        expected_suffix = candidate.suffix.lower()
    elif fmt == "monitor":
        raise ValidationError("请选择 CSV 或 JSON 监测记录")
    if candidate.suffix.lower() != expected_suffix:
        raise ValidationError(f"--format {fmt} 时 --output 文件后缀必须是 {expected_suffix}")

    try:
        resolved = candidate.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValidationError("--output 路径解析失败") from exc

    protected, reason = is_protected_path(resolved)
    if protected:
        raise ValidationError(f"--output 被拒绝：{reason}")

    for part in resolved.parts:
        seg = part.rstrip(":\\/").lower()
        if seg in ("x6game", "steamapps"):
            raise ValidationError("--output 不能写入包含 X6Game 或 steamapps 目录段的游戏/Steam 目录内")

    parent = resolved.parent
    if not parent.exists() or not parent.is_dir():
        raise ValidationError("--output 的父目录必须已经存在且为目录，脚本不会自动创建目录")

    forbidden_roots = build_forbidden_output_roots(game_root, steam_libraries, local_appdata)
    for root_path, label in forbidden_roots:
        if is_within(resolved, root_path):
            raise ValidationError(f"--output 不能写入{label}内")

    if resolved.exists():
        if not resolved.is_file() or resolved.lstat().st_nlink != 1 or is_reparse_or_link(candidate):
            raise ValidationError("--output 已存在且不是独立的普通文件")
        if not force:
            if fmt == "summary":
                raise ValidationError("摘要文件已存在，请指定新文件名，不会覆盖旧摘要")
            raise ValidationError("--output 目标文件已存在；如确认覆盖请显式添加 --force")

    return resolved


def validate_format_and_redact(fmt: str, output: str | None, no_redact: bool) -> None:
    """Validate cross-parameter constraints for format, output, and redaction."""
    if fmt not in ("markdown", "json", "html"):
        raise ValidationError(f"不支持的输出格式：{fmt}")
    if no_redact and fmt != "json":
        raise ValidationError("--no-redact 仅允许与 --format json 一起使用；Markdown/HTML 报告始终强制脱敏")
    if no_redact and output:
        raise ValidationError("--no-redact 不允许与 --output 同时使用")


def validate_lang(raw: str | None) -> str:
    """Validate --lang (zh / zh-CN / zh-hans / en / en-US ...), normalized to a catalog code."""
    from scripts.report_i18n import normalize_lang

    try:
        return normalize_lang(raw)
    except ValueError as exc:
        raise ValidationError(f"--lang 取值无效：{raw}；可选 zh-CN / en") from exc


def validate_deep_seconds(value: int | str | None) -> int:
    """Validate --deep-seconds (integer 1..15, default 5)."""
    if value is None:
        return 5
    if isinstance(value, bool):
        raise ValidationError("--deep-seconds 必须是 1-15 之间的整数")
    try:
        n = int(str(value).strip()) if isinstance(value, str) else int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError("--deep-seconds 必须是 1-15 之间的整数") from exc
    if n < 1 or n > 15:
        raise ValidationError("--deep-seconds 必须在 1 到 15 秒之间（深挖采样为短时只读采样）")
    return n


# ---------------------------------------------------------------------------
# M1 + M2 parameter, backup-directory, manifest, and link safety validation
# ---------------------------------------------------------------------------

_REPARSE_POINT_FLAG = 0x400

# target_rel_posix -> (target_key, group, human_name)
CLEAN_WHITELIST: dict[str, tuple[str, str, str]] = {
    "D3DSCache": ("DirectX:D3DSCache", "DirectX", "DirectX 通用着色器缓存 (D3DSCache)"),
    "NVIDIA/DXCache": ("NVIDIA:DXCache", "NVIDIA", "NVIDIA DirectX 着色器缓存 (DXCache)"),
    "NVIDIA/VkCache": ("NVIDIA:VkCache", "NVIDIA", "NVIDIA Vulkan 着色器缓存 (VkCache)"),
    "NVIDIA/GLCache": ("NVIDIA:GLCache", "NVIDIA", "NVIDIA OpenGL 着色器缓存 (GLCache)"),
    "AMD/DXCache": ("AMD:DXCache", "AMD", "AMD DirectX 着色器缓存 (DXCache)"),
    "AMD/GLCache": ("AMD:GLCache", "AMD", "AMD OpenGL 着色器缓存 (GLCache)"),
    "Intel/ShaderCache": ("Intel:ShaderCache", "Intel", "Intel 着色器缓存 (ShaderCache)"),
}

DEFAULT_CLEAN_GROUPS = ("DirectX", "NVIDIA", "AMD", "Intel")

# Any backup directory path containing these path segments (case-insensitive)
# is refused even if game discovery did not locate the install root.
FORBIDDEN_BACKUP_SEGMENTS = ("x6game", "steamapps")

MANIFEST_MAX_BYTES = 16 * 1024 * 1024

# M3: report format -> required --output suffix.
OUTPUT_SUFFIX_BY_FORMAT = {"markdown": ".md", "json": ".md", "html": ".html", "summary": ".json"}


def is_reparse_or_link(path: Path | str) -> bool:
    """Read-only check for symlink or Windows reparse point (fail closed on OSError)."""
    p = Path(path)
    try:
        st = p.lstat()
    except OSError:
        return True
    if p.is_symlink() or stat_module.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0) or 0
    return bool(attrs & _REPARSE_POINT_FLAG)


def private_folder(name: str, *, create=False) -> Path | None:
    """Resolve a fixed per-user store without following a redirected parent."""
    base = local_path(os.environ.get("LOCALAPPDATA", ""))
    error = "本机存储目录不可用，请检查访问权限，避免使用共享目录或链接。"
    if (name not in ("QualityProfiles", "HealthHistory") or not base.is_absolute()
            or base == base.parent or is_protected_path(base)[0] or any(
                part in (".", "..") or part != part.rstrip(" .") or ":" in part
                or part.casefold() in ("paperbin", "x6game", "steamapps", "windows")
                for part in base.parts[1:])):
        raise ValidationError(error)
    for parent in (*reversed(base.parents), base):
        if is_reparse_or_link(parent) or not parent.is_dir():
            raise ValidationError(error)
    for part in ("NikkiDoctor", name):
        base = base / part
        try:
            base.lstat()
        except FileNotFoundError:
            if not create:
                return None
            base.mkdir(exist_ok=True)
        if is_reparse_or_link(base) or not base.is_dir():
            raise ValidationError(error)
    return base


def validate_crash_days(value: int | str) -> int:
    """Validate --crash-days (integer in 1..90, booleans rejected)."""
    if isinstance(value, bool):
        raise ValidationError("--crash-days 必须是 1-90 之间的整数")
    try:
        if isinstance(value, str):
            s = value.strip()
            if not s or not (s.isdigit() or (s[0] == "-" and s[1:].isdigit())):
                raise ValueError("not an integer")
            n = int(s)
        elif isinstance(value, int):
            n = value
        else:
            raise ValueError("not an integer")
    except (TypeError, ValueError) as exc:
        raise ValidationError("--crash-days 必须是 1-90 之间的整数") from exc
    if n < 1 or n > 90:
        raise ValidationError("--crash-days 必须在 1 到 90 天之间")
    return n


def validate_log_path(raw: str, system_root: str | Path | None = None) -> Path:
    """Validate optional --log-path: existing plain dir, no AC, outside Windows dir, no links."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("--log-path 不能为空")
    if "\x00" in raw or _has_control_chars(raw):
        raise ValidationError("--log-path 不能包含控制字符")

    protected, reason = is_protected_path(raw)
    if protected:
        raise ValidationError(f"--log-path 被拒绝：{reason}")

    raw_p = local_path(raw)
    if is_reparse_or_link(raw_p):
        raise ValidationError("--log-path 指向不存在的路径或本身是符号链接/Junction（为安全起见不跟随）")

    try:
        resolved = raw_p.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValidationError("--log-path 路径解析失败") from exc

    if not resolved.exists() or not resolved.is_dir():
        raise ValidationError("--log-path 必须指向已经存在的目录")

    protected_r, reason_r = is_protected_path(resolved)
    if protected_r:
        raise ValidationError(f"--log-path 被拒绝：{reason_r}")

    sr = Path(system_root) if system_root is not None else Path(os.environ.get("SystemRoot", r"C:\Windows"))
    try:
        sr_resolved = sr.resolve()
    except (OSError, RuntimeError):
        sr_resolved = sr
    if is_within(resolved, sr_resolved):
        raise ValidationError("--log-path 不允许指向 Windows 系统目录（%SystemRoot%）及其子目录")

    return resolved


def validate_symptom_hint(raw: str) -> str:
    """Validate --symptom-hint (1..200 chars after strip, single-line, no control chars)."""
    if not isinstance(raw, str):
        raise ValidationError("--symptom-hint 必须是字符串")
    stripped = raw.strip()
    if not stripped:
        raise ValidationError("--symptom-hint 不能为空字符串（如不填写请省略该参数）")
    if len(stripped) > 200:
        raise ValidationError("--symptom-hint 长度不能超过 200 个字符")
    if "\x00" in raw or _has_control_chars(raw):
        raise ValidationError("--symptom-hint 不能包含换行、制表符等控制字符")
    return stripped


SYMPTOM_CHOICES = (
    "launch_fail",
    "update_fail",
    "crash_in_play",
    "crash_rt",
    "crash_scene",
    "crash_on_exit",
    "gpu_timeout",
    "app_hang",
    "loading_stall",
    "login_fail", "disconnect", "high_latency",
    "performance",
    "unknown",
)

# Answer keys mirror the question keys declared in scripts/triage_symptom_branches.py.
ANSWER_KEY_MAX = 32
ANSWER_VALUE_MAX = 64
ANSWER_COUNT_MAX = 4


def validate_symptom(raw: str | None) -> str | None:
    """Validate --symptom against the fixed branch vocabulary (None stays None)."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError("--symptom 必须是字符串")
    value = raw.strip().lower()
    if value in ("", "auto"):
        return None
    if value not in SYMPTOM_CHOICES:
        raise ValidationError("--symptom 取值必须是 " + "、".join(SYMPTOM_CHOICES) + " 之一（或 auto 表示自动判断）")
    return value


def validate_answers(raw: str | None) -> dict[str, str]:
    """Validate --answer ``key=value,key=value`` (max 4 pairs, conservative lengths)."""
    if raw is None:
        return {}
    if not isinstance(raw, str):
        raise ValidationError("--answer 必须是字符串")
    out: dict[str, str] = {}
    for chunk in raw.replace("，", ",").split(","):
        piece = chunk.strip()
        if not piece:
            continue
        if "=" not in piece:
            raise ValidationError(f"--answer 的每一项都必须是 键=值 形式，实际收到：{piece}")
        key, value = (p.strip() for p in piece.split("=", 1))
        if not key or not value:
            raise ValidationError(f"--answer 的键和值都不能为空：{piece}")
        if not key.replace("_", "").isalnum() or not key.isascii():
            raise ValidationError(f"--answer 的键只能是英文字母、数字或下划线：{key}")
        if len(key) > ANSWER_KEY_MAX:
            raise ValidationError(f"--answer 的键不能超过 {ANSWER_KEY_MAX} 个字符：{key}")
        if len(value) > ANSWER_VALUE_MAX:
            raise ValidationError(f"--answer 的值不能超过 {ANSWER_VALUE_MAX} 个字符")
        if _has_control_chars(value) or _has_control_chars(key):
            raise ValidationError("--answer 不能包含换行、制表符等控制字符")
        if key in ("network_env", "connection_scope"):
            choices = {"on", "off", "unsure"} if key == "network_env" else {"all", "game", "unsure"}
            if key in out or value not in choices:
                raise ValidationError("网络回答请使用题目提供的选项，不要填写地址、账号或口令")
        out[key] = value
    if len(out) > ANSWER_COUNT_MAX:
        raise ValidationError(f"--answer 一次最多提交 {ANSWER_COUNT_MAX} 组回答")
    return out


def parse_groups_arg(raw: str, allowed: tuple[str, ...] = DEFAULT_CLEAN_GROUPS) -> list[str]:
    """Validate and canonicalize --groups CSV (case-insensitive, deduplicated)."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("--groups 不能为空；合法取值为 " + "、".join(allowed))
    lookup = {a.lower(): a for a in allowed}
    normalized = raw.replace("，", ",")
    tokens = [t.strip() for t in normalized.split(",")]
    selected: set[str] = set()
    for tok in tokens:
        if not tok:
            raise ValidationError("--groups 中存在空分组项，请用逗号分隔合法分组名")
        canon = lookup.get(tok.lower())
        if canon is None:
            raise ValidationError(f"--groups 包含不支持的分组 '{tok}'；合法取值为 " + "、".join(allowed))
        selected.add(canon)
    # Return in canonical order for deterministic summaries and tokens.
    return [a for a in allowed if a in selected]


def _local_backup_path(raw: str) -> Path:
    path = local_path(raw)
    if (".." in path.parts
            or any(":" in part for part in path.parts if part != path.anchor)
            or any(is_reparse_or_link(parent) for parent in reversed(path.absolute().parents))):
        raise ValidationError("备份和清单只支持本机普通目录，不接受链接或共享路径")
    return path


def validate_backup_base_path(
    raw: str,
    game_root: Path | str | None = None,
    steam_libraries: Iterable[str | Path] | None = None,
    local_appdata: str | Path | None = None,
    extra_forbidden_roots: Iterable[tuple[Path | str, str]] | None = None,
) -> Path:
    """Validate --backup-dir base directory for M1 verified backups (zero writes)."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("--backup-dir 不能为空")
    if "\x00" in raw or _has_control_chars(raw):
        raise ValidationError("--backup-dir 不能包含控制字符")

    protected, reason = is_protected_path(raw)
    if protected:
        raise ValidationError(f"--backup-dir 被拒绝：{reason}")

    raw_p = _local_backup_path(raw)
    if is_reparse_or_link(raw_p):
        raise ValidationError("--backup-dir 不存在或本身是符号链接/Junction（拒绝向链接目录写入备份）")

    try:
        resolved = raw_p.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValidationError("--backup-dir 路径解析失败") from exc

    if not resolved.exists() or not resolved.is_dir():
        raise ValidationError("--backup-dir 必须指向已经存在的目录（本工具不自动创建用户指定的父目录）")

    protected_r, reason_r = is_protected_path(resolved)
    if protected_r:
        raise ValidationError(f"--backup-dir 被拒绝：{reason_r}")

    # Segment-level defense in depth against writing into game or Steam folders.
    for part in resolved.parts:
        seg = part.rstrip(":\\/").lower()
        if seg in FORBIDDEN_BACKUP_SEGMENTS:
            raise ValidationError("--backup-dir 路径中包含游戏或 Steam 库目录段（x6game / steamapps），拒绝作为备份目录")

    # Also forbid drive roots themselves (avoid cluttering D:\\ root with backup folders if ambiguous? Allow drive root? Keep root allowed only if user explicitly chooses, but forbid system root via build_forbidden_output_roots).
    forbidden = build_forbidden_output_roots(game_root, steam_libraries, local_appdata)
    for extra in extra_forbidden_roots or []:
        ep, elabel = extra
        forbidden.append((Path(ep).resolve(), elabel))

    for root_path, label in forbidden:
        if is_within(resolved, root_path):
            raise ValidationError(f"--backup-dir 不能位于{label}内")

    if local_appdata:
        la_res = Path(local_appdata).resolve()
        if os.path.normcase(str(resolved)) == os.path.normcase(str(la_res)):
            raise ValidationError("--backup-dir 不能直接等于 %LOCALAPPDATA% 根目录本身，请选择独立的备份目录")

    return resolved


def validate_manifest_file_path(raw: str) -> Path:
    """Validate --manifest path (existing regular non-link manifest.json, size bounded)."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("--manifest 不能为空")
    if "\x00" in raw or _has_control_chars(raw):
        raise ValidationError("--manifest 不能包含控制字符")

    protected, reason = is_protected_path(raw)
    if protected:
        raise ValidationError(f"--manifest 被拒绝：{reason}")

    raw_p = _local_backup_path(raw)
    if is_reparse_or_link(raw_p):
        raise ValidationError("--manifest 不存在或为符号链接/Junction")

    try:
        resolved = raw_p.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValidationError("--manifest 路径解析失败") from exc

    if resolved.name.lower() != "manifest.json":
        raise ValidationError("--manifest 必须指向名为 manifest.json 的清单文件")
    if not resolved.exists() or not resolved.is_file():
        raise ValidationError("--manifest 指向的文件不存在或不是普通文件")

    try:
        meta = resolved.lstat()
        if meta.st_nlink != 1 or meta.st_size == 0:
            raise ValidationError("--manifest 不能为空或硬链接")
        size = meta.st_size
    except OSError as exc:
        raise ValidationError("--manifest 文件读取状态失败") from exc
    if size > MANIFEST_MAX_BYTES:
        raise ValidationError("--manifest 文件体积超出安全上限（16 MB）")
    return resolved


OFFICIAL_SNAPSHOT_MAX_BYTES = 512 * 1024


def validate_official_snapshot_path(raw: str) -> Path:
    """Validate --official-snapshot path: existing plain .json file, non-link, bounded size."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("--official-snapshot 不能为空")
    if "\x00" in raw or _has_control_chars(raw):
        raise ValidationError("--official-snapshot 不能包含控制字符")

    protected, reason = is_protected_path(raw)
    if protected:
        raise ValidationError(f"--official-snapshot 被拒绝：{reason}")

    raw_p = local_path(raw)
    if is_reparse_or_link(raw_p):
        raise ValidationError("--official-snapshot 不存在或本身是符号链接/Junction（不跟随链接）")

    try:
        resolved = raw_p.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValidationError("--official-snapshot 路径解析失败") from exc

    if not resolved.exists() or not resolved.is_file():
        raise ValidationError("--official-snapshot 必须指向已经存在的普通文件")
    if resolved.suffix.lower() != ".json":
        raise ValidationError("--official-snapshot 必须指向 .json 文件")

    protected_r, reason_r = is_protected_path(resolved)
    if protected_r:
        raise ValidationError(f"--official-snapshot 被拒绝：{reason_r}")

    try:
        size = resolved.stat().st_size
    except OSError as exc:
        raise ValidationError("--official-snapshot 文件状态读取失败") from exc
    if size <= 0:
        raise ValidationError("--official-snapshot 文件为空（0 字节）")
    if size > OFFICIAL_SNAPSHOT_MAX_BYTES:
        raise ValidationError("--official-snapshot 文件超过 512 KB 安全上限")
    return resolved
