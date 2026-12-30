#!/usr/bin/env python3
"""Unit tests for `airfile.airid` — system-wide `AIR-` (`AIRID`) identifier."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    from airfile.airid import (
        AIRID_MAX_SEQ,
        AIRID_RE,
        AirIdRegistry,
        decode_air_seq,
        encode_air_seq,
        mint_airid,
        tail8_uuid7,
        validate_airid,
    )
except (ImportError, ModuleNotFoundError):
    from airid import (  # type: ignore[no-redef]
        AIRID_MAX_SEQ,
        AIRID_RE,
        AirIdRegistry,
        decode_air_seq,
        encode_air_seq,
        mint_airid,
        tail8_uuid7,
        validate_airid,
    )

FIXED_UID = "01A23808F1C073C19E47B2D05F86A1E4"


class TestAirIdFormat(unittest.TestCase):
    def test_mint_length_regex_and_validation(self) -> None:
        aid, uid = mint_airid(1, FIXED_UID)
        self.assertEqual(len(aid), 21)
        self.assertTrue(AIRID_RE.fullmatch(aid), f"Regex rejected {aid!r}")
        self.assertEqual(uid, FIXED_UID)
        self.assertTrue(aid.startswith("AIR-5F86A1E4-"))
        self.assertTrue(aid.endswith("-AA0001"))
        self.assertTrue(validate_airid(aid))

    def test_tail8_uuid7_handles_hyphens_and_rejects_bad(self) -> None:
        self.assertEqual(
            tail8_uuid7("01a23808-f1c0-73c1-9e47-b2d05f86a1e4"),
            "5F86A1E4",
        )
        with self.assertRaises(ValueError):
            tail8_uuid7("not-a-uuid")
        with self.assertRaises(ValueError):
            tail8_uuid7("1234")

    def test_exact_segment_rollover_and_roundtrip(self) -> None:
        cases = [
            (1, ("AA", "0001")),
            (9_999, ("AA", "9999")),
            (10_000, ("AB", "0000")),
            (10_001, ("AB", "0001")),
            (259_999, ("AZ", "9999")),
            (260_000, ("BA", "0000")),
            (AIRID_MAX_SEQ, ("ZZ", "9999")),
        ]
        encoded_segs: list[str] = []
        for seq, expected in cases:
            ll, nnnn = encode_air_seq(seq)
            self.assertEqual((ll, nnnn), expected)
            self.assertEqual(decode_air_seq(ll, nnnn), seq)
            aid, _ = mint_airid(seq, FIXED_UID)
            self.assertTrue(validate_airid(aid))
            encoded_segs.append(ll + nnnn)
        # Natural A->Z lexicographical sorting across segment boundaries
        self.assertEqual(encoded_segs, sorted(encoded_segs))

    def test_out_of_range_and_reserved_aa0000_rejected(self) -> None:
        for bad in (0, -1, AIRID_MAX_SEQ + 1):
            with self.assertRaises(ValueError):
                encode_air_seq(bad)
            with self.assertRaises(ValueError):
                mint_airid(bad, FIXED_UID)
        # Manually craft AA0000 with its valid ISO 7064 check char; must still be rejected
        try:
            from airfile.v1_ids import iso7064_mod37_36_check
        except (ImportError, ModuleNotFoundError):
            from v1_ids import iso7064_mod37_36_check  # type: ignore[no-redef]
        u8 = "5F86A1E4"
        chk = iso7064_mod37_36_check(f"AIR{u8}AA0000")
        self.assertFalse(validate_airid(f"AIR-{u8}-{chk}-AA0000"))

    def test_check_char_tamper_detection(self) -> None:
        aid, _ = mint_airid(42, FIXED_UID)
        # Flip every single position inside UUID8, check char, and counter
        alpha = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        hex_alpha = "0123456789ABCDEF"
        # Tamper check char (index 13)
        wrong_chk = alpha[(alpha.index(aid[13]) + 1) % len(alpha)]
        tampered = aid[:13] + wrong_chk + aid[14:]
        self.assertFalse(validate_airid(tampered))
        # Tamper one UUID8 hex char (index 4)
        wrong_hex = hex_alpha[(hex_alpha.index(aid[4]) + 1) % len(hex_alpha)]
        self.assertFalse(validate_airid(aid[:4] + wrong_hex + aid[5:]))
        # Tamper one counter digit (last char)
        wrong_dig = "0" if aid[-1] != "0" else "1"
        self.assertFalse(validate_airid(aid[:-1] + wrong_dig))

    def test_decode_air_seq_rejects_invalid(self) -> None:
        for ll, nnnn in (("A", "0001"), ("aa", "0001"), ("A1", "0001"), ("AA", "001"), ("AA", "000A")):
            with self.assertRaises(ValueError):
                decode_air_seq(ll, nnnn)


class TestAirIdRegistry(unittest.TestCase):
    def test_register_link_nasid_and_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "airid.sqlite"
            reg = AirIdRegistry(db_path)
            try:
                sha = "a" * 64
                r1 = reg.register(
                    location_kind="mac_local",
                    location_ref="MacBook/Inbox/shot_001.dng",
                    sha256=sha,
                )
                self.assertTrue(validate_airid(r1["airid"]))
                self.assertEqual(r1["seq_val"], 1)
                self.assertEqual(r1["segment_letters"], "AA")
                self.assertEqual(r1["segment_num"], "0001")
                self.assertIsNone(r1["nasid"])

                r2 = reg.register(
                    location_kind="cold_drive",
                    location_ref="WD5TB/Archive/contract.pdf",
                    nasid="N-D-A7C3E1-000001-X",
                )
                self.assertEqual(r2["seq_val"], 2)
                self.assertEqual(r2["segment_num"], "0002")
                self.assertNotEqual(r1["airid"], r2["airid"])

                linked = reg.link_nasid(r1["airid"], "n-p-1234ab-000007-z")
                self.assertEqual(linked["nasid"], "N-P-1234AB-000007-Z")

                # Lookup across all supported keys
                self.assertEqual(reg.lookup(r1["airid"].lower())[0]["airid"], r1["airid"])
                self.assertEqual(reg.lookup(r1["air_uid"])[0]["airid"], r1["airid"])
                self.assertEqual(reg.lookup(sha.upper())[0]["airid"], r1["airid"])
                self.assertEqual(reg.lookup("N-P-1234AB-000007-Z")[0]["airid"], r1["airid"])
                self.assertEqual(reg.lookup("WD5TB/Archive")[0]["airid"], r2["airid"])
                self.assertEqual(reg.lookup(""), [])

                with self.assertRaises(ValueError):
                    reg.link_nasid("AIR-00000000-0-AA9999", "N-D-000000-000001-0")
                with self.assertRaises(ValueError):
                    reg.register(location_kind=" ", location_ref="x")
                with self.assertRaises(ValueError):
                    reg.register(location_kind="bamnas", location_ref="")
            finally:
                reg.close()


if __name__ == "__main__":
    unittest.main()

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
