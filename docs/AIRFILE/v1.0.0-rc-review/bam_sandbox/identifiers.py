"""
Reference implementation of BAM Media Pipeline v0.9 identifiers.
Faithfully implements every rule in `26 Revised AIRFILE Specification` and
`22 Identifier Database Design.sql`, plus parsers/validators so we can
stress-test ambiguities, collisions, overflows, and round-trips.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import secrets
import struct
import time
import zlib
from dataclasses import dataclass
from typing import Optional

CROCKFORD32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ALPHA36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ALPHA26 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MONTH_LETTERS = "ABCDEFGHJKLM"  # Note: spec says month letter (26N18 -> Nov = N! Wait: verify!)
# Spec 26 page 10 uses 26N18 for Nov 18, 2026 (from Dec 2 spec). We preserve both
# month mapping check and literal verification.
TMP_MONTH_MAP = {
    1: "J", 2: "F", 3: "M", 4: "A", 5: "Y", 6: "U",
    7: "L", 8: "G", 9: "S", 10: "O", 11: "N", 12: "D",
}

# Standard check letter: CRC-32 (ISO-HDLC) mod 26, 0 = A
def crc32_mod26(payload: str) -> str:
    val = zlib.crc32(payload.encode("ascii")) & 0xFFFFFFFF
    return chr(ord("A") + (val % 26))


# TT-ID proposed check: CRC-32 mod 36, 0..9 then A..Z
def crc32_mod36(payload: str) -> str:
    val = zlib.crc32(payload.encode("ascii")) & 0xFFFFFFFF
    return ALPHA36[val % 36]


# Better alternative check for comparison: ISO 7064 Mod 37,36 / Crockford Mod 37
def crockford_mod32_check(payload: str) -> str:
    """Weighted polynomial check over Crockford32 (mod 32) or simple weighted mod 37."""
    # Crockford Base32 uses mod 37 with symbols 0-9 A-Z *~$=U
    # Here we test Damm-like / ISO-7064 Mod 37,2 for comparison.
    val = 0
    for ch in payload:
        idx = CROCKFORD32.index(ch) if ch in CROCKFORD32 else ALPHA36.index(ch)
        val = (val * 32 + idx) % 37
    check_idx = (38 - val) % 37
    return (CROCKFORD32 + "*~$=U")[check_idx]


def uuidv7() -> str:
    """RFC 9562 UUIDv7 generator using stdlib only."""
    ms = int(time.time() * 1000)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    b = bytearray(16)
    b[0:6] = ms.to_bytes(6, "big")
    b[6] = 0x70 | ((rand_a >> 8) & 0x0F)
    b[7] = rand_a & 0xFF
    b[8] = 0x80 | ((rand_b >> 56) & 0x3F)
    b[9:16] = (rand_b & ((1 << 56) - 1)).to_bytes(7, "big")
    hx = b.hex()
    return f"{hx[0:8]}-{hx[8:12]}-{hx[12:16]}-{hx[16:20]}-{hx[20:32]}"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rand_crockford(n: int, rng: Optional[object] = None) -> str:
    if rng is None:
        return "".join(secrets.choice(CROCKFORD32) for _ in range(n))
    return "".join(rng.choice(CROCKFORD32) for _ in range(n))


# ---------------- TT-ID ----------------

TT_REGEX = re.compile(r"^TT([0-9]{4})([A-Z])-([0-9A-HJ-NP-TV-Z]{3})([0-9A-Z])([0-9A-HJ-NP-TV-Z]{6})$")
TT_MAX_SEQ = 259_999  # 0001A .. 9999Z (0000A unused)

def tt_seq_encode(seq_val: int) -> tuple[str, str]:
    """Encode 1..259999 -> (NNNN, L). Value = letter_idx * 10000 + int(NNNN)."""
    if seq_val < 1 or seq_val > TT_MAX_SEQ:
        raise ValueError(f"TT sequence overflow/invalid: {seq_val} (max {TT_MAX_SEQ})")
    letter_idx, num = divmod(seq_val, 10_000)
    return f"{num:04d}", ALPHA26[letter_idx]


def tt_seq_decode(nnnn: str, letter: str) -> int:
    return ALPHA26.index(letter) * 10_000 + int(nnnn)


def mint_tt_id(seq_val: int, version_id: str, rng: Optional[object] = None) -> dict:
    if not re.fullmatch(r"[0-9A-HJ-NP-TV-Z]{3}", version_id):
        raise ValueError(f"Invalid pipeline version ID: {version_id!r}")
    nnnn, letter = tt_seq_encode(seq_val)
    v_last_is_digit = version_id[-1].isdigit()
    draws = 0
    while True:
        draws += 1
        r = rand_crockford(6, rng)
        body = f"TT{nnnn}{letter}{version_id}{r}"
        check = crc32_mod36(body)
        if v_last_is_digit:
            ok = check.isalpha() and r[0].isdigit()
        else:
            ok = check.isdigit() and r[0].isalpha()
        if ok:
            tt_id = f"TT{nnnn}{letter}-{version_id}{check}{r}"
            return {
                "id_value": tt_id,
                "seq_val": seq_val,
                "nnnn": nnnn,
                "seq_letter": letter,
                "version_id": version_id,
                "check_char": check,
                "random_part": r,
                "draws": draws,
            }
        if draws > 1000:
            raise RuntimeError("Neighbor rule rejection loop exceeded 1000 draws")


def validate_tt_id(tt_id: str) -> tuple[bool, str]:
    m = TT_REGEX.fullmatch(tt_id)
    if not m:
        return False, "regex mismatch"
    nnnn, letter, vvv, check, r = m.groups()
    if nnnn == "0000" and letter == "A":
        return False, "0000A is reserved/unused"
    expected = crc32_mod36(f"TT{nnnn}{letter}{vvv}{r}")
    if check != expected:
        return False, f"check mismatch: got {check}, expected {expected}"
    if vvv[-1].isdigit():
        if not (check.isalpha() and r[0].isdigit()):
            return False, f"neighbor rule violated around {vvv[-1]}|{check}|{r[0]}"
    else:
        if not (check.isdigit() and r[0].isalpha()):
            return False, f"neighbor rule violated around {vvv[-1]}|{check}|{r[0]}"
    return True, "ok"


# ---------------- Pipeline Version ID Manager ----------------

class PipelineVersionRegistry:
    """Implements spec 4.4 rules strictly."""
    def __init__(self, rng=None):
        self.rng = rng
        self.rows: list[dict] = []
        self.by_semver: dict[str, str] = {}
        self.used_ids: set[str] = set()
        self.used_middles: set[str] = set()
        self.major_to_middle: dict[int, str] = {}

    def assign(self, semver: str, change_type: str, note: str = "") -> str:
        major, minor, patch = (int(x) for x in semver.split("."))
        if semver in self.by_semver:
            raise ValueError(f"Duplicate semver {semver}")
        if change_type in ("first", "major"):
            choices = [c for c in CROCKFORD32 if c not in self.used_middles]
            if not choices:
                raise OverflowError("Major version middle-character alphabet (32) exhausted!")
            mid = self.rng.choice(choices) if self.rng else secrets.choice(choices)
            left = rand_crockford(1, self.rng)
            right = rand_crockford(1, self.rng)
            vid = f"{left}{mid}{right}"
            self.used_middles.add(mid)
            self.major_to_middle[major] = mid
        elif change_type == "minor":
            mid = self.major_to_middle[major]
            prev_same_major = [r["version_id"] for r in self.rows if r["major"] == major]
            prev_lefts = {v[0] for v in prev_same_major}
            # Note strict reading of Rule 7: "must not reuse a left or right character
            # in a way that repeats an earlier ID". We implement the non-repeating-pair
            # reading (1024 cap) and track distinct lefts too.
            left_choices = [c for c in CROCKFORD32 if c not in prev_lefts]
            if not left_choices:
                raise OverflowError(f"Minor left-char alphabet (32) exhausted for major {major}!")
            left = self.rng.choice(left_choices) if self.rng else secrets.choice(left_choices)
            right_choices = [c for c in CROCKFORD32 if f"{left}{mid}{c}" not in self.used_ids]
            right = self.rng.choice(right_choices) if self.rng else secrets.choice(right_choices)
            vid = f"{left}{mid}{right}"
        elif change_type == "patch":
            # Find latest version with same major.minor
            base = [r for r in self.rows if r["major"] == major and r["minor"] == minor][-1]
            left, mid = base["version_id"][0], base["version_id"][1]
            used_rights = {r["version_id"][2] for r in self.rows if r["version_id"][:2] == f"{left}{mid}"}
            right_choices = [c for c in CROCKFORD32 if c not in used_rights]
            if not right_choices:
                raise OverflowError(f"Patch right-char alphabet (32) exhausted for {major}.{minor}.x!")
            right = self.rng.choice(right_choices) if self.rng else secrets.choice(right_choices)
            vid = f"{left}{mid}{right}"
        else:
            raise ValueError(f"Unknown change_type {change_type}")
        self.used_ids.add(vid)
        self.by_semver[semver] = vid
        self.rows.append({
            "semver": semver, "major": major, "minor": minor, "patch": patch,
            "change_type": change_type, "version_id": vid, "middle": mid, "note": note,
        })
        return vid


# ---------------- Standard Check-Letter IDs ----------------

def mint_webid(rng=None) -> str:
    body = rand_crockford(8, rng)
    check = crc32_mod26(f"W{body}")
    return f"W-{body}-{check}"


def mint_cko(rng=None) -> str:
    body = rand_crockford(8, rng)
    check = crc32_mod26(f"CKO{body}")
    return f"CKO-{body}-{check}"


def mint_arc(year: int, seq: int) -> str:
    if not (1 <= seq <= 99999):
        raise ValueError(f"ARC seq out of range: {seq}")
    s = f"{seq:05d}"
    check = crc32_mod26(f"ARC{year}{s}")
    return f"ARC-{year}-{s}-{check}"


def mint_docid(seq: int) -> str:
    if not (1 <= seq <= 9_999_999):
        raise ValueError(f"DOCID seq out of range: {seq}")
    s = f"{seq:07d}"
    check = crc32_mod26(f"DOC{s}")
    return f"DOC-{s}-{check}"


def mint_tmp(batch: str, pos: str, yymdd: str, lldl: str, seq_num: int, seq_letter: str) -> str:
    if not (1 <= seq_num <= 99999):
        raise ValueError(f"TMP seq_num out of range: {seq_num}")
    seq5 = f"{seq_num:05d}"
    payload = f"TMP{batch}{pos}{yymdd}{lldl}{seq5}{seq_letter}"
    check = crc32_mod26(payload)
    # Check letter inserted after first digit of seq
    return f"TMP-{batch}-{pos}-{yymdd}-{lldl}-{seq5[0]}{check}{seq5[1:]}{seq_letter}"


def mint_derivative(webid: str, rendition: str, ext: str) -> str:
    ext = ext.lstrip(".")
    return f"{webid}_{rendition}.{ext}"


def mint_ivid(webid: str, iv_num: int) -> str:
    if not (0 <= iv_num <= 99):
        raise ValueError(f"IVID out of range: {iv_num}")
    return f"{webid}_IV{iv_num:02d}"


# ---------------- Dec 11 location_id & shoot_id + Website PPID ----------------

def encode_location_code(digit_first: bool, rng=None) -> str:
    letters = ALPHA26
    digits = "0123456789"
    pick = (lambda s: rng.choice(s)) if rng else secrets.choice
    if digit_first:
        # Written pattern: #A#A (e.g., 4K2P)
        return f"{pick(digits)}{pick(letters)}{pick(digits)}{pick(letters)}"
    return f"{pick(letters)}{pick(digits)}{pick(letters)}{pick(digits)}"


def encode_shoot_id(capture_dt: dt.datetime, visit_offset: int = 0) -> str:
    """
    Dec 11 shoot_id per `02 Identifiers.md` §3.19:
    - Even years: DDY## ; Odd years: YDD##
    - DD: 0-indexed day of year in base-26 (AA = Jan 1, NG = Dec 11 non-leap)
    - Y: last digit of year
    - ##: hour * 4 + visit_offset (0..3)
    Note: allows testing overflow when visit_offset >= 4!
    """
    doy0 = capture_dt.timetuple().tm_yday - 1
    d1, d2 = divmod(doy0, 26)
    dd = ALPHA26[d1] + ALPHA26[d2]
    y = str(capture_dt.year % 10)
    hh = f"{capture_dt.hour * 4 + visit_offset:02d}"
    if capture_dt.year % 2 == 0:
        return f"{dd}{y}{hh}"
    return f"{y}{dd}{hh}"


PPID_REGEX = re.compile(
    r"^PP-([A-Z0-9]{3,5})-([A-Z][0-9][A-Z][0-9]|[0-9][A-Z][0-9][A-Z])-"
    r"([A-Z]{2}[0-9]{3}|[0-9][A-Z]{2}[0-9]{2})-([VSPMBATE])([0-9]{4})"
    r"(?:-([FC])([0-9]{2}))?(?:_([a-z0-9]+))?$"
)

def mint_ppid(
    project: str,
    loc_code: str,
    shoot_code: str,
    role: str,
    seq: int,
    frame_no: Optional[int] = None,
    clip_no: Optional[int] = None,
    rendition: Optional[str] = None,
) -> str:
    if not (1 <= seq <= 9999):
        raise ValueError(f"PPID seq overflow/invalid: {seq} (max 9999)")
    if frame_no is not None and clip_no is not None:
        raise ValueError("Cannot specify both frame_no and clip_no")
    base = f"PP-{project.upper()}-{loc_code.upper()}-{shoot_code.upper()}-{role.upper()}{seq:04d}"
    if frame_no is not None:
        base += f"-F{frame_no:02d}"
    elif clip_no is not None:
        base += f"-C{clip_no:02d}"
    if rendition:
        base += f"_{rendition}"
    return base


# ---------------- Client Code & Client Delivery ID ----------------

def mint_client_code(rng=None) -> str:
    return rand_crockford(5, rng)


def mint_client_delivery_filename(
    client_code: str,
    deliv4: str,
    seq: int,
    ext: str,
    job_code: Optional[str] = None,
    set_no: Optional[int] = None,
    pad: int = 4,
) -> str:
    ext = ext.lstrip(".")
    parts = [client_code]
    if job_code:
        parts.append(job_code)
    parts.append(deliv4)
    if set_no is not None:
        parts.append(f"S{set_no:02d}")
    return f"{'-'.join(parts)}_{seq:0{pad}d}.{ext}"
