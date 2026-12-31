"""Vision backends. Local Ollama is the default when OLLAMA_URL is set. Azure is optional."""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import urllib.parse
import urllib.request
from pathlib import Path

LOG = logging.getLogger("pipeline.air.backends")
CLOUD_FALLBACK_MODES = frozenset({"off", "nonsensitive"})
CLOUD_FALLBACK_ALLOWLIST = frozenset({
    "media_metadata",
    "captions",
    "public_docs",
})
CLOUD_FALLBACK_BLOCKED = frozenset({
    "opra",
    "legal",
    "medical",
    "benefits",
    "privileged",
    "client",
})
DEFAULT_CF_AI_GATEWAY_MODEL = "workers-ai/@cf/mistralai/mistral-small-3.1-24b-instruct"
CLOUD_PREVIEW_MAX_SIDE = 1920


class BackendError(RuntimeError):
    pass


REMOTE_CLOUD_BACKENDS = frozenset({"azure", "cf-ai-gateway"})
_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")


def is_local_ollama_url(url: str) -> bool:
    """Return True only for loopback, RFC1918 private LAN, or Tailscale CGNAT HTTP(S) Ollama URLs."""
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip in _TAILSCALE_NET


def assert_cloud_ai_allowed(asset_meta: dict | None, *, allow_cloud_public: bool = False) -> None:
    """Decision 7A: Fail-closed privacy gate before any remote cloud AI call."""
    if not allow_cloud_public:
        raise BackendError("Cloud AI requires explicit allow_cloud_public=True (default: local Ollama only).")
    meta = asset_meta or {}
    if meta.get("sensitivity") != "public":
        raise BackendError("Cloud AI refused: sensitivity must be 'public'.")
    if meta.get("cloud_b_allowed") is not True:
        raise BackendError("Cloud AI refused: cloud_b_allowed must be True.")
    if meta.get("clearance_status") != "cleared":
        raise BackendError("Cloud AI refused: clearance_status must be 'cleared'.")
    if meta.get("gps_stripped") is not True:
        raise BackendError("Cloud AI refused: preview must have GPS/EXIF stripped first.")


def cloud_fallback_mode(environ=None) -> str:
    env = os.environ if environ is None else environ
    raw = env.get("AIR_CLOUD_FALLBACK")
    if raw is None or str(raw).strip() == "":
        return "off"
    mode = str(raw).strip().lower()
    if mode not in CLOUD_FALLBACK_MODES:
        raise BackendError(
            f"AIR_CLOUD_FALLBACK must be 'off' or 'nonsensitive' (got {raw!r}). Refusing to start."
        )
    return mode


