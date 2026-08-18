from __future__ import annotations

import re
from typing import Any

from javis.card import extract_card

_VISUAL_ASK = re.compile(
    r"\b(chart|graphs?|plots?|diagram|timeline|visual(?:ly)?|draw|sketch|"
    r"holograph\w*|board|slate|canvas|"
    r"show (?:it|me)|see it|put it (?:up|on)|write (?:it|this)|"
    r"explain)\b",
    re.I,
)
_CHART_ASK = re.compile(r"\b(chart|graphs?|plots?|diagram|timeline)\b", re.I)
_AGAIN = re.compile(
    r"\b(again|once more|fire it|show it again|do it again|redraw|same (?:one|chart|board))\b",
    re.I,
)


def wants_visual(text: str) -> bool:
    return bool(_VISUAL_ASK.search(text or ""))


def wants_chart(text: str) -> bool:
    return bool(_CHART_ASK.search(text or ""))


def wants_again(text: str) -> bool:
    return bool(_AGAIN.search(text or ""))


def has_chart_data(card: dict[str, Any] | None) -> bool:
    if not card:
        return False
    if card.get("type") == "chart":
        data = card.get("data") or {}
        return bool(data.get("values") or data.get("series"))
    if card.get("type") == "board":
        for st in (card.get("data") or {}).get("strokes") or []:
            if isinstance(st, dict) and st.get("k") == "chart":
                if st.get("values") or st.get("series"):
                    return True
    return False


def has_substance(card: dict[str, Any] | None) -> bool:
    if not card:
        return False
    if has_chart_data(card):
        return True
    kind = str(card.get("type") or "")
    data = card.get("data") or {}
    if kind == "list" and data.get("items"):
        return True
    if kind == "table" and data.get("rows"):
        return True
    if kind == "math" and (data.get("steps") or data.get("answer")):
        return True
    if kind == "code" and data.get("code"):
        return True
    if kind == "weather" and (data.get("temp") or data.get("condition")):
        return True
    if kind == "board":
        texts = _stroke_texts(card)
        useful = [t for t in texts if len(t) > 8]
        return len(useful) >= 2
    if kind == "definition" and data.get("body"):
        return len(str(data.get("body"))) > 20
    return False


def is_echo(card: dict[str, Any] | None, user: str, spoken: str) -> bool:
    if not card:
        return False
    if has_chart_data(card):
        return False
    texts = _stroke_texts(card)
    if not texts:
        return False
    user_n = _norm(user)
    spoken_n = _norm(spoken)
    if not user_n and not spoken_n:
        return False
    hits = 0
    for text in texts:
        tn = _norm(text)
        if not tn:
            continue
        if _alike(tn, user_n) or _alike(tn, spoken_n):
            hits += 1
    return hits >= max(1, len(texts) - 1)


def usable_card(card: dict[str, Any] | None, user: str, spoken: str) -> dict[str, Any] | None:
    if not card or not has_substance(card):
        return None
    if is_echo(card, user, spoken):
        return None
    if wants_chart(user) and not has_chart_data(card):
        return None
    return card


def card_only_prompt(user_text: str, spoken: str, context: str) -> list[dict[str, str]]:
    ctx = (context or "").strip()[:1600]
    body = (
        "You fill Javis's holographic board. Reply with exactly one line and no other text.\n"
        "Start the line with CARD: then a single JSON object.\n"
        "If they asked for a chart, graph, plot, diagram or timeline you MUST draw it:\n"
        'use type chart or a board whose strokes include {"k":"chart","chart":"line|bar|pie",'
        '"labels":["1990","2008"],"values":[70,45]}. Values must be real numbers.\n'
        "If they asked you to explain something on the board, use type board with a heading,\n"
        'short teaching lines, a flow of the steps {"k":"flow","s":["Input","Hidden","Output"]},\n'
        "and a chart only if it helps.\n"
        "Do not copy the user's sentence onto the board.\n"
        "Do not describe a figure in words. Draw it.\n"
        f"Request: {user_text.strip()}\n"
        f"Already spoken: {(spoken or '').strip()[:400]}\n"
    )
    if ctx:
        body += f"Earlier explanation to turn into figures:\n{ctx}\n"
    return [
        {
            "role": "system",
            "content": "Output only one CARD line of valid JSON. No speech, no markdown.",
        },
        {"role": "user", "content": body},
    ]


def fallback_board(user: str, spoken: str, context: str) -> dict[str, Any] | None:
    body = (context or spoken or "").strip()
    if len(body) < 40:
        return None
    title = "Notes"
    low = f"{user} {body}".lower()
    if "neural" in low:
        title = "Neural networks"
    elif "trust" in low or "history" in low or "pattern" in low:
        title = "Patterns"
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", body) if p.strip()]
    strokes: list[dict[str, Any]] = [{"k": "h", "s": title}]
    if "neural" in low:
        strokes.append({"k": "flow", "s": ["Input", "Hidden layers", "Output"]})
    user_n = _norm(user)
    for part in parts[:8]:
        if _alike(_norm(part), user_n):
            continue
        if len(part) < 12:
            continue
        strokes.append({"k": "p", "s": part[:180]})
    if len(strokes) < 3:
        return None
    return {"type": "board", "title": title, "data": {"strokes": strokes}}


def parse_card_blob(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if not text:
        return None
    if not re.search(r"(?:^|\n)\s*(?:CARD|BOARD):", text, re.I):
        text = "CARD: " + text
    _spoken, card = extract_card(text)
    return card


def _stroke_texts(card: dict[str, Any]) -> list[str]:
    out: list[str] = []
    title = str(card.get("title") or "").strip()
    if title:
        out.append(title)
    data = card.get("data") or {}
    if card.get("type") == "board":
        for st in data.get("strokes") or []:
            if isinstance(st, str):
                out.append(st)
            elif isinstance(st, dict) and st.get("k") != "chart":
                val = st.get("s")
                if isinstance(val, list):
                    out.extend(str(x) for x in val)
                elif val is not None:
                    out.append(str(val))
    elif isinstance(data.get("body"), str):
        out.append(data["body"])
    elif isinstance(data.get("items"), list):
        out.extend(str(x) for x in data["items"])
    return [t.strip() for t in out if str(t).strip()]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _alike(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    aw, bw = set(a.split()), set(b.split())
    if not aw or not bw:
        return False
    return len(aw & bw) / max(len(aw), len(bw)) >= 0.72
