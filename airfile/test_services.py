"""Exercise the download and private operator HTTP entry points with synthetic data."""
import base64
import hashlib
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import controls
from airfile import overview
from demo_workflows import populate


class ServiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("AIRFILE_")}

    def launch(self, build_args, extra=None):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        proc = subprocess.Popen([sys.executable, *build_args(port)], env={**self.env, **(extra or {})},
                                cwd=Path(__file__).parent, stdout=subprocess.DEVNULL)
        def cleanup():
            proc.terminate()
            proc.wait(timeout=5)
        self.addCleanup(cleanup)
        for _ in range(100):
            if proc.poll() is not None:
                self.fail("Service exited during startup")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.2):
                    return port
            except OSError:
                time.sleep(.05)
        self.fail("Service startup timed out")

    def test_private_tracking_and_authentication(self):
        secret = secrets.token_hex(18)
        port = self.launch(lambda p: ["private_opra.py", "--root", str(self.base / "private"),
                           "serve", "--port", str(p)], {"AIRFILE_OPRA_SECRET": secret})
        url = f"http://127.0.0.1:{port}/"
        with self.assertRaises(HTTPError) as denied:
            urlopen(url)
        self.assertEqual(denied.exception.code, 401)
        denied.exception.close()
        headers = {"Authorization": "Basic " + base64.b64encode(("operator:" + secret).encode()).decode()}
        def page(data=None, path=""):
            payload = urlencode(data).encode() if data else None
            with urlopen(Request(url + path, data=payload, headers=headers)) as response:
                return response.read().decode()
        csrf = re.search(r'name="csrf" value="([^"]+)', page()).group(1)
        body = page({"csrf": csrf, "ref": "test-request", "agency": "Example Agency"})
        orq = re.search(r'ORQ-\d\d-\d{4}-[A-Z]', body).group()
        self.assertIn("Overdue", page({"csrf": csrf, "orq": orq, "due": "2000-01-01"}))
        self.assertIn(">Closed<", page({"csrf": csrf, "orq": orq, "closed": "on"}))
        self.assertNotIn("Overdue", page())

    def test_download_gateway_and_revocation(self):
        from unittest.mock import patch
        with patch.dict(os.environ, self.env, clear=True):
            state = populate(self.base)
        main = self.launch(lambda p: ["airfile.py", "--state", str(state), "serve", "--port", str(p)],
                           {"AIRFILE_OPERATOR_SECRET": secrets.token_hex(16)})
        gateway = self.launch(lambda p: ["delivery_gateway.py", "--port", str(p), "--console-port", str(main)])
        origin = f"http://127.0.0.1:{gateway}"
        job = next(j for j in overview(state)["workflows"]["jobs"] if j["kind"] == "deliver")
        link = controls.act(state, {"action": "link", "id": job["id"]})["url"]
        with urlopen(origin + link) as r:
            self.assertEqual(hashlib.sha256(r.read()).hexdigest(), job["result"]["hash"])
        with self.assertRaises(HTTPError) as denied:
            urlopen(origin + "/api/status")
        self.assertEqual(denied.exception.code, 404)
        denied.exception.close()
        controls.act(state, {"action": "revoke", "id": job["id"]})
        with self.assertRaises(HTTPError) as revoked:
            urlopen(origin + link)
        self.assertEqual(revoked.exception.code, 403)
        revoked.exception.close()

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
