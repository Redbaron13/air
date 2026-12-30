"""Cloud fallback stays off by default and never sends blocked classes to cloud."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pipeline.air import backends


PUBLIC_META = {
    "item_id": "still-1",
    "data_type": "media_metadata",
    "sensitivity": "public",
    "cloud_b_allowed": True,
    "clearance_status": "cleared",
    "gps_stripped": True,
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
