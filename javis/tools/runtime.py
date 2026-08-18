from __future__ import annotations

import re

from javis.events import bus
from javis.tools import desk, ops, session

ACTION_RE = re.compile(
    r"^\s*ACTION:\s*(?P<name>[a-z_]+)\s*(?:::\s*(?P<arg>.*))?\s*$",
    re.IGNORECASE | re.MULTILINE,
)

SITES = {
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "google": "https://www.google.com",
    "twitter": "https://x.com",
    "x.com": "https://x.com",
}

_PLAY_STOP = {
    "along",
    "ball",
    "nice",
    "fair",
    "games",
    "with me",
    "it cool",
    "dumb",
    "around",
}

HANDLERS = {
    "find_files": lambda a: desk.find_files(a),
    "play_music": lambda a: desk.play_music(a),
    "pause_music": lambda _a: desk.pause_music(),
    "resume_music": lambda _a: desk.resume_music(),
    "next_track": lambda _a: desk.next_track(),
    "prev_track": lambda _a: desk.prev_track(),
    "stop_music": lambda _a: desk.stop_music(),
    "open_path": lambda a: desk.open_path(a),
    "open_url": lambda a: desk.open_url(a),
    "volume_set": ops.volume_set,
    "volume_up": ops.volume_up,
    "volume_down": ops.volume_down,
    "mute": ops.mute,
    "unmute": ops.unmute,
    "brightness_set": ops.brightness_set,
    "brightness_up": ops.brightness_up,
    "brightness_down": ops.brightness_down,
    "screenshot": ops.screenshot,
    "lock_screen": ops.lock_screen,
    "notify": lambda a: ops.notify("Javis", a),
    "clipboard_read": ops.clipboard_read,
    "clipboard_write": ops.clipboard_write,
    "list_folder": ops.list_folder,
    "machine_status": ops.machine_status,
    "network_status": ops.network_status,
    "list_windows": ops.list_windows,
    "focus_window": ops.focus_window,
    "close_window": ops.close_window,
    "workspace": ops.workspace,
    "next_workspace": ops.next_workspace,
    "prev_workspace": ops.prev_workspace,
    "launch_app": ops.launch_app,
}

# Safe to run from the local parser even if the model stayed silent.
CONFIDENT = {
    "volume_set",
    "volume_up",
    "volume_down",
    "mute",
    "unmute",
    "brightness_set",
    "brightness_up",
    "brightness_down",
    "screenshot",
    "lock_screen",
    "pause_music",
    "resume_music",
    "stop_music",
    "next_track",
    "prev_track",
    "machine_status",
    "network_status",
    "list_windows",
    "next_workspace",
    "prev_workspace",
    "clipboard_read",
    "workspace",
}


def parse_intent(text: str) -> tuple[str, str] | None:
    raw = (text or "").strip().strip(".?!")
    if not raw:
        return None
    low = raw.lower()

    ordinal = resolve_ordinal(raw)
    if ordinal:
        return ordinal

    if re.search(r"\b(lock (?:the )?(?:screen|session|computer|machine)|lock up)\b", low):
        return "lock_screen", ""
    if re.search(r"\b(take |grab )?(a )?screen ?shot\b|\bcapture (?:the )?screen\b", low):
        return "screenshot", ""
    if re.search(r"\bunmute\b", low):
        return "unmute", ""
    if re.search(r"\b(mute|silence)\b(?!.*point)", low) and re.search(
        r"\b(mute|volume|sound|audio|speaker)\b", low
    ):
        return "mute", ""
    if re.search(r"\b(mute the (?:sound|volume|audio|speakers?))\b", low):
        return "mute", ""

    vol = re.search(
        r"\b(?:set |turn )?(?:the )?(?:volume|sound)\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?\b",
        low,
    )
    if vol:
        return "volume_set", vol.group(1)
    if re.search(r"\b(volume|sound) (?:up|higher|louder)\b|\b(turn it up|louder)\b", low):
        return "volume_up", ""
    if re.search(r"\b(volume|sound) (?:down|lower|quieter)\b|\b(turn it down|quieter|softer)\b", low):
        return "volume_down", ""

    bri = re.search(r"\b(?:set )?(?:the )?brightness\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?\b", low)
    if bri:
        return "brightness_set", bri.group(1)
    if re.search(r"\b(brighter|brightness up|increase brightness)\b", low):
        return "brightness_up", ""
    if re.search(r"\b(dim(?:mer)?(?: the screen)?|brightness down|decrease brightness)\b", low):
        return "brightness_down", ""

    if re.search(r"\b(next workspace|workspace (?:over|right)|next desk)\b", low):
        return "next_workspace", ""
    if re.search(r"\b(previous workspace|last workspace|workspace (?:back|left))\b", low):
        return "prev_workspace", ""
    ws = re.search(r"\b(?:go to |switch to )?(?:workspace|desk(?:top)?)\s*(?:number\s*)?(\d+)\b", low)
    if ws:
        return "workspace", ws.group(1)

    if re.search(
        r"\b((?:what(?:'s| is)|which) windows|windows are open|list (?:the )?(?:windows|apps)|what(?:'s| is) running)\b",
        low,
    ):
        return "list_windows", ""
    close = re.search(
        r"\b(?:close|quit)\s+(?:the\s+)?(?:window\s+(?:for\s+|called\s+)?)?([a-z0-9][\w .+-]*)$",
        low,
    )
    if close and close.group(1) not in {"enough", "to", "it is"}:
        return "close_window", close.group(1).strip()
    focus = re.search(
        r"\b(?:focus|switch to|bring up)\s+(?:the\s+)?(?:window\s+)?([a-z0-9][\w .+-]+)$",
        low,
    )
    if focus:
        return "focus_window", focus.group(1).strip()

    if re.search(r"\b(system status|machine status|how(?:'s| is) the (?:machine|system|laptop)|battery|resource(?:s)?)\b", low):
        return "machine_status", ""
    if re.search(r"\b(am i online|network status|wifi|wi-fi)\b", low):
        return "network_status", ""
    if re.search(r"\b(what(?:'s| is) on the clipboard|read the clipboard|clipboard)\b", low):
        return "clipboard_read", ""
    copy = re.search(r"^\s*copy\s+(?:this[: ]+)?(.+)$", raw, re.I)
    if copy and len(copy.group(1).strip()) > 1:
        return "clipboard_write", copy.group(1).strip()

    folder = re.search(r"\b(?:list|what's in|whats in|show)\s+(?:my\s+)?(downloads|desktop|documents|pictures|music|videos|home)\b", low)
    if folder:
        return "list_folder", folder.group(1)

    if re.search(r"\b(stop (?:playing|the song)|kill the music|stop the music)\b", low):
        return "stop_music", ""
    if re.search(r"\b(pause(?: the music)?|halt the music)\b", low):
        return "pause_music", ""
    if re.search(r"\b(resume|unpause)\b(?:\s+(?:the )?(?:music|song|track))?\b", low):
        return "resume_music", ""
    if re.search(r"\b(?:next|skip)\s+(?:song|track|tune)\b", low):
        return "next_track", ""
    if re.search(r"\b(?:previous|last)\s+(?:song|track|tune)\b", low):
        return "prev_track", ""

    if re.search(r"\b(play (?:some )?music|put on music|music please)\b", low):
        return "play_music", ""
    play = re.search(
        r"^\s*(?:play|put on|queue)\s+(?:some\s+|the\s+|a\s+)?(?:(?:music|song|track|tune|album)\s+)?(?:called\s+|named\s+|by\s+)?(.+)$",
        raw,
        re.I,
    )
    if play:
        query = play.group(1).strip()
        if query.lower() not in _PLAY_STOP:
            return "play_music", query

    found = re.search(
        r"\b(?:find|search(?: for)?|locate|look for|where(?:'s| is))\s+(?:a |the |my |that )?(?:file |folder |document |pdf )?(?:called |named |for )?(.+)$",
        raw,
        re.I,
    )
    if found:
        return "find_files", found.group(1).strip()

    opened = re.search(r"\b(?:open|launch|pull up)\s+(?!to\b|source\b|question\b)(.+)$", raw, re.I)
    if opened:
        target = opened.group(1).strip()
        site = _site(target)
        if site:
            return "open_url", site
        if target.lower().startswith("http"):
            return "open_url", target
        app = ops.match_app(target)
        if app:
            return "launch_app", target
        return "open_path", target

    remind = re.search(r"\bremind me(?: to)?\s+(.+)$", raw, re.I)
    if remind:
        return "notify", remind.group(1).strip()
    return None


