from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

from javis.auth_xai import resolve_xai_token, session_public
from javis.config import ROOT

SETTINGS_PATH = ROOT / "data" / "settings.json"
_lock = threading.Lock()

PROVIDER_PRESETS = {
    "xai": {
        "label": "Grok (X account)",
        "kind": "xai",
        "base_url": "https://api.x.ai/v1",
        "model": "grok-4.20-0309-non-reasoning",
        "auth": "grok-cli",
    },
    "openai": {
        "label": "OpenAI",
        "kind": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "auth": "api-key",
    },
    "groq": {
        "label": "Groq",
        "kind": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "auth": "api-key",
    },
    "openrouter": {
        "label": "OpenRouter",
        "kind": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openai/gpt-4o-mini",
        "auth": "api-key",
    },
    "ollama": {
        "label": "Ollama (local)",
        "kind": "openai",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "llama3.2",
        "auth": "api-key",
        "api_key": "ollama",
    },
}

VOICES = [
    {
        "id": "piper-alan",
        "label": "Alan · local British",
        "engine": "piper",
        "piper": "en_GB-alan-medium",
        "note": "Calm RP. On this laptop. No cloud.",
    },
    {
        "id": "piper-north",
        "label": "Northern · local British",
        "engine": "piper",
        "piper": "en_GB-northern_english_male-medium",
        "note": "More character, still local.",
    },
    {
        "id": "xai-leo",
        "label": "Leo · xAI",
        "engine": "xai",
        "voice_id": "leo",
        "note": "Authoritative. Uses your Grok login. Not a film clone.",
    },
    {
        "id": "xai-rex",
        "label": "Rex · xAI",
        "engine": "xai",
        "voice_id": "rex",
        "note": "Clear and even. Uses your Grok login.",
    },
]


def _default() -> dict[str, Any]:
    return {
        "active_provider": "xai",
        "voice": "piper-alan",
        "providers": {
            "xai": {
                "id": "xai",
                **PROVIDER_PRESETS["xai"],
                "api_key": "",
            }
        },
    }


def _load() -> dict[str, Any]:
    if not SETTINGS_PATH.is_file():
        return _default()
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return _default()
    base = _default()
    if isinstance(data, dict):
        base.update({k: data[k] for k in data if k in ("active_provider", "voice", "providers")})
        if isinstance(data.get("providers"), dict):
            merged = base["providers"]
            merged.update(data["providers"])
            base["providers"] = merged
    if "xai" not in base["providers"]:
        base["providers"]["xai"] = {"id": "xai", **PROVIDER_PRESETS["xai"], "api_key": ""}
    return base


def _save(data: dict[str, Any]) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(SETTINGS_PATH)
    try:
        os.chmod(SETTINGS_PATH, 0o600)
    except OSError:
        pass


def get() -> dict[str, Any]:
    with _lock:
        return _load()


def voice_spec(voice_id: str | None = None) -> dict[str, Any]:
    vid = voice_id or get().get("voice") or "piper-alan"
    for item in VOICES:
        if item["id"] == vid:
            return item
    return VOICES[0]


def active_provider() -> dict[str, Any]:
    data = get()
    pid = data.get("active_provider") or "xai"
    providers = data.get("providers") or {}
    prov = providers.get(pid) or providers.get("xai") or {}
    return dict(prov)


def provider_ready(prov: dict[str, Any] | None = None) -> bool:
    prov = prov or active_provider()
    kind = prov.get("kind") or "openai"
    if kind == "xai":
        token, _src = resolve_xai_token(str(prov.get("api_key") or ""))
        return bool(token)
    key = (prov.get("api_key") or "").strip()
    url = (prov.get("base_url") or "").strip()
    model = (prov.get("model") or "").strip()
    return bool(url and model and (key or "11434" in url or "localhost" in url))


def brain_mode() -> str:
    prov = active_provider()
    if provider_ready(prov):
        return str(prov.get("id") or prov.get("label") or "cloud")
    return "local"


