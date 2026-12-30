"""Fail-closed restore-test gate for permanent ID minting."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
try:
    import bamid
    from restore_gate import (
        RestoreTestRequired,
        require_successful_restore_test,
        write_restore_test_record,
    )
except ImportError:
    from airfile import bamid
    from airfile.restore_gate import (
        RestoreTestRequired,
        require_successful_restore_test,
        write_restore_test_record,
    )


class RestoreGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.record = Path(self.tmp.name) / "restore-test.json"
        self._prev_record = os.environ.get("AIR_RESTORE_TEST_RECORD")
        self._prev_age = os.environ.get("AIR_RESTORE_TEST_MAX_AGE_DAYS")
        self.addCleanup(self._restore_env)
        os.environ.pop("AIR_RESTORE_TEST_RECORD", None)
        os.environ.pop("AIR_RESTORE_TEST_MAX_AGE_DAYS", None)

    def _restore_env(self):
        if self._prev_record is None:
            os.environ.pop("AIR_RESTORE_TEST_RECORD", None)
        else:
            os.environ["AIR_RESTORE_TEST_RECORD"] = self._prev_record
        if self._prev_age is None:
            os.environ.pop("AIR_RESTORE_TEST_MAX_AGE_DAYS", None)
        else:
            os.environ["AIR_RESTORE_TEST_MAX_AGE_DAYS"] = self._prev_age

    def test_default_refuses_when_record_unset(self):
        with self.assertRaisesRegex(RestoreTestRequired, "AIR_RESTORE_TEST_RECORD is unset"):
            require_successful_restore_test()

    def test_refuses_missing_file(self):
        os.environ["AIR_RESTORE_TEST_RECORD"] = str(self.record)
        with self.assertRaisesRegex(RestoreTestRequired, "missing"):
            require_successful_restore_test()

    def test_refuses_failed_status(self):
        write_restore_test_record(self.record, status="failed")
        os.environ["AIR_RESTORE_TEST_RECORD"] = str(self.record)
        with self.assertRaisesRegex(RestoreTestRequired, "not a successful restore"):
            require_successful_restore_test()

    def test_refuses_missing_timestamp(self):
        self.record.write_text(json.dumps({"status": "success"}) + "\n", encoding="utf-8")
        os.environ["AIR_RESTORE_TEST_RECORD"] = str(self.record)
        with self.assertRaisesRegex(RestoreTestRequired, "no tested_at"):
            require_successful_restore_test()

    def test_refuses_stale_record(self):
        stale = (datetime.now(timezone.utc) - timedelta(days=40)).replace(microsecond=0).isoformat()
        write_restore_test_record(self.record, tested_at=stale)
        os.environ["AIR_RESTORE_TEST_RECORD"] = str(self.record)
        with self.assertRaisesRegex(RestoreTestRequired, "older than"):
            require_successful_restore_test()

    def test_accepts_recent_success(self):
        write_restore_test_record(self.record, status="success")
        os.environ["AIR_RESTORE_TEST_RECORD"] = str(self.record)
        record = require_successful_restore_test()
        self.assertEqual(record["status"], "success")

    def test_permanent_mint_refuses_without_restore_test(self):
        import sqlite3

        conn = sqlite3.connect(":memory:")
        bamid.initialize(conn, "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        with self.assertRaisesRegex(RestoreTestRequired, "restore"):
            bamid.allocate(conn, "record", "a" * 64)

    def test_permanent_mint_allows_after_successful_restore_test(self):
        import sqlite3

        write_restore_test_record(self.record, status="success")
        os.environ["AIR_RESTORE_TEST_RECORD"] = str(self.record)
        conn = sqlite3.connect(":memory:")
        bamid.initialize(conn, "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        code = bamid.allocate(conn, "record", "b" * 64)
        self.assertTrue(code.startswith("DOC-"))


if __name__ == "__main__":
    unittest.main()