def resolve_ordinal(text: str) -> tuple[str, str] | None:
    last = session.last()
    if not last or not last.items:
        return None
    low = (text or "").lower()
    if not re.search(r"\b(open|play|launch|that one|the first|the second|the third|the last)\b", low):
        return None
    index = None
    if re.search(r"\b(first|1st|the first one)\b", low):
        index = 0
    elif re.search(r"\b(second|2nd)\b", low):
        index = 1
    elif re.search(r"\b(third|3rd)\b", low):
        index = 2
    elif re.search(r"\b(last|that one)\b", low):
        index = 0 if "that" in low else len(last.items) - 1
    if index is None:
        return None
    if index < 0 or index >= len(last.items):
        return None
    item = last.items[index]
    path = str(item.get("path") or item.get("name") or "")
    if not path:
        return None
    if last.kind == "music":
        return "play_music", path
    if last.kind == "windows":
        return "focus_window", item.get("name") or path
    if path.startswith("http"):
        return "open_url", path
    return "open_path", path


def _site(target: str) -> str | None:
    low = (target or "").lower()
    if low.startswith("http"):
        return target
    for key, url in SITES.items():
        if key in low:
            return url
    return None


def execute(name: str, arg: str = "") -> desk.TaskResult:
    fn = HANDLERS.get(name)
    if not fn:
        return desk.TaskResult("I don't have that faculty, sir.", "unknown", ok=False)
    return fn(arg)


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
    session.remember(result)


def maybe_act(text: str) -> desk.TaskResult | None:
    parsed = parse_intent(text)
    if not parsed:
        return None
    result = execute(*parsed)
    publish(result)
    return result


def apply_action_line(spoken: str) -> tuple[str, desk.TaskResult | None]:
    cleaned, results = apply_action_lines(spoken)
    return cleaned, results[-1] if results else None


def apply_action_lines(spoken: str) -> tuple[str, list[desk.TaskResult]]:
    matches = list(ACTION_RE.finditer(spoken or ""))
    if not matches:
        return spoken or "", []
    cleaned = ACTION_RE.sub("", spoken or "").strip()
    results: list[desk.TaskResult] = []
    for match in matches[:3]:
        result = execute(match.group("name"), (match.group("arg") or "").strip())
        publish(result)
        results.append(result)
    if any(not item.ok for item in results):
        fails = " ".join(item.spoken for item in results if not item.ok)
        cleaned = (cleaned + " " + fails).strip()
    elif not cleaned:
        cleaned = " ".join(item.spoken for item in results)
    return cleaned, results


def fallback_act(user_text: str) -> desk.TaskResult | None:
    parsed = parse_intent(user_text)
    if not parsed:
        return None
    name, _arg = parsed
    if name not in CONFIDENT and name not in {"find_files", "open_path", "open_url", "launch_app", "play_music"}:
        return None
    return maybe_act(user_text)
