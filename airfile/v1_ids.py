"""AIR v1.0.0-rc canonical identifier module (zero external dependencies).

Implements the scrubbed AIR v1.0.0-rc specification (`docs/AIRFILE/Start-Here.md`):
- Check algorithm: ISO 7064 Mod 37,36 (pure 0-9A-Z, 100% single-char substitution, ~99.84% adjacent transposition).
- TT-ID: `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, fixed 5-digit, 2,599,999 cap, natural A->Z sort, zero rollover).
- Website PPID (merged 6-digit): `PP-{PROJ}-{LOC}-{SHOOT}-{ROLE}{SEQ6}[-F{NN}|-C{NN}][_{RENDITION}]`.
- Standard check-digit IDs (`WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, `CKO`) using Mod 37,36.
- Client delivery filenames: `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ5}.{ext}` (no WEBID).
"""

from __future__ import annotations

import re
import secrets
from typing import Optional

ALPHA36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ALPHA26 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
CROCKFORD32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

TT_MAX_SEQ = 2_599_999  # TTA00001..TTZ99999 (TTA00000 reserved; fixed 5-digit per decision 1A)
PPID_MAX_SEQ = 999_999

TT_ID_RE = re.compile(r"^TT([A-Z])([0-9]{5})-([0-9A-HJ-NP-TV-Z]{3})([0-9A-HJ-NP-TV-Z]{6})-([0-9A-Z])$")
WEBSITE_PPID_RE = re.compile(
    r"^PP-([A-Z0-9]{3,5})-([A-Z][0-9][A-Z][0-9]|[0-9][A-Z][0-9][A-Z]|[0-9][A-Z]{2}[0-9])-"
    r"([A-Z]{2}[0-9]{3}|[0-9][A-Z]{2}[0-9]{2}|[0-9]{6}-[0-9]{2})-([VSPMBATE])([0-9]{6})"
    r"(?:-([FC])([0-9]{2}))?(?:_([0-9]+(?:w|p)|thumb|proof))?$"
)
CLIENT_CODE_RE = re.compile(r"^[0-9A-HJ-NP-TV-Z]{5}$")
DELIV4_RE = re.compile(r"^[0-9A-HJ-NP-TV-Z]{4}$")
JOB_CODE_RE = re.compile(r"^[A-Z0-9]{6,10}$")


def iso7064_mod37_36_check(payload: str) -> str:
    """Compute ISO 7064 Mod 37,36 check character over uppercase 0-9A-Z payload."""
    clean = payload.replace("-", "").upper()
    p = 36
    for ch in clean:
        a = ALPHA36.index(ch)
        p += a
        if p > 36:
            p -= 36
        p = (p * 2) % 37
    c = 37 - p
    if c == 36:
        c = 0
    return ALPHA36[c]


def iso7064_mod37_36_verify(value: str) -> bool:
    """Verify full string (hyphens stripped) whose final character is the Mod 37,36 check."""
    clean = value.replace("-", "").upper()
    if len(clean) < 2 or any(ch not in ALPHA36 for ch in clean):
        return False
    p = 36
    for ch in clean[:-1]:
        a = ALPHA36.index(ch)
        p += a
        if p > 36:
            p -= 36
        p = (p * 2) % 37
    return (p + ALPHA36.index(clean[-1])) % 36 == 1


def with_check_mod37_36(stem: str) -> str:
    """Append `-<check>` using ISO 7064 Mod 37,36."""
    return f"{stem}-{iso7064_mod37_36_check(stem)}"


def encode_tt_seq(seq_val: int) -> tuple[str, str]:
    """Encode 1..2599999 -> (L, NNNNN) sorting naturally A->Z."""
    if seq_val < 1 or seq_val > TT_MAX_SEQ:
        raise ValueError(f"TT sequence out of range: {seq_val} (allowed 1..{TT_MAX_SEQ})")
    letter_idx, num = divmod(seq_val, 100_000)
    return ALPHA26[letter_idx], f"{num:05d}"


def decode_tt_seq(letter: str, nnnnn: str) -> int:
    return ALPHA26.index(letter) * 100_000 + int(nnnnn)


