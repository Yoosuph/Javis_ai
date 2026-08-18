from __future__ import annotations

import re

from javis.events import bus
from javis.tools import desk

ACTION_RE = re.compile(
    r"^\s*ACTION:\s*(?P<name>[a-z_]+)\s*(?:::\s*(?P<arg>.*))?\s*$",
    re.IGNORECASE | re.MULTILINE,
)

_PLAY = re.compile(
    r"\b(?:play|put on|queue)\b(?:\s+(?:some|the|a))?(?:\s+(?:music|song|track|tune|album))?(?:\s+(?:called|named|by))?\s*(?P<q>.*)$",
    re.I,
)
_PAUSE = re.compile(r"\b(pause(?: the music)?|stop the music|halt the music)\b", re.I)
_STOP = re.compile(r"\b(stop (?:playing|the song)|kill the music)\b", re.I)
_RESUME = re.compile(r"\b(resume|continue|unpause)\b(?:\s+(?:the )?(?:music|song|track))?\b", re.I)
_NEXT = re.compile(r"\b(next|skip)(?:\s+(?:song|track|one))?\b", re.I)
_PREV = re.compile(r"\b(previous|last|go back)(?:\s+(?:song|track))?\b", re.I)
_FIND = re.compile(
    r"\b(?:find|search(?: for)?|locate|look for|where(?:'s| is))\s+(?:a |the |my |that )?(?:file |folder |document |pdf )?(?:called |named |for )?(.+)$",
    re.I,
)
_OPEN = re.compile(r"\b(?:open|launch|show me|pull up)\s+(.+)$", re.I)


def parse_intent(text: str) -> tuple[str, str] | None:
    raw = (text or "").strip().strip(".")
    if not raw:
        return None
    if _STOP.search(raw):
        return "stop_music", ""
    if _PAUSE.search(raw):
        return "pause_music", ""
    if _RESUME.search(raw):
        return "resume_music", ""
    if _NEXT.search(raw):
        return "next_track", ""
    if _PREV.search(raw):
        return "prev_track", ""
    play = _PLAY.search(raw)
    if play:
        return "play_music", (play.group("q") or "").strip()
    if re.search(r"\b(play (?:some )?music|put on music|music please)\b", raw, re.I):
        return "play_music", ""
    found = _FIND.search(raw)
    if found:
        return "find_files", found.group(1).strip()
    opened = _OPEN.search(raw)
    if opened:
        target = opened.group(1).strip()
        if target.startswith("http") or "youtube" in target.lower() or "github" in target.lower():
            if not target.startswith("http"):
                sites = {
                    "youtube": "https://www.youtube.com",
                    "github": "https://github.com",
                    "gmail": "https://mail.google.com",
                }
                for key, url in sites.items():
                    if key in target.lower():
                        return "open_url", url
            return "open_url", target
        return "open_path", target
    return None


def execute(name: str, arg: str = "") -> desk.TaskResult:
    if name == "find_files":
        return desk.find_files(arg)
    if name == "play_music":
        return desk.play_music(arg)
    if name == "pause_music":
        return desk.pause_music()
    if name == "resume_music":
        return desk.resume_music()
    if name == "next_track":
        return desk.next_track()
    if name == "prev_track":
        return desk.prev_track()
    if name == "stop_music":
        return desk.stop_music()
    if name == "open_path":
        return desk.open_path(arg)
    if name == "open_url":
        return desk.open_url(arg)
    return desk.TaskResult("I don't have that faculty, sir.", "unknown", ok=False)


def publish(result: desk.TaskResult) -> None:
    bus.emit(
        {
            "type": "task",
            "kind": result.kind,
            "ok": result.ok,
            "text": result.spoken,
            "items": result.items,
        }
    )


def maybe_act(text: str) -> desk.TaskResult | None:
    parsed = parse_intent(text)
    if not parsed:
        return None
    result = execute(*parsed)
    publish(result)
    return result


def apply_action_line(spoken: str) -> tuple[str, desk.TaskResult | None]:
    match = ACTION_RE.search(spoken or "")
    if not match:
        return spoken, None
    cleaned = ACTION_RE.sub("", spoken).strip()
    result = execute(match.group("name"), (match.group("arg") or "").strip())
    publish(result)
    return cleaned, result
