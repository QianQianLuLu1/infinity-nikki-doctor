"""Bounded, read-only MINIDUMP structure parsing (M3/T4).

Reuse over reinvention: the on-disk layout follows Microsoft's `MINIDUMP_HEADER` /
`MINIDUMP_DIRECTORY` / `MINIDUMP_MODULE_LIST` / `MINIDUMP_EXCEPTION_STREAM` /
`MINIDUMP_SYSTEM_INFO` / `MINIDUMP_MISC_INFO` definitions, with the same field order used
by Breakpad's `minidump.h` and Mozilla's `minidump-rs`. We implement the minimum subset in
stdlib `struct` instead of adding a PyPI dependency.

Hard boundaries:
- Header + directory + a few small streams only (per-stream and total byte caps).
- `MemoryListStream` / `Memory64ListStream` / thread contexts are **counted, never read**,
  so no game or process memory content is ever extracted.
- No debugger attach, no symbol resolution, no writes. Unparsable files are rejected and
  reported, never raised.
"""

from __future__ import annotations

import datetime as _dt
import struct
from pathlib import Path
from typing import Any

from scripts.validate import is_reparse_or_link

MAX_FILES = 6
MAX_DIRECTORY_ENTRIES = 512
MAX_STREAMS_DECLARED = 4096
MAX_MODULES = 256
MAX_STREAM_BYTES = 4 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024

_HEADER = struct.Struct("<4sIIIIIQ")          # MINIDUMP_HEADER, 32 bytes
_DIRECTORY = struct.Struct("<III")            # MINIDUMP_DIRECTORY, 12 bytes
_MODULE_HEAD = struct.Struct("<QIIII")        # up to ModuleNameRva, 24 bytes
_STRING_HEAD = struct.Struct("<I")
_EXCEPTION_HEAD = struct.Struct("<IIIIQQII")  # up to ExceptionInformation[0], 40 bytes
_SYSTEM_INFO = struct.Struct("<HHHBBIIIIIHH")  # 32 bytes
_MISC_INFO = struct.Struct("<IIIIII")         # 24 bytes

STREAM_THREAD_LIST = 3
STREAM_MODULE_LIST = 4
STREAM_MEMORY_LIST = 5
STREAM_EXCEPTION = 6
STREAM_SYSTEM_INFO = 7
STREAM_MEMORY_64_LIST = 9
STREAM_MISC_INFO = 15

_ARCH_LABELS = {
    0: "x86",
    5: "ARM",
    6: "IA64",
    9: "AMD64 (x64)",
    12: "ARM64",
}

_EXCEPTION_NAMES = {
    0x80000003: "STATUS_BREAKPOINT",
    0x80000002: "STATUS_DATATYPE_MISALIGNMENT",
    0xC0000005: "STATUS_ACCESS_VIOLATION（访问冲突）",
    0xC000001D: "STATUS_ILLEGAL_INSTRUCTION（非法指令）",
    0xC0000094: "STATUS_INTEGER_DIVIDE_BY_ZERO",
    0xC00000FD: "STATUS_STACK_OVERFLOW（栈溢出）",
    0xC0000374: "STATUS_HEAP_CORRUPTION（堆损坏）",
    0xC0000409: "STATUS_STACK_BUFFER_OVERRUN / fail-fast",
    0xC0000420: "STATUS_ASSERTION_FAILURE",
    0xC0000135: "STATUS_DLL_NOT_FOUND（DLL 缺失）",
    0xC0000139: "STATUS_ENTRYPOINT_NOT_FOUND（入口点缺失）",
    0xC000007B: "STATUS_INVALID_IMAGE_FORMAT（位数错配）",
    0xE06D7363: "C++ EH exception（MSVC throw）",
}

_REJECT_NOT_MINIDUMP = "not_minidump"
_REJECT_TRUNCATED = "truncated"
_REJECT_RVA_OUT_OF_RANGE = "rva_out_of_range"
_REJECT_TOO_MANY_ENTRIES = "directory_too_large"
_REJECT_TOO_LARGE = "file_too_large"


class _Reader:
    """Bounded random-access reader over an already-opened file handle."""

    def __init__(self, fh, size: int):
        self._fh = fh
        self._size = size

    @property
    def size(self) -> int:
        return self._size

    def read_at(self, rva: int, length: int) -> bytes | None:
        if rva < 0 or length < 0:
            return None
        if rva + length > self._size:
            return None
        try:
            self._fh.seek(rva)
            data = self._fh.read(length)
        except OSError:
            return None
        if len(data) != length:
            return None
        return data


