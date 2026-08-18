from __future__ import annotations

import re

from javis.config import WAKE_WORD

# Whisper tiny/small often mangles "javis" into these near-misses.
WAKE_RE = re.compile(
    r"(hey\s+|ok+\s+|okay\s+)?"
    r"(javis|jarvis|javees|jayvis|javes|javi|java|jabbis|jabis|jabiz|"
    r"davis|travis|jealous|gadgets|harvest|jeffis|daveis|chavis|"
    r"jervis|gervis|yavis|gavis|javiz|javice|jahvis|charvis)",
    re.IGNORECASE,
)
SLEEP_RE = re.compile(
    r"\b(that(?:'s| is) all|go to sleep|standby|stand by|goodbye|good night|dismissed)\b",
    re.IGNORECASE,
)
HUSH_RE = re.compile(
    r"\b(stop talking|that's enough|that is enough|be quiet|shut up|"
    r"hush(?: now)?|be silent|quiet(?:en)? down)\b"
    r"|^\s*(stop|quiet|enough|silence)\s*[.!]?\s*$",
    re.IGNORECASE,
)
COMPACT_HINTS = (
    "javis",
    "jarvis",
    "javi",
    "davis",
    "travis",
    "java",
    "jabbis",
    "jabis",
    "chavis",
    "jervis",
    "yavis",
    "gavis",
    "javiz",
    "avis",
    WAKE_WORD.lower(),
)


def find_wake(text: str) -> tuple[bool, str]:
    if not text:
        return False, ""
    compact = re.sub(r"[\s\-_.!?,'\"]+", "", text.lower())
    if any(h in compact for h in COMPACT_HINTS):
        match = WAKE_RE.search(text)
        if match:
            rest = (text[: match.start()] + " " + text[match.end() :]).strip(" ,.-!?")
            rest = re.sub(r"^(hey|ok|okay|please)\s+", "", rest, flags=re.I).strip()
            return True, rest
        return True, ""
    match = WAKE_RE.search(text)
    if not match:
        return False, text.strip()
    rest = (text[: match.start()] + " " + text[match.end() :]).strip(" ,.-!?")
    return True, rest


def is_sleep(text: str) -> bool:
    return bool(text and SLEEP_RE.search(text))


def is_hush(text: str) -> bool:
    return bool(text and HUSH_RE.search(text))


_HEARD_FIXES = (
    (re.compile(r"\bon the border\b", re.I), "on the board"),
    (re.compile(r"\bon the boat\b", re.I), "on the board"),
    (re.compile(r"\bholographic border\b", re.I), "holographic board"),
    (re.compile(r"\bmember of what's\b", re.I), "remember"),
    (re.compile(r"\bmember what's\b", re.I), "remember"),
    (re.compile(r"\bfire it again\b", re.I), "show it again"),
)


def repair_heard(text: str) -> str:
    out = text or ""
    for rx, repl in _HEARD_FIXES:
        out = rx.sub(repl, out)
    return out
