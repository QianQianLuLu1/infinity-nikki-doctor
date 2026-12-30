"""Privacy redaction for Markdown and JSON outputs (pure functions).

Design goals:
- Remove Windows username, profile paths, computer name, PNP instance serials, SIDs,
  GUIDs, SteamID64, MAC, and network IPs from free text while keeping diagnosis useful.
- Replace game install root with <GAME_ROOT>, Steam libraries with <STEAM_LIB_n>,
  LocalAppData/AppData/UserProfile with environment variable tokens.
- Mask non-ASCII segments ONLY inside file path strings/tokens (never Chinese prose).
- Never mask 4-part GPU driver versions (such as 15.6.5.199) as IP addresses:
  IP redaction is skipped for version/driver_version fields and requires plausible
  non-version context in free text.
"""

from __future__ import annotations

import getpass
import os
import re
from ipaddress import IPv6Address
from pathlib import Path
from typing import Any

_STEAM_ID_RE = re.compile(r"\b7656119\d{10}\b")
_MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
_GUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_SID_RE = re.compile(r"\bS-1-5-21-(?:\d+-){3}\d+\b")
_IPV4_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
# Validate whole candidates so a clock survives and compressed IPv6 is masked in full.
_IPV6_RE = re.compile(r"(?<![a-fA-F0-9:])(?:[a-fA-F0-9]{0,4}:){2,8}[a-fA-F0-9]{0,4}(?![a-fA-F0-9:])")
_HASH_TAG_ID_RE = re.compile(r"#([^\\\s,;]+)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_HEX32_ID_RE = re.compile(r"(?<![0-9A-Za-z])#?[0-9A-Fa-f]{32}(?![0-9A-Za-z])")
_USER_PROFILE_SEG_RE = re.compile(r"([A-Za-z]:[\\/]Users[\\/])([^\\/\s\"'<>|:*?]+)", flags=re.IGNORECASE)

# Windows path substrings embedded in prose (backslash or forward slash, UNC, env/token-prefixed).
_WIN_PATH_IN_TEXT_RE = re.compile(
    r'(?<![A-Za-z0-9_])(?:[A-Za-z]:[\\/]|\\\\|%[A-Z]+%[\\/]|<GAME_ROOT>[\\/]|<STEAM_LIB_\d+>[\\/])'
    r'(?:[^\s"\'<>|:*?\n，。；：、（）【】]|<[A-Za-z_]+>)+'
)
_URL_PROTECT_RE = re.compile(r"https?://[^\s\"'<>，。；、（）【】]+")

_VERSION_KEYS = {
    "driver_version", "os_version", "version", "file_version", "product_version",
    "game_version", "engine_version", "build_version", "driver_version_unified", "driver_version_internal",
}
_PATH_KEYS = {
    "path", "install_dir", "x6game_dir", "exe_key", "steam_libraries",
    "source_path", "log_path", "manifest_path", "backup_root", "report_dir", "target_root",
}


def _mask_ipv6(match: re.Match) -> str:
    value = match.group()
    # C++ qualified symbols such as FPlatformMisc::RequestExit are not IP literals.
    left = match.string[match.start() - 1] if match.start() else ""
    right = match.string[match.end():match.end() + 1]
    if ("::" in value and value.count(":") == 2
            and any(c.isascii() and (c.isalpha() or c == "_") for c in (left, right))):
        return value
    try:
        IPv6Address(value)
    except ValueError:
        return value
    return "<IP>"


def _valid_ipv4(value: str) -> bool:
    parts = value.split(".")
    if len(parts) != 4:
        return False
    for p in parts:
        if not p.isdigit() or not (0 <= int(p) <= 255):
            return False
    # Exclude typical 4-part driver/assembly versions (leading zeros like 01.0 are versions; 0.x.x.x is rare IP here).
    if value.startswith("0."):
        return False
    return True


def _looks_like_path(text: str) -> bool:
    s = text.strip()
    if re.match(r"^[A-Za-z]:[\\/]", s):
        return True
    if s.startswith(("<GAME_ROOT>", "<STEAM_LIB_", "%LOCALAPPDATA%", "%APPDATA%", "%USERPROFILE%", "\\\\")):
        return True
    return False


def _mask_non_ascii_in_path(path_text: str) -> str:
    # Split on both backslash and slash, preserving separators.
    parts = re.split(r"([\\/])", path_text)
    out: list[str] = []
    for seg in parts:
        if not seg or seg in ("\\", "/"):
            out.append(seg)
            continue
        if seg.startswith("<") and seg.endswith(">"):
            out.append(seg)
            continue
        if seg.startswith("%") and seg.endswith("%"):
            out.append(seg)
            continue
        if re.match(r"^[A-Za-z]:$", seg):
            out.append(seg)
            continue
        if any(ord(ch) > 127 for ch in seg):
            out.append("<非ASCII目录>")
        else:
            out.append(seg)
    joined = "".join(out)
    # Collapse repeated <非ASCII目录> separated by a single separator.
    joined = re.sub(r"<非ASCII目录>([\\/])<非ASCII目录>", r"<非ASCII目录>", joined)
    return joined


class Redactor:
    """Stateful configuration of sensitive tokens, with pure string transformation methods."""

    def __init__(
        self,
        game_root: str | None = None,
        steam_libraries: list[str] | None = None,
        local_appdata: str | None = None,
        user_profile: str | None = None,
        appdata: str | None = None,
        username: str | None = None,
        computer_name: str | None = None,
    ) -> None:
        self.username = username if username is not None else (
            os.environ.get("USERNAME") or self._safe_getuser()
        )
        self.computer_name = computer_name if computer_name is not None else os.environ.get("COMPUTERNAME")

        up = user_profile if user_profile is not None else os.environ.get("USERPROFILE")
        if not up:
            try:
                up = str(Path.home())
            except Exception:
                up = None
        la = local_appdata if local_appdata is not None else os.environ.get("LOCALAPPDATA")
        ad = appdata if appdata is not None else os.environ.get("APPDATA")

        # Literal prefix replacements: longest first so specific mappings win.
        self._prefix_map: list[tuple[str, str]] = []
        if game_root:
            self._prefix_map.append((self._norm_lit(game_root), "<GAME_ROOT>"))
        for idx, lib in enumerate(steam_libraries or [], start=1):
            if lib:
                self._prefix_map.append((self._norm_lit(str(lib)), f"<STEAM_LIB_{idx}>"))
        if la:
            self._prefix_map.append((self._norm_lit(la), "%LOCALAPPDATA%"))
        if ad:
            self._prefix_map.append((self._norm_lit(ad), "%APPDATA%"))
        if up:
            self._prefix_map.append((self._norm_lit(up), "%USERPROFILE%"))

        # Also map forward-slash variants of literal prefixes (Steam registry uses h:/steam style).
        expanded: list[tuple[str, str]] = []
        for raw_p, token in self._prefix_map:
            expanded.append((raw_p, token))
            alt = raw_p.replace("\\", "/")
            if alt != raw_p:
                expanded.append((alt, token))
        expanded.sort(key=lambda kv: len(kv[0]), reverse=True)

        self._prefix_patterns: list[tuple[re.Pattern, str]] = []
        for lit, token in expanded:
            # Ensure prefix boundary so <GAME_ROOT> doesn't replace 'D:\Game' inside 'D:\GameBackup'.
            pattern = re.compile(re.escape(lit) + r"(?![A-Za-z0-9_])", flags=re.IGNORECASE)
            self._prefix_patterns.append((pattern, token))

        self._user_word_re = None
        if self.username and len(self.username.strip()) >= 2:
            # ASCII-alphanumeric lookarounds prevent substring matches inside English words while
            # still matching Chinese usernames next to Chinese characters; >=2 protects 2-char CJK names (e.g. 张三).
            self._user_word_re = re.compile(
                r"(?<![A-Za-z0-9_])" + re.escape(self.username.strip()) + r"(?![A-Za-z0-9_])",
                flags=re.IGNORECASE,
            )
        self._pc_word_re = None
        if self.computer_name and len(self.computer_name.strip()) >= 2:
            self._pc_word_re = re.compile(
                r"(?<![A-Za-z0-9_])" + re.escape(self.computer_name.strip()) + r"(?![A-Za-z0-9_])",
                flags=re.IGNORECASE,
            )

    @staticmethod
    def _safe_getuser() -> str | None:
        try:
            return getpass.getuser()
        except Exception:
            return None

    @staticmethod
    def _norm_lit(p: str) -> str:
        s = str(p).strip().replace("/", "\\")
        # Strip trailing separator unless root like C:\
        while len(s) > 3 and s.endswith("\\"):
            s = s[:-1]
        return s

    def _common_redact(self, text: str, allow_ip: bool = True) -> str:
        s = str(text)
        # Protect explicit http(s) URLs (curated official links contain UUID path segments like MS-ERREF)
        # from GUID/ID regex replacement; restored verbatim at the end.
        _urls: list[str] = []

        def _stash_url(m: re.Match) -> str:
            _urls.append(m.group(0))
            return f"\x00URL{len(_urls) - 1}\x00"

        s = _URL_PROTECT_RE.sub(_stash_url, s)
        for pat, token in self._prefix_patterns:
            s = pat.sub(token, s)

        # Generic C:\Users\<name> masking (after known profile prefixes already replaced).
        s = _USER_PROFILE_SEG_RE.sub(r"\1<USER>", s)
        s = _STEAM_ID_RE.sub("<STEAM_ID>", s)
        s = _EMAIL_RE.sub("<EMAIL>", s)
        if allow_ip:
            s = _IPV6_RE.sub(_mask_ipv6, s)
        s = _MAC_RE.sub("<MAC>", s)
        s = _GUID_RE.sub("<GUID>", s)
        s = _SID_RE.sub("<SID>", s)
        s = _HEX32_ID_RE.sub("<ID_32HEX>", s)
        s = _HASH_TAG_ID_RE.sub("#<ID>", s)

        # Mask raw Windows PNP instance prefixes such as '4&3B8C1234&0&0008' if present in free text.
        s = re.sub(r"\b\d&[0-9A-Fa-f]{6,}(?:&[0-9A-Fa-f]+)*", "<INSTANCE_ID>", s)

        # Mask PNP device instance tail (PCI\VEN_xxxx&DEV_xxxx...\instance) if present in free text.
        s = re.sub(
            r"((?:PCI|USB|ACPI|HID)\\VEN_[0-9A-Fa-f]{4}&DEV_[0-9A-Fa-f]{4}[^\s\\]*\\)[^\s\\,;\"']+",
            r"\1<ID>",
            s,
            flags=re.IGNORECASE,
        )

        if allow_ip:
            def _ip_sub(m: re.Match) -> str:
                val = m.group(0)
                # Avoid masking hex fragments or version-like strings; require valid IPv4 and not preceded by version words.
                start = m.start()
                preceding = s[max(0, start - 14):start].lower()
                if any(w in preceding for w in ("版本", "驱动", "driver", "ver", "version", "internal", "unified")):
                    return val
                return "<IP>" if _valid_ipv4(val) else val

            s = _IPV4_RE.sub(_ip_sub, s)

        if self._user_word_re is not None:
            s = self._user_word_re.sub("<USER>", s)
        if self._pc_word_re is not None:
            s = self._pc_word_re.sub("<PC_NAME>", s)
        for _idx, _u in enumerate(_urls):
            s = s.replace(f"\x00URL{_idx}\x00", _u)
        return s

    def redact_path(self, path_text: str) -> str:
        masked = self._common_redact(str(path_text), allow_ip=False)
        masked = _mask_non_ascii_in_path(masked)
        return masked

    def redact(self, text: str, allow_ip: bool = True) -> str:
        """Redact free text (Chinese prose preserved; embedded Windows paths masked for non-ASCII)."""
        s = self._common_redact(text, allow_ip=allow_ip)

        def _replace_embedded_path(m: re.Match) -> str:
            raw_path = m.group(0)
            # Already tokenized <GAME_ROOT> paths don't start with drive letter; only real paths matched.
            return _mask_non_ascii_in_path(raw_path)

        s = _WIN_PATH_IN_TEXT_RE.sub(_replace_embedded_path, s)
        return s

    def redact_data(self, obj: Any, key_hint: str = "") -> Any:
        """Recursively redact dict/list/scalars, respecting field semantics."""
        low_key = (key_hint or "").lower()
        if isinstance(obj, dict):
            return {k: self.redact_data(v, key_hint=str(k)) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.redact_data(item, key_hint=key_hint) for item in obj]
        if isinstance(obj, str):
            if low_key == "pnp_device_id":
                return self._redact_pnp(obj)
            if low_key in _VERSION_KEYS:
                # Protect driver/OS version strings like 15.6.5.199 from IPv4 masking.
                return self.redact(obj, allow_ip=False)
            if low_key in _PATH_KEYS or _looks_like_path(obj):
                return self.redact_path(obj)
            return self.redact(obj, allow_ip=True)
        return obj

    def _redact_pnp(self, pnp: str) -> str:
        s = self.redact(pnp, allow_ip=False)
        m = re.match(
            r"^((?:PCI|USB|ACPI|HID)\\VEN_[0-9A-Fa-f]{4}&DEV_[0-9A-Fa-f]{4}(?:&SUBSYS_[0-9A-Fa-f]+)?(?:&REV_[0-9A-Fa-f]+)?)\\.*$",
            s,
            flags=re.IGNORECASE,
        )
        if m:
            return m.group(1) + "\\<ID>"
        return s


def redact_text(text: str, context: Redactor | dict | None = None) -> str:
    """Convenience wrapper for one-off free-text redaction."""
    if isinstance(context, Redactor):
        redactor = context
    elif isinstance(context, dict):
        redactor = Redactor(**context)
    else:
        redactor = Redactor()
    return redactor.redact(text)
