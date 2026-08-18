from __future__ import annotations

import json
import re
from typing import Any

VISUAL = {"weather", "math", "code", "list", "table", "comparison", "definition"}
CARD_RE = re.compile(r"(?:^|\n)\s*CARD:\s*", re.IGNORECASE)


def extract_card(text: str) -> tuple[str, dict[str, Any] | None]:
    raw = (text or "").strip()
    if not raw:
        return "", None
    match = None
    for found in CARD_RE.finditer(raw):
        match = found
    if match is None:
        return raw, None
    spoken = raw[: match.start()].strip()
    blob = raw[match.end() :].strip()
    payload = _parse_json(blob)
    if payload is None:
        return spoken or raw, None
    card = _normalize(payload)
    if card is None:
        return spoken or raw, None
    return spoken or raw, card


def _parse_json(blob: str) -> dict[str, Any] | None:
    blob = blob.strip().strip("`")
    if blob.lower().startswith("json"):
        blob = blob[4:].strip()
    try:
        data = json.loads(blob)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        start, end = blob.find("{"), blob.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(blob[start : end + 1])
                return data if isinstance(data, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _normalize(data: dict[str, Any]) -> dict[str, Any] | None:
    kind = str(data.get("type") or "text").strip().lower()
    if kind in {"text", "none", "chat", "joke"}:
        return None
    if kind == "comparison":
        kind = "table"
    if kind not in VISUAL:
        body = data.get("body") or data.get("text") or data.get("content")
        if not body and not data.get("title"):
            return None
        kind = "definition"
    title = str(data.get("title") or "").strip()
    payload = data.get("data")
    if not isinstance(payload, dict):
        payload = {k: v for k, v in data.items() if k not in {"type", "title"}}
    if kind == "weather":
        if not (payload.get("temp") or payload.get("condition")):
            return None
    elif kind == "math":
        steps = payload.get("steps") or data.get("steps") or []
        answer = payload.get("answer") or data.get("answer")
        if not steps and not answer:
            return None
        payload = {"steps": [str(s) for s in steps], "answer": str(answer or "")}
    elif kind == "code":
        code = payload.get("code") or data.get("code") or ""
        if not str(code).strip():
            return None
        payload = {
            "language": str(payload.get("language") or data.get("language") or "text"),
            "code": str(code),
        }
    elif kind == "list":
        items = payload.get("items") or data.get("items") or []
        if not items:
            return None
        payload = {"items": [str(i) for i in items]}
    elif kind == "table":
        headers = payload.get("headers") or data.get("headers") or []
        rows = payload.get("rows") or data.get("rows") or []
        if not rows:
            return None
        payload = {"headers": [str(h) for h in headers], "rows": rows}
    elif kind == "definition":
        body = str(payload.get("body") or payload.get("text") or data.get("body") or "").strip()
        if not body:
            return None
        payload = {"body": body}
    return {"type": kind, "title": title, "data": payload}
