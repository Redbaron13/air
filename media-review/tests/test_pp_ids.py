import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BIN = str(Path(__file__).resolve().parents[1] / "bin" / "media-review")


class TestPpIds(unittest.TestCase):
    def test_mint_ppid_requires_owner_and_writes_repository(self):
        with tempfile.TemporaryDirectory() as td:
            db_dir = Path(td)
            subprocess.run([sys.executable, BIN, "--db-dir", td, "init", "--owner-myra"], check=True, capture_output=True)
            subprocess.run([
                sys.executable, BIN, "--db-dir", td, "submit-new",
                "--bot", "uni", "--source-system", "local",
                "--file-path", "/tmp/DJI_0099.JPG", "--media-type", "photo",
                "--project", "east-orange", "--location", "Embark", "--shot-angle", "oblique",
                "--description", "Platform roof", "--qc-status", "pass",
            ], check=True, capture_output=True)
            subprocess.run([sys.executable, BIN, "--db-dir", td, "ingest-inbox", "--owner-myra", "--auto-approve-new"], check=True, capture_output=True)

            non_owner = subprocess.run([sys.executable, BIN, "--db-dir", td, "mint-ppid"], capture_output=True, text=True)
            self.assertEqual(non_owner.returncode, 4)

            # Decision 8A / N15: legacy PR #17 mint-ppid is retired even for owner
            res = subprocess.run([sys.executable, BIN, "--db-dir", td, "mint-ppid", "--owner-myra", "--json"], capture_output=True, text=True)
            self.assertEqual(res.returncode, 4)
            self.assertIn("retired", (res.stderr + res.stdout).lower())