def _read_minidump_string(reader: _Reader, rva: int) -> str | None:
    head = reader.read_at(rva, _STRING_HEAD.size)
    if not head:
        return None
    (length,) = _STRING_HEAD.unpack(head)
    if length <= 0 or length > 2048 or length % 2:
        return None
    raw = reader.read_at(rva + _STRING_HEAD.size, length)
    if raw is None:
        return None
    return raw.decode("utf-16-le", errors="replace").strip("\x00").strip()


def _module_basename(name: str | None) -> str | None:
    if not name:
        return None
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not base or len(base) > 96:
        return None
    return base


def _parse_modules(reader: _Reader, stream_rva: int, stream_size: int) -> tuple[int, list[str]]:
    head = reader.read_at(stream_rva, 4)
    if not head:
        return 0, []
    (count,) = struct.unpack("<I", head)
    if count < 0 or count > 20000:
        return 0, []
    usable = min(count, MAX_MODULES, max(0, (stream_size - 4) // 108))
    names: list[str] = []
    for idx in range(usable):
        entry_rva = stream_rva + 4 + idx * 108
        raw = reader.read_at(entry_rva, _MODULE_HEAD.size)
        if raw is None:
            break
        _base, _size, _checksum, _ts, name_rva = _MODULE_HEAD.unpack(raw)
        base = _module_basename(_read_minidump_string(reader, name_rva))
        if base and base not in names:
            names.append(base)
    return int(count), names


def _parse_exception(reader: _Reader, stream_rva: int) -> dict[str, Any]:
    raw = reader.read_at(stream_rva, _EXCEPTION_HEAD.size)
    if raw is None:
        return {}
    _thread_id, _align, code, flags, _record, address, _nparams, _info0 = _EXCEPTION_HEAD.unpack(raw)
    return {
        "exception_code": f"0x{code:08X}",
        "exception_name": _EXCEPTION_NAMES.get(code),
        "exception_flags": flags,
        "exception_address": f"0x{address:016X}",
    }


def _parse_system_info(reader: _Reader, stream_rva: int) -> dict[str, Any]:
    raw = reader.read_at(stream_rva, _SYSTEM_INFO.size)
    if raw is None:
        return {}
    (arch, _level, _revision, nproc, _product, major, minor, build, _platform, _csd, _suite, _res) = _SYSTEM_INFO.unpack(raw)
    return {
        "arch": _ARCH_LABELS.get(arch, f"unknown({arch})"),
        "os_version": f"{major}.{minor}.{build}",
        "os_build": build,
        "processor_count": nproc,
    }


def _parse_misc_info(reader: _Reader, stream_rva: int) -> dict[str, Any]:
    raw = reader.read_at(stream_rva, _MISC_INFO.size)
    if raw is None:
        return {}
    size_of_info, _flags, pid, create_time, _user, _kernel = _MISC_INFO.unpack(raw)
    out: dict[str, Any] = {"process_id_present": bool(pid), "misc_info_size": size_of_info}
    if create_time:
        try:
            out["process_create_time_utc"] = _dt.datetime.fromtimestamp(
                int(create_time), tz=_dt.timezone.utc
            ).isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            pass
    return out


def _parse_thread_count(reader: _Reader, stream_rva: int, stream_size: int) -> int:
    head = reader.read_at(stream_rva, 4)
    if not head:
        return 0
    (count,) = struct.unpack("<I", head)
    if count < 0:
        return 0
    # MINIDUMP_THREAD is 48 bytes; trust the smaller of declared count and stream capacity.
    capacity = max(0, (stream_size - 4) // 48)
    return int(min(count, capacity, 4096))


def parse_minidump_file(path: str | Path) -> dict[str, Any]:
    """Parse one .dmp's structural metadata. Returns `{status: ...}` and never raises."""
    p = Path(path)
    try:
        st = p.lstat()
    except OSError:
        return {"status": "not_found"}
    if is_reparse_or_link(p):
        return {"status": "skipped_link"}
    if st.st_size > MAX_FILE_BYTES:
        return {"status": _REJECT_TOO_LARGE, "size_bytes": int(st.st_size)}
    if st.st_size < _HEADER.size:
        return {"status": _REJECT_TRUNCATED, "size_bytes": int(st.st_size)}

    try:
        with open(p, "rb") as fh:
            reader = _Reader(fh, int(st.st_size))
            header = reader.read_at(0, _HEADER.size)
            if header is None:
                return {"status": _REJECT_TRUNCATED, "size_bytes": int(st.st_size)}
            signature, _version, nstreams, dir_rva, _checksum, timestamp, _flags = _HEADER.unpack(header)
            if signature != b"MDMP":
                return {"status": _REJECT_NOT_MINIDUMP, "size_bytes": int(st.st_size)}
            if nstreams > MAX_STREAMS_DECLARED:
                return {"status": _REJECT_TOO_MANY_ENTRIES, "size_bytes": int(st.st_size)}

            n_entries = min(int(nstreams), MAX_DIRECTORY_ENTRIES)
            dir_bytes = reader.read_at(dir_rva, n_entries * _DIRECTORY.size)
            if dir_bytes is None:
                return {"status": _REJECT_RVA_OUT_OF_RANGE, "size_bytes": int(st.st_size)}

            result: dict[str, Any] = {
                "status": "ok",
                "size_bytes": int(st.st_size),
                "stream_count": int(nstreams),
                "directory_entries_read": n_entries,
                "has_memory_stream": False,
                "module_count": 0,
                "top_modules": [],
                "thread_count": 0,
                "exception_code": None,
                "exception_name": None,
            }
            if timestamp:
                try:
                    result["dump_time_utc"] = _dt.datetime.fromtimestamp(
                        int(timestamp), tz=_dt.timezone.utc
                    ).isoformat(timespec="seconds")
                except (OverflowError, OSError, ValueError):
                    pass

            for idx in range(n_entries):
                chunk = dir_bytes[idx * 12:(idx + 1) * 12]
                if len(chunk) != 12:
                    break
                stream_type, data_size, rva = _DIRECTORY.unpack(chunk)
                if data_size > MAX_STREAM_BYTES and stream_type not in (STREAM_MEMORY_LIST, STREAM_MEMORY_64_LIST):
                    continue
                if stream_type == STREAM_MODULE_LIST:
                    count, names = _parse_modules(reader, rva, min(data_size, MAX_STREAM_BYTES))
                    result["module_count"] = count
                    result["top_modules"] = names[:6]
                elif stream_type == STREAM_EXCEPTION:
                    result.update({k: v for k, v in _parse_exception(reader, rva).items() if v is not None})
                elif stream_type == STREAM_SYSTEM_INFO:
                    result.update({k: v for k, v in _parse_system_info(reader, rva).items() if v is not None})
                elif stream_type == STREAM_MISC_INFO:
                    result.update({k: v for k, v in _parse_misc_info(reader, rva).items() if v is not None})
                elif stream_type == STREAM_THREAD_LIST:
                    result["thread_count"] = _parse_thread_count(reader, rva, data_size)
                elif stream_type in (STREAM_MEMORY_LIST, STREAM_MEMORY_64_LIST):
                    # Present but intentionally never read: no memory contents extracted.
                    result["has_memory_stream"] = True
            return result
    except (OSError, struct.error, ValueError):
        return {"status": "read_error", "size_bytes": int(getattr(st, "st_size", 0) or 0)}


def _size_mb(size_bytes: Any) -> float:
    try:
        return round(int(size_bytes) / (1024 * 1024), 2)
    except (TypeError, ValueError):
        return 0.0


def summarize_dump_files(dumps: list[dict[str, Any]] | None, max_files: int = MAX_FILES) -> dict[str, Any]:
    """Parse the newest few dumps and summarize; unparsable entries are counted, not raised."""
    entries = [d for d in (dumps or []) if isinstance(d, dict) and d.get("path")]
    entries.sort(key=lambda d: str(d.get("mtime_utc") or ""), reverse=True)
    selected = entries[: max(1, min(int(max_files), MAX_FILES))]
    items: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for entry in selected:
        parsed = parse_minidump_file(str(entry["path"]))
        status = str(parsed.get("status") or "read_error")
        if status != "ok":
            rejected.append({
                "file_hint": Path(str(entry["path"])).name,
                "status": status,
                "size_mb": _size_mb(entry.get("size_bytes")),
            })
            continue
        item = {
            "file_hint": Path(str(entry["path"])).name,
            "size_mb": _size_mb(parsed.get("size_bytes")),
            "arch": parsed.get("arch"),
            "os_build": parsed.get("os_build"),
            "exception_code": parsed.get("exception_code"),
            "exception_name": parsed.get("exception_name"),
            "module_count": parsed.get("module_count", 0),
            "top_modules": parsed.get("top_modules", []),
            "thread_count": parsed.get("thread_count", 0),
            "has_memory_stream": bool(parsed.get("has_memory_stream")),
            "dump_time_utc": parsed.get("dump_time_utc"),
        }
        items.append(item)

    return {
        "parsed_count": len(items),
        "rejected_count": len(rejected),
        "scanned_count": len(selected),
        "items": items,
        "rejected": rejected,
        "status": "ok" if items else ("partial" if rejected else "not_found"),
        "note": (
            "仅解析 MINIDUMP 头部/目录/模块表/异常流/系统信息流等小结构；"
            "MemoryList/Memory64List 只标记存在、绝不读取内存内容；不附加调试器、不解析符号。"
        ),
    }