def mint_tt_id(seq_val: int, version_id: str, random_part: Optional[str] = None) -> str:
    """Mint v1.0.0-rc TT-ID: `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, fixed 5-digit)."""
    vid = version_id.upper()
    if not re.fullmatch(r"[0-9A-HJ-NP-TV-Z]{3}", vid):
        raise ValueError(f"Invalid opaque pipeline version ID: {version_id!r}")
    letter, nnnnn = encode_tt_seq(seq_val)
    rand6 = (random_part or "".join(secrets.choice(CROCKFORD32) for _ in range(6))).upper()
    if not re.fullmatch(r"[0-9A-HJ-NP-TV-Z]{6}", rand6):
        raise ValueError(f"Invalid random part: {rand6!r}")
    return with_check_mod37_36(f"TT{letter}{nnnnn}-{vid}{rand6}")


def validate_tt_id(tt_id: str) -> bool:
    """Strictly validate fixed 5-digit TT-ID (rejects TTA00000 and bad check chars)."""
    m = TT_ID_RE.fullmatch(tt_id)
    if not m:
        return False
    letter, nnnnn, _vid, _rand, _chk = m.groups()
    if letter == "A" and nnnnn == "00000":
        return False
    return iso7064_mod37_36_verify(tt_id)


def build_website_ppid(
    project: str,
    loc_code: str,
    shoot_code: str,
    role: str,
    seq: int,
    *,
    frame_no: Optional[int] = None,
    clip_no: Optional[int] = None,
    rendition: Optional[str] = None,
) -> str:
    """Build v1.0.0-rc merged Website PPID (6-digit SEQ, B/A without slash)."""
    if not (1 <= seq <= PPID_MAX_SEQ):
        raise ValueError(f"Website PPID seq out of range: {seq} (1..{PPID_MAX_SEQ})")
    if frame_no is not None and clip_no is not None:
        raise ValueError("Cannot set both frame_no and clip_no")
    base = f"PP-{project.upper()}-{loc_code.upper()}-{shoot_code.upper()}-{role.upper()}{seq:06d}"
    if frame_no is not None:
        if not (1 <= frame_no <= 99):
            raise ValueError(f"frame_no out of range: {frame_no}")
        base += f"-F{frame_no:02d}"
    elif clip_no is not None:
        if not (1 <= clip_no <= 99):
            raise ValueError(f"clip_no out of range: {clip_no}")
        base += f"-C{clip_no:02d}"
    if rendition:
        base += f"_{rendition.lower()}"
    if not WEBSITE_PPID_RE.fullmatch(base):
        raise ValueError(f"Invalid merged Website PPID: {base!r}")
    return base


def validate_website_ppid(value: str) -> bool:
    return bool(WEBSITE_PPID_RE.fullmatch(value))


def build_client_delivery_filename(
    client_code: str,
    deliv4: str,
    seq: int,
    ext: str,
    *,
    job_code: Optional[str] = None,
    set_no: Optional[int] = None,
) -> str:
    """Build v1.0.0-rc client delivery filename (always 5-digit seq pad, no WEBID)."""
    cc = client_code.upper()
    d4 = deliv4.upper()
    if not CLIENT_CODE_RE.fullmatch(cc):
        raise ValueError(f"Invalid CLIENT5 code: {cc!r}")
    if not DELIV4_RE.fullmatch(d4):
        raise ValueError(f"Invalid DELIV4 code: {d4!r}")
    if seq < 1 or seq > 99_999:
        raise ValueError(f"Client delivery seq out of range: {seq}")
    parts = [cc]
    if job_code is not None:
        jc = job_code.upper()
        if not JOB_CODE_RE.fullmatch(jc):
            raise ValueError(f"Invalid job_code (6-10 alphanum): {jc!r}")
        parts.append(jc)
    parts.append(d4)
    if set_no is not None:
        if not (1 <= set_no <= 99):
            raise ValueError(f"set_no out of range: {set_no}")
        parts.append(f"S{set_no:02d}")
    clean_ext = ext.lstrip(".")
    return f"{'-'.join(parts)}_{seq:05d}.{clean_ext}"
