"""Compare like driver number formats. No date-based inference or version ordering."""
from __future__ import annotations

import re

# Published Windows Driver Store aliases in AMD's 24.2.1 and 25.6.1 notes.
# The release catalog test checks that these agree with the shipped references.
AMD_RELEASES = {"31.0.24019.1006": "24.2.1", "32.0.21013.1000": "25.6.1"}


def release_version(vendor, version):
    value = str(version or "").strip()
    if vendor == "NVIDIA":
        # E.g. 32.0.15.7602 -> 576.02. Keep leading zeros in the suffix.
        match = re.fullmatch(r"(?:2[67]|3[012])\.0\.1([456])\.(\d{1,4})", value)
        if match:
            digits = match[1] + match[2].zfill(4)
            return digits[:3] + "." + digits[3:]
        if re.fullmatch(r"\d{3}\.\d{2}", value):
            return value
    if vendor == "AMD":
        if value in AMD_RELEASES:
            return AMD_RELEASES[value]
        if re.fullmatch(r"\d{2}\.\d{1,2}\.\d{1,2}", value):
            return value
    if vendor == "Intel" and re.fullmatch(r"\d+\.\d+\.101\.\d+", value):
        return value
    return None


def matches(vendor, left, right):
    if not left or not right:
        return None
    if left == right and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}", str(left)):
        return True
    a, b = release_version(vendor, left), release_version(vendor, right)
    if a and b:
        return a == b
    # Only compare internal versions to internal versions, never OEM/marketing labels.
    if all(re.fullmatch(r"\d+\.\d+\.\d+\.\d+", str(v)) for v in (left, right)):
        # Older reports lack a vendor. Preserve the known 31/32 Windows prefix equivalence
        # only for matching NVIDIA-style internal numbers, never across unrelated formats.
        if vendor in (None, "unknown") and all(re.fullmatch(r"3[12]\.0\.1[456]\.\d{1,4}", str(v)) for v in (left, right)):
            return str(left).split(".")[-2:] == str(right).split(".")[-2:]
        return False
    return None
