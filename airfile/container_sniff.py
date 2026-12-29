"""Pure-stdlib magic-byte sniffer for encrypted archive containers (SOP-07).

Inspects container headers read-only (never cracks, extracts, or mutates bytes):
- ZIP: local file header general-purpose bit 0 (0x0001) or central directory entry bit 0
- 7z: checks 6-byte magic signature and flags encoded header (0x17) for manual review
- PDF: checks for `/Encrypt` dictionary token in raw bytes
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

_ZIP_LOCAL_SIG = b"PK\x03\x04"
_ZIP_CD_SIG = b"PK\x01\x02"
_SEVENZ_SIG = b"7z\xbc\xaf\x27\x1c"
_PDF_SIG = b"%PDF-"


def _sniff_zip(data: bytes) -> dict[str, Any]:
    # Check local file headers and central directory headers for bit 0 (encrypted)
    pos = 0
    saw_entry = False
    while True:
        idx = data.find(_ZIP_LOCAL_SIG, pos)
        if idx == -1 or idx + 8 > len(data):
            break
        saw_entry = True
        gp_flag = struct.unpack_from("<H", data, idx + 6)[0]
        if gp_flag & 0x0001:
            return {"format": "zip", "encrypted": True, "reason": "zip local header bit 0 set"}
        pos = idx + 4
    pos = 0
    while True:
        idx = data.find(_ZIP_CD_SIG, pos)
        if idx == -1 or idx + 10 > len(data):
            break
        saw_entry = True
        gp_flag = struct.unpack_from("<H", data, idx + 8)[0]
        if gp_flag & 0x0001:
            return {"format": "zip", "encrypted": True, "reason": "zip central directory bit 0 set"}
        pos = idx + 4
    return {"format": "zip", "encrypted": False, "reason": "no encrypted entry flag found" if saw_entry else "empty or unrecognized zip"}


def sniff_container(path: Path, *, max_bytes: int = 4 * 1024 * 1024) -> dict[str, Any]:
    """Read-only encryption check for ZIP, 7z, and PDF containers."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(p)
    size = p.stat().st_size
    with p.open("rb") as f:
        head = f.read(min(size, max_bytes))
        tail = b""
        if size > max_bytes:
            f.seek(max(0, size - 256 * 1024))
            tail = f.read()
    sample = head if not tail else head + b"\x00" + tail
    if head.startswith(_ZIP_LOCAL_SIG) or p.suffix.lower() == ".zip":
        return _sniff_zip(sample)
    if head.startswith(_SEVENZ_SIG) or p.suffix.lower() == ".7z":
        # Full 7z encryption parsing needs header decoding; flag encoded-header marker (0x17) conservatively
        needs_review = len(head) >= 32 and b"\x17\x06" in sample
        return {
            "format": "7z",
            "encrypted": needs_review,
            "reason": "7z encoded header present (route to _review)" if needs_review else "no encoded-header marker detected",
        }
    if head.startswith(_PDF_SIG) or p.suffix.lower() == ".pdf":
        has_encrypt = b"/Encrypt" in sample
        return {
            "format": "pdf",
            "encrypted": has_encrypt,
            "reason": "PDF /Encrypt dictionary present" if has_encrypt else "no /Encrypt dictionary detected",
        }
    return {"format": p.suffix.lower().lstrip(".") or "unknown", "encrypted": False, "reason": "container type not sniffed"}
