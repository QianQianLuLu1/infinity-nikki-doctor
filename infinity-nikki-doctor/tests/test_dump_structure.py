"""Tests for bounded MINIDUMP structure parsing (M3/T4)."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from scripts.collect_dump_structure import parse_minidump_file, summarize_dump_files

MEMORY_SENTINEL = b"SENTINEL_MEMORY_CONTENT_MUST_NEVER_BE_READ"


def build_minidump(
    modules: tuple[str, ...] = ("X6Game-Win64-Shipping.exe", "nvwgf2umx.dll"),
    exc_code: int = 0xC0000005,
    arch: int = 9,
    threads: int = 12,
    memory: bool = True,
    signature: bytes = b"MDMP",
) -> bytes:
    n = 5 + (1 if memory else 0)
    dir_size = 12 * n
    blobs: list[tuple[int, bytes]] = []

    module_count = len(modules)
    mod_list = bytearray(struct.pack("<I", module_count))
    mod_list += b"\x00" * (108 * module_count)
    blobs.append((4, bytes(mod_list)))
    blobs.append((6, struct.pack("<IIIIQQII", 1234, 0, exc_code, 0, 0, 0x7FF000001234, 0, 0)))
    blobs.append((7, struct.pack("<HHHBBIIIIIHH", arch, 6, 1, 16, 1, 10, 0, 19045, 2, 0, 0, 0)))
    blobs.append((15, struct.pack("<IIIIII", 24, 0, 4321, 1766000000, 0, 0)))
    blobs.append((3, struct.pack("<I", threads) + b"\x00" * (48 * threads)))
    if memory:
        blobs.append((5, MEMORY_SENTINEL + b"\x00" * 64))

    body_wo_names = b"".join(b for _, b in blobs)
    names_rva_base = 32 + dir_size + len(body_wo_names)
    names = bytearray()
    name_rvas: list[int] = []
    for name in modules:
        name_rvas.append(names_rva_base + len(names))
        utf = name.encode("utf-16-le")
        names += struct.pack("<I", len(utf)) + utf

    patched = bytearray(mod_list)
    for idx, name_rva in enumerate(name_rvas):
        offset = 4 + idx * 108
        entry = struct.pack("<QIIII", 0x140000000 + idx * 0x100000, 0x100000, 0, 0, name_rva)
        patched[offset:offset + 24] = entry
    blobs[0] = (4, bytes(patched))

    directory = bytearray()
    cursor = 32 + dir_size
    payload = bytearray()
    for stream_type, blob in blobs:
        directory += struct.pack("<III", stream_type, len(blob), cursor + len(payload))
        payload += blob
    payload += names

    header = struct.pack("<4sIIIIIQ", signature, 0xA793, n, 32, 0, 1766000000, 0)
    return bytes(header + directory + payload)


class TestParseMinidump(unittest.TestCase):
    def _write(self, td: str, data: bytes, name: str = "UECC-test.dmp") -> Path:
        p = Path(td) / name
        p.write_bytes(data)
        return p

    def test_normal_dump_extracts_structure_only(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, build_minidump())
            res = parse_minidump_file(p)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["module_count"], 2)
        self.assertIn("X6Game-Win64-Shipping.exe", res["top_modules"])
        self.assertEqual(res["exception_code"], "0xC0000005")
        self.assertIn("ACCESS_VIOLATION", res["exception_name"])
        self.assertEqual(res["arch"], "AMD64 (x64)")
        self.assertEqual(res["os_build"], 19045)
        self.assertEqual(res["thread_count"], 12)
        self.assertTrue(res["has_memory_stream"])
        self.assertNotIn("SENTINEL_MEMORY_CONTENT_MUST_NEVER_BE_READ", repr(res))

    def test_non_minidump_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, build_minidump(signature=b"XXXX"))
            res = parse_minidump_file(p)
        self.assertEqual(res["status"], "not_minidump")

    def test_truncated_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, build_minidump()[:20])
            res = parse_minidump_file(p)
        self.assertEqual(res["status"], "truncated")

    def test_directory_rva_out_of_range(self):
        with tempfile.TemporaryDirectory() as td:
            header = struct.pack("<4sIIIIIQ", b"MDMP", 0xA793, 5, 10_000, 0, 0, 0)
            p = self._write(td, header + b"\x00" * 64)
            res = parse_minidump_file(p)
        self.assertEqual(res["status"], "rva_out_of_range")

    def test_missing_file_and_oversize_cap(self):
        with tempfile.TemporaryDirectory() as td:
            res = parse_minidump_file(Path(td) / "nope.dmp")
        self.assertEqual(res["status"], "not_found")

    def test_no_memory_stream_is_false(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, build_minidump(memory=False))
            res = parse_minidump_file(p)
        self.assertEqual(res["status"], "ok")
        self.assertFalse(res["has_memory_stream"])

    def test_unknown_exception_code_is_reported_without_name(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, build_minidump(exc_code=0x12345678))
            res = parse_minidump_file(p)
        self.assertEqual(res["exception_code"], "0x12345678")
        self.assertIsNone(res["exception_name"])


class TestSummarizeDumps(unittest.TestCase):
    def test_mixed_valid_and_invalid_files(self):
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "UECC-good.dmp"
            bad = Path(td) / "UECC-bad.dmp"
            good.write_bytes(build_minidump())
            bad.write_bytes(b"NOTMDMP!" * 16)
            res = summarize_dump_files([
                {"path": str(good), "size_bytes": good.stat().st_size, "mtime_utc": "2026-12-24T10:00:00Z"},
                {"path": str(bad), "size_bytes": bad.stat().st_size, "mtime_utc": "2026-12-25T10:00:00Z"},
            ])
        self.assertEqual(res["parsed_count"], 1)
        self.assertEqual(res["rejected_count"], 1)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["rejected"][0]["status"], "not_minidump")

    def test_empty_input(self):
        res = summarize_dump_files([])
        self.assertEqual(res["status"], "not_found")
        self.assertEqual(res["parsed_count"], 0)

    def test_newest_six_only(self):
        with tempfile.TemporaryDirectory() as td:
            entries = []
            for i in range(8):
                p = Path(td) / f"d{i}.dmp"
                p.write_bytes(build_minidump())
                entries.append({"path": str(p), "size_bytes": p.stat().st_size, "mtime_utc": f"2026-12-{10+i:02d}T00:00:00Z"})
            res = summarize_dump_files(entries)
        self.assertEqual(res["scanned_count"], 6)
        self.assertEqual(res["parsed_count"], 6)


if __name__ == "__main__":
    unittest.main()