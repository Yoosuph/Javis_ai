from __future__ import annotations

import json
import re
from typing import Any

VISUAL = {
    "weather",
    "math",
    "code",
    "list",
    "table",
    "comparison",
    "definition",
    "board",
    "chart",
}
CARD_RE = re.compile(r"(?:^|\n)\s*(?:CARD|BOARD):\s*", re.IGNORECASE)


def extract_card(text: str) -> tuple[str, dict[str, Any] | None]:
    raw = (text or "").strip()
    if not raw:
        return "", None
    match = None
    for found in CARD_RE.finditer(raw):
        match = found
    if match is not None:
        spoken = raw[: match.start()].strip()
        blob = raw[match.end() :].strip()
        blob = re.split(r"\n\s*(?:MEMORY|ACTION):", blob, maxsplit=1)[0].strip()
        payload = _parse_json(blob)
        card = _normalize(payload) if payload else None
        if card is not None:
            return spoken or raw, card
    for start, payload in reversed(_json_objects(raw)):
        card = _normalize(payload)
        if card is None:
            continue
        spoken = raw[:start].strip()
        spoken = re.sub(r"(?:^|\n)\s*(?:CARD|BOARD)\s*:\s*$", "", spoken).strip()
        return spoken or raw, card
    if match is not None:
        return raw[: match.start()].strip() or raw, None
    return raw, None


def _json_objects(text: str) -> list[tuple[int, dict[str, Any]]]:
    found: list[tuple[int, dict[str, Any]]] = []
    i = 0
    n = len(text or "")
    while i < n:
        start = text.find("{", i)
        if start < 0:
            break
        depth = 0
        in_str = False
        esc = False
        end = -1
        for j in range(start, n):
            ch = text[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = j
                    break
        if end < 0:
            break
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            i = start + 1
            continue
        if isinstance(data, dict) and ("type" in data or "strokes" in data or "chart" in data):
            found.append((start, data))
        i = end + 1
    return found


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
    kind = str(data.get("type") or "").strip().lower()
    if not kind:
        if data.get("strokes"):
            kind = "board"
        elif data.get("values") or data.get("series") or data.get("chart"):
            kind = "chart"
        elif data.get("items"):
            kind = "list"
        elif data.get("rows"):
            kind = "table"
        else:
            kind = "text"
    if kind in {"text", "none", "chat", "joke"}:
        return None
    if kind == "comparison":
        kind = "table"
    if kind in {"graph", "plot", "histogram"}:
        kind = "chart"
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
    elif kind == "board":
        strokes = payload.get("strokes") or data.get("strokes") or []
        if not strokes:
            return None
        clean = []
        for item in strokes:
            if isinstance(item, str):
                clean.append({"k": "p", "s": item})
            elif isinstance(item, dict):
                kind_s = str(item.get("k") or item.get("kind") or "p").lower()
                kind_s = {
                    "heading": "h",
                    "title": "h",
                    "text": "p",
                    "line": "p",
                    "para": "p",
                    "paragraph": "p",
                    "bullet": "ul",
                    "item": "ul",
                    "formula": "eq",
                    "result": "box",
                }.get(kind_s, kind_s)
                if kind_s in {"chart", "bar", "line", "pie", "donut", "area", "hbar", "radar", "scatter"}:
                    vals = item.get("values") or []
                    series = item.get("series")
                    if not vals and not series:
                        continue
                    clean.append(
                        {
                            "k": "chart",
                            "chart": str(item.get("chart") or ("bar" if kind_s == "chart" else kind_s)),
                            "labels": list(item.get("labels") or []),
                            "values": list(vals),
                            "series": series,
                        }
                    )
                elif kind_s == "gauge":
                    clean.append(
                        {
                            "k": "gauge",
                            "s": item.get("s") if item.get("s") is not None else item.get("value", 0),
                            "label": item.get("label") or item.get("title") or "",
                        }
                    )
                elif kind_s == "flow":
                    steps = item.get("s") or item.get("steps") or []
                    if isinstance(steps, str):
                        steps = [p.strip() for p in steps.split(">") if p.strip()]
                    if steps:
                        clean.append({"k": "flow", "s": [str(x) for x in steps]})
                elif kind_s == "table":
                    clean.append(
                        {
                            "k": "table",
                            "headers": list(item.get("headers") or []),
                            "rows": list(item.get("rows") or []),
                        }
                    )
                elif item.get("s") is not None or item.get("text"):
                    clean.append(
                        {
                            "k": kind_s,
                            "s": item.get("s") if item.get("s") is not None else item.get("text"),
                        }
                    )
        if not clean:
            return None
        payload = {"strokes": clean}
    elif kind == "chart":
        labels = payload.get("labels") or data.get("labels") or []
        values = payload.get("values") or data.get("values") or []
        series = payload.get("series") or data.get("series")
        chart = str(payload.get("chart") or payload.get("kind") or data.get("chart") or "bar")
        if kind == "histogram" or chart == "histogram":
            chart = "bar"
        if not values and not series:
            return None
        payload = {
            "chart": chart,
            "labels": list(labels),
            "values": list(values),
            "series": series,
        }
    return {"type": kind, "title": title, "data": payload}


def estimate_size(card: dict[str, Any] | None) -> tuple[int, int]:
    if not card:
        return 420, 260
    kind = str(card.get("type") or "")
    data = card.get("data") or {}
    if kind == "chart":
        n = len(data.get("labels") or data.get("values") or [])
        chart = str(data.get("chart") or "bar")
        w = 520 if n < 6 else min(760, 400 + n * 38)
        h = 400 if chart in {"pie", "donut", "radar"} else 380
        return w, h
    if kind == "code":
        n = str(data.get("code") or "").count("\n") + 3
        return 540, min(740, 150 + n * 22)
    if kind == "board":
        strokes = data.get("strokes") or []
        extra = 0
        n = 0
        for st in strokes:
            k = str(st.get("k") if isinstance(st, dict) else "p")
            if k == "chart":
                extra += 230
            elif k == "gauge":
                extra += 140
            elif k == "flow":
                extra += 70
            elif k == "table":
                extra += 36 + 26 * len((st or {}).get("rows") or [])
            else:
                n += 1
        return min(640, 480 + (40 if extra else 0)), min(820, 140 + n * 34 + extra)
    if kind == "weather":
        return 400, 320
    if kind == "math":
        return 480, min(680, 180 + 32 * len(data.get("steps") or []))
    if kind == "list":
        return 440, min(680, 140 + 28 * len(data.get("items") or []))
    if kind == "table":
        return 520, min(700, 160 + 28 * len(data.get("rows") or []))
    return 460, 300


def board_from_spoken(spoken: str, title: str = "") -> dict[str, Any] | None:
    text = (spoken or "").strip()
    if not text:
        return None
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    if len(parts) < 2 and len(text) < 90:
        return None
    strokes: list[dict[str, Any]] = []
    if title:
        strokes.append({"k": "h", "s": title[:80]})
    for part in parts[:10]:
        strokes.append({"k": "p", "s": part[:180]})
    return {"type": "board", "title": title or "Notes", "data": {"strokes": strokes}}


def list_from_items(title: str, items: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    names: list[str] = []
    for item in items or []:
        name = str(item.get("name") or item.get("path") or "").strip()
        if name:
            names.append(name[:120])
        if len(names) >= 12:
            break
    if not names:
        return None
    return {"type": "list", "title": title or "Results", "data": {"items": names}}