def public_view() -> dict[str, Any]:
    data = get()
    providers = []
    for pid, raw in (data.get("providers") or {}).items():
        key = (raw.get("api_key") or "").strip()
        providers.append(
            {
                "id": pid,
                "label": raw.get("label") or pid,
                "kind": raw.get("kind") or "openai",
                "base_url": raw.get("base_url") or "",
                "model": raw.get("model") or "",
                "auth": raw.get("auth") or "api-key",
                "has_key": bool(key),
                "key_hint": _mask(key) if key else "",
                "ready": provider_ready(raw if raw.get("id") else {**raw, "id": pid}),
            }
        )
    return {
        "active_provider": data.get("active_provider"),
        "voice": data.get("voice"),
        "providers": providers,
        "voices": VOICES,
        "presets": [
            {"id": k, "label": v["label"], "base_url": v["base_url"], "model": v["model"]}
            for k, v in PROVIDER_PRESETS.items()
            if k != "xai"
        ],
        "auth": session_public(),
        "brain": brain_mode(),
        "brain_ready": provider_ready(),
    }


def set_active(provider_id: str) -> dict[str, Any]:
    with _lock:
        data = _load()
        if provider_id not in data["providers"]:
            raise ValueError("Unknown provider")
        data["active_provider"] = provider_id
        _save(data)
    return public_view()


def set_voice(voice_id: str) -> dict[str, Any]:
    if not any(v["id"] == voice_id for v in VOICES):
        raise ValueError("Unknown voice")
    with _lock:
        data = _load()
        data["voice"] = voice_id
        _save(data)
    return public_view()


def upsert_provider(payload: dict[str, Any]) -> dict[str, Any]:
    label = (payload.get("label") or "").strip() or "Custom"
    base_url = (payload.get("base_url") or "").strip().rstrip("/")
    model = (payload.get("model") or "").strip()
    api_key = (payload.get("api_key") or "").strip()
    preset = (payload.get("preset") or "").strip()
    if preset in PROVIDER_PRESETS and preset != "xai":
        stock = PROVIDER_PRESETS[preset]
        base_url = base_url or stock["base_url"]
        model = model or stock["model"]
        label = label if payload.get("label") else stock["label"]
        if preset == "ollama" and not api_key:
            api_key = "ollama"
    if (payload.get("id") or "").strip() == "xai":
        with _lock:
            data = _load()
            slot = data["providers"].setdefault("xai", {"id": "xai", **PROVIDER_PRESETS["xai"], "api_key": ""})
            if model:
                slot["model"] = model
            if api_key:
                slot["api_key"] = api_key
            data["active_provider"] = "xai"
            _save(data)
        return public_view()
    if not base_url or not model:
        raise ValueError("Base URL and model are required")
    pid = (payload.get("id") or "").strip()
    if not pid:
        slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") or "custom"
        pid = slug
        with _lock:
            data = _load()
            n = 2
            while pid in data["providers"]:
                pid = f"{slug}-{n}"
                n += 1
    with _lock:
        data = _load()
        existing = data["providers"].get(pid, {})
        if not api_key:
            api_key = existing.get("api_key") or ""
        data["providers"][pid] = {
            "id": pid,
            "label": label,
            "kind": "openai",
            "base_url": base_url,
            "model": model,
            "auth": "api-key",
            "api_key": api_key,
        }
        if payload.get("activate", True):
            data["active_provider"] = pid
        _save(data)
    return public_view()


def delete_provider(provider_id: str) -> dict[str, Any]:
    if provider_id == "xai":
        raise ValueError("The Grok / X account slot stays.")
    with _lock:
        data = _load()
        data["providers"].pop(provider_id, None)
        if data.get("active_provider") == provider_id:
            data["active_provider"] = "xai"
        _save(data)
    return public_view()


def _mask(key: str) -> str:
    if len(key) <= 8:
        return "••••"
    return f"{key[:3]}…{key[-4:]}"
