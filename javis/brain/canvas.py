from __future__ import annotations

import re
from typing import Any

from javis.brain.visual import usable_card
from javis.card import board_from_spoken, list_from_items
from javis.tools.desk import TaskResult

_NO_SHOW = re.compile(
    r"\b(just tell me|just say|don't (?:show|write|display)|do not (?:show|write)|"
    r"no (?:card|canvas|slate|board|visual)|voice only)\b",
    re.I,
)
_WANT_SHOW = re.compile(
    r"\b(show(?: me)?|write(?: it)?(?: down)?|draw|sketch|chart|graph|plot|"
    r"table|visuali[sz]e|board|slate|canvas|put it (?:up|on)|"
    r"break it down|step by step|walk me through|list them|explain)\b",
    re.I,
)
_CHAT = re.compile(
    r"\b(hello|hi|hey|thanks|thank you|cheers|good (?:morning|evening|afternoon|night)|"
    r"how are you|who are you|what(?:'s| is) up|joke|funny|never ?mind|cancel)\b",
    re.I,
)
_CODEY = re.compile(r"```|^\s*(def |class |function |import |const |let )", re.M)
_STEPPY = re.compile(r"\b(first,|second,|then you|step \d|therefore|equals)\b", re.I)
_UNUSABLE = re.compile(
    r"local faculties only|I didn't catch|I lost the thread|I cannot find|"
    r"Open Faculties|no Grok",
    re.I,
)


def decide_card(
    user_text: str,
    spoken: str,
    model_card: dict[str, Any] | None,
    task: TaskResult | None = None,
) -> dict[str, Any] | None:
    """The model chooses first. We only honour a veto, recover a missed visual, or attach desk results."""
    user = (user_text or "").strip()
    said = (spoken or "").strip()
    if _NO_SHOW.search(user):
        return None
    if _is_chatter(user, said) and not _WANT_SHOW.search(user):
        return None
    if model_card:
        kept = usable_card(model_card, user, said)
        if kept:
            return kept
    # Do not dump their request or the spoken line back onto the slate.
    if task and task.ok and task.items:
        if task.kind in {"find", "windows", "folder", "status"}:
            titles = {
                "find": "Found",
                "windows": "Windows",
                "folder": "Folder",
                "status": "Desk",
            }
            built = list_from_items(titles.get(task.kind, "Results"), task.items)
            if built:
                return built
        if task.kind == "clip":
            text = str((task.items[0] or {}).get("path") or said)
            return board_from_spoken(text, title="Clipboard") or {
                "type": "board",
                "title": "Clipboard",
                "data": {"strokes": [{"k": "p", "s": text[:240]}]},
            }
    if _CODEY.search(said) and len(said) > 40:
        return {
            "type": "code",
            "title": _title(user) or "Code",
            "data": {"language": "text", "code": said[:4000]},
        }
    if _STEPPY.search(said) and len(said) > 120:
        return board_from_spoken(said, title=_title(user) or "Notes")
    return None


def _is_chatter(user: str, spoken: str) -> bool:
    if len(user) < 28 and _CHAT.search(user):
        return True
    if len(spoken) < 40 and _CHAT.search(spoken):
        return True
    return False


def _title(user: str) -> str:
    text = re.sub(r"\s+", " ", user or "").strip()
    return text[:48] if text else ""
