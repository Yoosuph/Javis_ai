from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GROK_AUTH = Path.home() / ".grok" / "auth.json"
TOKEN_URL = "https://auth.x.ai/oauth2/token"
DEFAULT_CLIENT_ID = "b1a00492-073a-47ea-816f-4c329264a828"


def _parse_exp(raw: str) -> datetime | None:
    if not raw:
        return None
    text = raw.strip().replace("Z", "+00:00")
    try:
        if "." in text:
            head, frac_tz = text.split(".", 1)
            sign_at = max(frac_tz.rfind("+"), frac_tz.rfind("-"))
            if sign_at > 0:
                frac, tz = frac_tz[:sign_at], frac_tz[sign_at:]
            else:
                frac, tz = frac_tz, "+00:00"
            frac = "".join(c for c in frac if c.isdigit())[:6].ljust(6, "0")
            text = f"{head}.{frac}{tz}"
        return datetime.fromisoformat(text)
    except Exception:
        return None


def _read_auth() -> dict[str, Any]:
    if not GROK_AUTH.is_file():
        return {}
    try:
        data = json.loads(GROK_AUTH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _session_entry() -> tuple[str, dict[str, Any]] | None:
    data = _read_auth()
    best: tuple[str, dict[str, Any]] | None = None
    for key, entry in data.items():
        if not isinstance(entry, dict):
            continue
        if not (entry.get("key") or entry.get("access_token")):
            continue
        if "auth.x.ai" in key or entry.get("oidc_issuer") == "https://auth.x.ai":
            return key, entry
        if best is None:
            best = (key, entry)
    return best


def session_public() -> dict[str, Any]:
    found = _session_entry()
    if not found:
        return {
            "signed_in": False,
            "source": None,
            "name": None,
            "hint": "Run grok login to sign in with your X account.",
        }
    _key, entry = found
    name = (entry.get("first_name") or "").strip() or None
    exp = _parse_exp(str(entry.get("expires_at") or ""))
    return {
        "signed_in": True,
        "source": "grok-cli",
        "name": name,
        "expires_at": entry.get("expires_at"),
        "fresh": bool(exp and exp > datetime.now(timezone.utc)),
        "hint": f"Using Grok CLI session{f' · {name}' if name else ''}.",
    }


def _write_entry(slot: str, entry: dict[str, Any]) -> None:
    data = _read_auth()
    data[slot] = entry
    tmp = GROK_AUTH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(GROK_AUTH)
    try:
        os.chmod(GROK_AUTH, 0o600)
    except OSError:
        pass


def _refresh(slot: str, entry: dict[str, Any]) -> dict[str, Any]:
    refresh = (entry.get("refresh_token") or "").strip()
    if not refresh:
        return entry
    client_id = (entry.get("oidc_client_id") or DEFAULT_CLIENT_ID).strip()
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": client_id,
        }
    ).encode()
    req = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "javis/0.1",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    token = payload.get("access_token") or payload.get("key")
    if not token:
        return entry
    entry = dict(entry)
    entry["key"] = token
    if payload.get("refresh_token"):
        entry["refresh_token"] = payload["refresh_token"]
    expires_in = payload.get("expires_in")
    if expires_in:
        exp = datetime.now(timezone.utc).timestamp() + int(expires_in)
        entry["expires_at"] = datetime.fromtimestamp(exp, tz=timezone.utc).isoformat()
    _write_entry(slot, entry)
    return entry


def grok_cli_token() -> str:
    found = _session_entry()
    if not found:
        return ""
    slot, entry = found
    exp = _parse_exp(str(entry.get("expires_at") or ""))
    now = datetime.now(timezone.utc)
    if exp is None or exp.timestamp() - now.timestamp() < 300:
        try:
            entry = _refresh(slot, entry)
        except Exception:
            pass
    return str(entry.get("key") or entry.get("access_token") or "").strip()


def resolve_xai_token(explicit_key: str = "") -> tuple[str, str]:
    """Return (token, source). Prefers Grok CLI / X login, then XAI_API_KEY."""
    explicit = (explicit_key or os.getenv("XAI_API_KEY") or "").strip()
    session = grok_cli_token()
    if session:
        return session, "grok-cli"
    if explicit:
        return explicit, "api-key"
    return "", "none"
