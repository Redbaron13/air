"""Cloud fallback stays off by default and never sends blocked classes to cloud."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from pipeline.air import backends

DEFAULT_MODEL = "workers-ai/@cf/mistralai/mistral-small-3.1-24b-instruct"


PUBLIC_META = {
    "item_id": "still-1",
    "data_type": "media_metadata",
    "sensitivity": "public",
    "cloud_b_allowed": True,
    "clearance_status": "cleared",
    "gps_stripped": True,
    "ownership": "own",
    "cloud_ok": False,
}


class CloudFallbackTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "AIR_CLOUD_FALLBACK": "off",
            "OLLAMA_URL": "http://127.0.0.1:11434",
            "CF_AI_GATEWAY_URL": "https://gateway.example/ai",
            "CF_AI_GATEWAY_TOKEN": "test-token",
        }

    def test_bad_fallback_value_refuses_to_start(self):
        with patch.dict(os.environ, {"AIR_CLOUD_FALLBACK": "always"}, clear=False):
            with self.assertRaisesRegex(backends.BackendError, "AIR_CLOUD_FALLBACK"):
                backends.cloud_fallback_mode()
            with self.assertRaisesRegex(backends.BackendError, "AIR_CLOUD_FALLBACK"):
                backends.resolve_backend()

    def test_off_never_uses_cloud_when_ollama_is_down(self):
        with patch.dict(os.environ, self.env, clear=False):
            with patch.object(backends, "ollama_healthy", return_value=False):
                with patch.object(backends, "_ollama", return_value={"description": "local"}) as ollama:
                    with patch.object(backends, "_cf_ai_gateway", return_value={"description": "cloud"}) as cloud:
                        with self.assertRaises(backends.BackendError):
                            backends.complete_json(
                                "ollama",
                                "describe",
                                asset_meta=PUBLIC_META,
                                allow_cloud_public=True,
                            )
                        cloud.assert_not_called()
                        ollama.assert_not_called()

    def test_nonsensitive_ollama_healthy_stays_local(self):
        env = dict(self.env, AIR_CLOUD_FALLBACK="nonsensitive")
        with patch.dict(os.environ, env, clear=False):
            with patch.object(backends, "ollama_healthy", return_value=True):
                with patch.object(backends, "_ollama", return_value={"description": "local"}) as ollama:
                    with patch.object(backends, "_cf_ai_gateway", return_value={"description": "cloud"}) as cloud:
                        result = backends.complete_json(
                            "ollama",
                            "describe",
                            asset_meta=PUBLIC_META,
                            allow_cloud_public=True,
                        )
                        self.assertEqual(result["description"], "local")
                        ollama.assert_called_once()
                        cloud.assert_not_called()

    def test_nonsensitive_ollama_down_allowlisted_uses_cloud_and_logs(self):
        env = dict(self.env, AIR_CLOUD_FALLBACK="nonsensitive")
        with patch.dict(os.environ, env, clear=False):
            with patch.object(backends, "ollama_healthy", return_value=False):
                with patch.object(backends, "_ollama", return_value={"description": "local"}) as ollama:
                    with patch.object(backends, "_cf_ai_gateway", return_value={"description": "cloud"}) as cloud:
                        with self.assertLogs("pipeline.air.backends", level="INFO") as captured:
                            result = backends.complete_json(
                                "ollama",
                                "describe",
                                asset_meta=PUBLIC_META,
                                allow_cloud_public=True,
                            )
                        self.assertEqual(result["description"], "cloud")
                        cloud.assert_called_once()
                        ollama.assert_not_called()
                        joined = "\n".join(captured.output)
                        self.assertIn("still-1", joined)
                        self.assertIn("media_metadata", joined)
                        self.assertIn("cf-ai-gateway", joined)
                        self.assertNotIn("describe", joined)
                        self.assertNotIn("test-token", joined)

    def test_nonsensitive_ollama_down_blocked_classes_are_queued(self):
        env = dict(self.env, AIR_CLOUD_FALLBACK="nonsensitive")
        blocked = [
            {"item_id": "opra-1", "data_type": "opra", "sensitivity": "opra"},
            {"item_id": "legal-1", "data_type": "legal", "sensitivity": "privileged"},
            {"item_id": "med-1", "data_type": "medical", "sensitivity": "medical"},
            {"item_id": "ben-1", "data_type": "benefits", "sensitivity": "benefits"},
            {"item_id": "priv-1", "data_type": "priv.place_geo", "schema": "priv"},
        ]
        with patch.dict(os.environ, env, clear=False):
            with patch.object(backends, "ollama_healthy", return_value=False):
                with patch.object(backends, "_cf_ai_gateway", return_value={"description": "cloud"}) as cloud:
                    for meta in blocked:
                        result = backends.complete_json(
                            "ollama",
                            "secret caption text",
                            asset_meta={**PUBLIC_META, **meta},
                            allow_cloud_public=True,
                        )
                        self.assertTrue(result.get("queued"))
                        self.assertNotIn("secret caption text", str(result))
                    cloud.assert_not_called()

    def test_manual_allow_cloud_public_override_still_required(self):
        env = dict(self.env, AIR_CLOUD_FALLBACK="nonsensitive")
        with patch.dict(os.environ, env, clear=False):
            with patch.object(backends, "ollama_healthy", return_value=False):
                with self.assertRaises(backends.BackendError):
                    backends.complete_json(
                        "ollama",
                        "describe",
                        asset_meta=PUBLIC_META,
                        allow_cloud_public=False,
                    )

    def _fallback_result(self, meta):
        env = dict(self.env, AIR_CLOUD_FALLBACK="nonsensitive")
        with patch.dict(os.environ, env, clear=False):
            with patch.object(backends, "ollama_healthy", return_value=False):
                with patch.object(backends, "_cf_ai_gateway", return_value={"description": "cloud"}) as cloud:
                    result = backends.complete_json(
                        "ollama",
                        "describe",
                        asset_meta=meta,
                        allow_cloud_public=True,
                    )
                    return result, cloud

    def test_unknown_client_status_stays_queued(self):
        result, cloud = self._fallback_result({**PUBLIC_META, "ownership": None, "client_status": "unknown"})
        self.assertTrue(result.get("queued"))
        cloud.assert_not_called()

    def test_cleared_own_job_is_allowed(self):
        result, cloud = self._fallback_result({**PUBLIC_META, "ownership": "own"})
        self.assertEqual(result["description"], "cloud")
        cloud.assert_called_once()

    def test_cleared_client_without_approval_stays_queued(self):
        result, cloud = self._fallback_result({**PUBLIC_META, "ownership": "client", "cloud_ok": False})
        self.assertTrue(result.get("queued"))
        cloud.assert_not_called()

    def test_cleared_client_with_approval_is_allowed(self):
        result, cloud = self._fallback_result({**PUBLIC_META, "ownership": "client", "cloud_ok": True})
        self.assertEqual(result["description"], "cloud")
        cloud.assert_called_once()

    def test_non_cleared_statuses_stay_queued(self):
        for status in ("hold", "needs-cody", "needs-blur", "unchecked", "rejected", "other"):
            result, cloud = self._fallback_result({**PUBLIC_META, "clearance_status": status, "ownership": "own"})
            self.assertTrue(result.get("queued"), status)
            cloud.assert_not_called()

    def test_bare_metadata_is_not_allowlisted(self):
        result, cloud = self._fallback_result({**PUBLIC_META, "data_type": "metadata"})
        self.assertTrue(result.get("queued"))
        cloud.assert_not_called()

    def test_client_data_type_stays_blocked(self):
        self.assertIn("client", backends.CLOUD_FALLBACK_BLOCKED)
        result, cloud = self._fallback_result({**PUBLIC_META, "data_type": "client"})
        self.assertTrue(result.get("queued"))
        cloud.assert_not_called()

    def test_cf_ai_gateway_request_shape_headers_and_parse(self):
        env = {
            "CF_AI_GATEWAY_URL": "https://gateway.example/v1/acct/air-fallback",
            "CF_AI_GATEWAY_TOKEN": "test-token",
            "CF_AI_GATEWAY_MODEL": DEFAULT_MODEL,
        }
        captured = {}

        class FakeResponse:
            status = 200

            def read(self):
                return json.dumps({
                    "choices": [{"message": {"content": json.dumps({"description": "roof", "alt_text": "roof"})}}]
                }).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=0):
            captured["url"] = request.full_url
            captured["headers"] = {key.lower(): value for key, value in request.header_items()}
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse()

        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "still.jpg"
            Image.new("RGB", (32, 24), (12, 34, 56)).save(image, "JPEG")
            with patch.dict(os.environ, env, clear=False):
                with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                    with self.assertLogs("pipeline.air.backends", level="INFO") as captured_logs:
                        backends.LOG.info("probe")
                        result = backends._cf_ai_gateway("describe the roof", str(image))
        self.assertEqual(result["description"], "roof")
        self.assertEqual(captured["url"], "https://gateway.example/v1/acct/air-fallback/compat/chat/completions")
        self.assertEqual(captured["headers"]["cf-aig-authorization"], "Bearer test-token")
        self.assertEqual(captured["headers"]["authorization"], "Bearer test-token")
        self.assertEqual(captured["body"]["model"], DEFAULT_MODEL)
        content = captured["body"]["messages"][0]["content"]
        self.assertEqual(content[0], {"type": "text", "text": "describe the roof"})
        self.assertEqual(content[1]["type"], "image_url")
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertNotIn("prompt", captured["body"])
        self.assertNotIn("images", captured["body"])
        self.assertNotIn("test-token", "\n".join(captured_logs.output))

    def _capture_gateway(self, image_path: str, env: dict):
        captured = {}

        class FakeResponse:
            status = 200

            def read(self):
                return json.dumps({
                    "choices": [{"message": {"content": json.dumps({"description": "roof"})}}]
                }).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=0):
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse()

        with patch.dict(os.environ, env, clear=False):
            with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                backends._cf_ai_gateway("describe the roof", image_path)
        return captured["body"]

    def _preview_image(self, body: dict) -> Image.Image:
        url = body["messages"][0]["content"][1]["image_url"]["url"]
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        raw = base64.b64decode(url.split(",", 1)[1])
        return Image.open(BytesIO(raw))

    def test_default_gateway_model_string(self):
        self.assertEqual(backends.DEFAULT_CF_AI_GATEWAY_MODEL, DEFAULT_MODEL)
        self.assertNotIn("llama-3.1-8b", backends.DEFAULT_CF_AI_GATEWAY_MODEL)

    def test_gateway_model_env_override_honored(self):
        env = {
            "CF_AI_GATEWAY_URL": "https://gateway.example/v1/acct/air-fallback",
            "CF_AI_GATEWAY_TOKEN": "test-token",
            "CF_AI_GATEWAY_MODEL": "workers-ai/@cf/mistralai/mistral-small-3.1-24b-instruct-override",
        }
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "still.jpg"
            Image.new("RGB", (32, 24), (12, 34, 56)).save(image, "JPEG")
            body = self._capture_gateway(str(image), env)
        self.assertEqual(body["model"], env["CF_AI_GATEWAY_MODEL"])

    def test_gateway_uses_default_model_when_env_unset(self):
        env = {
            "CF_AI_GATEWAY_URL": "https://gateway.example/v1/acct/air-fallback",
            "CF_AI_GATEWAY_TOKEN": "test-token",
        }
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "still.jpg"
            Image.new("RGB", (32, 24), (12, 34, 56)).save(image, "JPEG")
            with patch.dict(os.environ, {"CF_AI_GATEWAY_MODEL": ""}, clear=False):
                body = self._capture_gateway(str(image), env)
        self.assertEqual(body["model"], DEFAULT_MODEL)

    def test_large_image_preview_downscaled_to_1920(self):
        env = {
            "CF_AI_GATEWAY_URL": "https://gateway.example/v1/acct/air-fallback",
            "CF_AI_GATEWAY_TOKEN": "test-token",
        }
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "large.jpg"
            Image.new("RGB", (2400, 1200), (12, 34, 56)).save(image, "JPEG")
            original = image.read_bytes()
            body = self._capture_gateway(str(image), env)
            preview = self._preview_image(body)
            sent = base64.b64decode(body["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1])
        self.assertLessEqual(max(preview.size), 1920)
        self.assertEqual(preview.size, (1920, 960))
        self.assertNotEqual(sent, original)

    def test_small_image_preview_not_upscaled(self):
        env = {
            "CF_AI_GATEWAY_URL": "https://gateway.example/v1/acct/air-fallback",
            "CF_AI_GATEWAY_TOKEN": "test-token",
        }
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "small.jpg"
            Image.new("RGB", (640, 480), (12, 34, 56)).save(image, "JPEG")
            original = image.read_bytes()
            body = self._capture_gateway(str(image), env)
            preview = self._preview_image(body)
            sent = base64.b64decode(body["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1])
        self.assertEqual(preview.size, (640, 480))
        self.assertNotEqual(sent, original)

    def test_preview_strips_exif_gps_and_xmp(self):
        env = {
            "CF_AI_GATEWAY_URL": "https://gateway.example/v1/acct/air-fallback",
            "CF_AI_GATEWAY_TOKEN": "test-token",
        }
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "gps.jpg"
            still = Image.new("RGB", (80, 60), (12, 34, 56))
            exif = still.getexif()
            exif[0x8825] = {1: "N", 2: (40.0, 0.0, 0.0), 3: "W", 4: (74.0, 0.0, 0.0)}
            still.save(image, "JPEG", exif=exif)
            raw = image.read_bytes()
            xmp = b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>gps</x:xmpmeta>"
            app1 = b"\xff\xe1" + (len(xmp) + 2).to_bytes(2, "big") + xmp
            image.write_bytes(raw[:2] + app1 + raw[2:])
            self.assertIn(b"http://ns.adobe.com/xap/1.0/", image.read_bytes())
            body = self._capture_gateway(str(image), env)
            preview = self._preview_image(body)
            sent = base64.b64decode(body["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1])
        self.assertFalse(preview.getexif())
        self.assertNotIn(b"http://ns.adobe.com/xap/1.0/", sent)
        self.assertNotIn(b"Exif", sent)