def ollama_healthy(url: str | None = None) -> bool:
    base = (url or os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    if not is_local_ollama_url(base):
        return False
    request = urllib.request.Request(f"{base}/api/tags", method="GET")
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            return 200 <= getattr(response, "status", 200) < 300
    except Exception:
        return False


def _item_type(asset_meta: dict | None) -> str:
    meta = asset_meta or {}
    for key in ("data_type", "record_class", "schema", "sensitivity"):
        value = str(meta.get(key) or "").strip().lower()
        if value:
            return value
    return "unclassified"


def _cloud_ok(value) -> bool:
    return value is True or value == 1 or str(value).strip().lower() in {"1", "true", "y", "yes"}


def _cloud_job_allowed(asset_meta: dict | None) -> bool:
    meta = asset_meta or {}
    if str(meta.get("clearance_status") or "").strip().lower() != "cleared":
        return False
    client_status = str(meta.get("client_status") or "").strip().lower()
    if client_status in {"unknown"}:
        return False
    ownership = str(meta.get("ownership") or "").strip().lower()
    if ownership == "own":
        return True
    if ownership == "client" and _cloud_ok(meta.get("cloud_ok")):
        return True
    return False


def _cloud_fallback_blocked(asset_meta: dict | None) -> bool:
    meta = asset_meta or {}
    if not _cloud_job_allowed(meta):
        return True
    values = [
        str(meta.get("data_type") or ""),
        str(meta.get("record_class") or ""),
        str(meta.get("schema") or ""),
        str(meta.get("sensitivity") or ""),
        str(meta.get("table") or ""),
    ]
    joined = " ".join(values).lower()
    if "priv." in joined or joined.startswith("priv") or " priv" in f" {joined}":
        return True
    tokens = {part.strip() for part in joined.replace("/", " ").replace(".", " ").split() if part.strip()}
    return bool(tokens & CLOUD_FALLBACK_BLOCKED)


def _cloud_fallback_allowlisted(asset_meta: dict | None) -> bool:
    meta = asset_meta or {}
    values = {
        str(meta.get("data_type") or "").strip().lower(),
        str(meta.get("record_class") or "").strip().lower(),
        str(meta.get("item_type") or "").strip().lower(),
    }
    return bool(values & CLOUD_FALLBACK_ALLOWLIST)


def _queued_until_ollama(asset_meta: dict | None, reason: str) -> dict:
    meta = asset_meta or {}
    return {
        "queued": True,
        "skipped": True,
        "note": "Queued until local Ollama is back.",
        "reason": reason,
        "item_id": meta.get("item_id"),
        "item_type": _item_type(meta),
        "description": None,
        "alt_text": None,
        "tags": [],
        "proposed": [],
    }


def resolve_backend() -> str:
    cloud_fallback_mode()
    choice = os.environ.get("AIR_VISION_BACKEND", "").strip().lower()
    if choice == "azure":
        if not os.environ.get("AZURE_OPENAI_API_KEY"):
            raise BackendError("AIR_VISION_BACKEND=azure requires AZURE_OPENAI_API_KEY")
        return "azure"
    if choice == "cf-ai-gateway":
        if not os.environ.get("CF_AI_GATEWAY_URL"):
            raise BackendError("AIR_VISION_BACKEND=cf-ai-gateway requires CF_AI_GATEWAY_URL")
        return "cf-ai-gateway"
    if choice in {"ollama", "skip"}:
        return choice
    if os.environ.get("OLLAMA_URL"):
        return "ollama"
    return "skip"


# Capture and shot fields belong to EXIF. A vision model is not allowed to set them.
_TELEMETRY_KEYS = {
    "latitude",
    "longitude",
    "altitude_m",
    "altitude",
    "altitude_meters",
    "gps",
    "gps_valid",
    "captured_at",
    "captured_at_local",
    "utc_offset",
    "gimbal_pitch",
    "gimbal_pitch_deg",
    "gimbal_yaw",
    "gimbal_yaw_deg",
    "flight_yaw_deg",
    "flight_roll_deg",
    "rel_altitude_m",
    "heading_deg",
    "sensor_model",
    "focal_length_mm",
    "focal_length",
    "orientation",
    "camera_make",
    "lens_model",
    "iso",
    "shutter_speed",
    "aperture",
    "camera_serial",
    "shot_characteristic",
    "drone_angle",
    "altitude_band",
    "shot_type_from_exif",
    "exif_basis",
    "camera_perspective",
    "shot_type_matches_exif",
    "facing_compass",
    "facing_relative",
    "facing_side",
    "facing_reference",
    "viewed_from",
    "mapping_role",
}
_DROP_BLOCKS = {"capture", "address", "flight"}


def sanitize_model_output(raw) -> dict:
    """Keep model content. Drop GPS, time, gimbal, and other EXIF fields."""
    if not isinstance(raw, dict):
        return {}
    return _strip_telemetry(raw)


def _strip_telemetry(value):
    if isinstance(value, list):
        return [_strip_telemetry(item) for item in value]
    if not isinstance(value, dict):
        return value
    cleaned = {}
    for key, item in value.items():
        if key in _DROP_BLOCKS or key in _TELEMETRY_KEYS:
            continue
        cleaned[key] = _strip_telemetry(item) if isinstance(item, (dict, list)) else item
    return cleaned


def complete_json(
    backend: str,
    prompt: str,
    image_path: str | None = None,
    *,
    asset_meta: dict | None = None,
    allow_cloud_public: bool = False,
) -> dict:
    mode = cloud_fallback_mode()
    if backend == "skip":
        return {
            "skipped": True,
            "note": "No vision backend was called.",
            "description": None,
            "alt_text": None,
            "tags": [],
            "proposed": [],
        }
    if backend == "ollama":
        ollama_url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
        healthy = ollama_healthy(ollama_url)
        if healthy:
            if not is_local_ollama_url(ollama_url):
                assert_cloud_ai_allowed(asset_meta, allow_cloud_public=allow_cloud_public)
            return sanitize_model_output(_ollama(prompt, image_path))
        if mode != "nonsensitive":
            raise BackendError("Local Ollama health check failed and AIR_CLOUD_FALLBACK is off.")
        if _cloud_fallback_blocked(asset_meta) or not _cloud_fallback_allowlisted(asset_meta):
            return _queued_until_ollama(asset_meta, "blocked-or-not-allowlisted")
        assert_cloud_ai_allowed(asset_meta, allow_cloud_public=allow_cloud_public)
        meta = asset_meta or {}
        LOG.info(
            "cloud_fallback item_id=%s item_type=%s backend=%s reason=%s",
            meta.get("item_id") or "unknown",
            _item_type(meta),
            "cf-ai-gateway",
            "ollama_unhealthy",
        )
        return sanitize_model_output(_cf_ai_gateway(prompt, image_path))
    if backend == "azure":
        assert_cloud_ai_allowed(asset_meta, allow_cloud_public=allow_cloud_public)
        return sanitize_model_output(_azure(prompt, image_path))
    if backend == "cf-ai-gateway":
        assert_cloud_ai_allowed(asset_meta, allow_cloud_public=allow_cloud_public)
        return sanitize_model_output(_cf_ai_gateway(prompt, image_path))
    raise BackendError(f"unknown vision backend: {backend}")


def _ollama(prompt: str, image_path: str | None) -> dict:
    base = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    payload = {
        "model": os.environ.get("OLLAMA_VISION_MODEL", "qwen2.5-vl:3b"),
        "prompt": prompt,
        "stream": False,
        "format": "json",
    }
    if image_path:
        import base64

        payload["images"] = [base64.b64encode(Path(image_path).read_bytes()).decode("ascii")]
    return _post_json(f"{base}/api/generate", payload, headers={"Content-Type": "application/json"})


def cloud_preview_jpeg(image_path: str) -> bytes:
    """Return a metadata-stripped JPEG preview. Never upscales. Longest side max 1920."""
    from io import BytesIO

    from PIL import Image, ImageOps

    try:
        with Image.open(image_path) as source:
            image = ImageOps.exif_transpose(source)
            image = image.convert("RGB")
            width, height = image.size
            longest = max(width, height)
            if longest > CLOUD_PREVIEW_MAX_SIDE:
                scale = CLOUD_PREVIEW_MAX_SIDE / longest
                image = image.resize(
                    (max(1, round(width * scale)), max(1, round(height * scale))),
                    Image.Resampling.LANCZOS,
                )
            preview = Image.new("RGB", image.size)
            preview.paste(image)
            buffer = BytesIO()
            preview.save(buffer, format="JPEG", quality=85)
            return buffer.getvalue()
    except Exception as exc:  # noqa: BLE001 - fail closed without sending original bytes
        raise BackendError(f"Cloud preview failed: {exc.__class__.__name__}") from exc


def _cf_ai_gateway(prompt: str, image_path: str | None) -> dict:
    endpoint = (os.environ.get("CF_AI_GATEWAY_URL") or "").rstrip("/")
    token = os.environ.get("CF_AI_GATEWAY_TOKEN") or ""
    if not endpoint or not token:
        raise BackendError("Cloud fallback requires CF_AI_GATEWAY_URL and CF_AI_GATEWAY_TOKEN from the environment.")
    model = (os.environ.get("CF_AI_GATEWAY_MODEL") or DEFAULT_CF_AI_GATEWAY_MODEL).strip()
    content: list[dict] = [{"type": "text", "text": prompt}]
    if image_path:
        import base64

        encoded = base64.b64encode(cloud_preview_jpeg(image_path)).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
    }
    raw = _post_json(
        f"{endpoint}/compat/chat/completions",
        payload,
        headers={
            "Content-Type": "application/json",
            "cf-aig-authorization": f"Bearer {token}",
            "Authorization": f"Bearer {token}",
        },
    )
    message = raw.get("choices", [{}])[0].get("message", {}).get("content", "{}")
    return _load_json(message)


def _azure(prompt: str, image_path: str | None) -> dict:
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://bam-pipeline.openai.azure.com").rstrip("/")
    deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
    url = f"{endpoint}/openai/deployments/{deployment}/chat/completions?api-version=2024-10-21"
    content = [{"type": "text", "text": prompt}]
    if image_path:
        import base64

        encoded = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
    payload = {
        "messages": [{"role": "user", "content": content}],
        "response_format": {"type": "json_object"},
    }
    raw = _post_json(
        url,
        payload,
        headers={
            "Content-Type": "application/json",
            "api-key": os.environ["AZURE_OPENAI_API_KEY"],
        },
    )
    message = raw.get("choices", [{}])[0].get("message", {}).get("content", "{}")
    return _load_json(message)


def _post_json(url: str, payload: dict, headers: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - surface backend failure without secrets
        raise BackendError(f"vision backend request failed: {exc.__class__.__name__}") from exc
    if "response" in body:
        return _load_json(body.get("response") or "{}")
    return body


def _load_json(value) -> dict:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {"unparsed": str(value)[:500]}
    return parsed if isinstance(parsed, dict) else {"value": parsed}
