from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from typing import Any
from uuid import uuid4

from javis.config import ROOT

MEMORY_PATH = ROOT / "data" / "memory.json"
SESSION_PATH = ROOT / "data" / "session.json"
VISUAL_PATH = ROOT / "data" / "last_visual.json"
_lock = threading.Lock()

MAX_FACTS = 80
MAX_EPISODES = 40
MAX_SESSION = 24

MEMORY_RE = re.compile(
    r"^\s*MEMORY:\s*(?P<op>remember|forget|pin)\s*(?:::\s*(?P<arg>.*))?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_SECRET = re.compile(
    r"\b(password|passwd|api[_ -]?key|secret|token|private key|otp|ssn|pin code)\b",
    re.I,
)
_CHAT = re.compile(
    r"^\s*(hello|hi|hey|thanks|thank you|cheers|good (?:morning|evening|afternoon|night)|"
    r"how are you|who are you|what(?:'s| is) up|joke|never ?mind|cancel|ok|okay|yes|no)\s*[.!]?\s*$",
    re.I,
)
_TRANSIENT = re.compile(
    r"\b(volume|screenshot|lock the|mute|unmute|brightness|workspace|pause the|"
    r"next track|what time|what(?:'s| is) the time|take a screenshot)\b",
    re.I,
)
_EXPLICIT = re.compile(
    r"\b(?:remember(?: that)?|don't forget|do not forget|keep in mind|note that)\s+(.+)$",
    re.I,
)
_FORGET_THAT = re.compile(r"^\s*forget that\s*[.!]?\s*$", re.I)
_FORGET = re.compile(r"\bforget(?: about)?(?: that)?\s+(.+)$", re.I)
_FORGET_ALL = re.compile(r"\bforget everything(?: you know)?(?: about me)?\b", re.I)
_FORGET_DISMISS = re.compile(r"\bforget (?:it|about it|that for now)\b", re.I)
_CALL_ME = re.compile(r"\b(?:call me|address me as)\s+([A-Za-z][\w .'-]{1,32})\b", re.I)
_MY_NAME = re.compile(r"\b(?:my name is|I am called)\s+([A-Za-z][\w .'-]{1,32})\b", re.I)
_PREFER = re.compile(
    r"\bI (?:prefer|always|usually)\s+(.{4,90})|"
    r"\bI never (?:take|drink|use|eat|put|want)\s+(.{3,70})",
    re.I,
)
_WORK = re.compile(r"\bI (?:work on|work at|am building|am working on)\s+(.{3,90})", re.I)
_LIVE = re.compile(r"\bI live (?:in|on)\s+(.{3,60})", re.I)
_DEFAULT = re.compile(r"\b(?:from now on|going forward|my default (?:is|should be))\s+(.{4,90})", re.I)
_RECALL = re.compile(
    r"\b(what do you remember|what do you know about me|what(?:'s| is) my name|"
    r"do you remember|remind me what you know)\b",
    re.I,
)


def _empty() -> dict[str, Any]:
    return {
        "profile": {"given_name": "", "address_as": "", "notes": {}},
        "facts": [],
        "episodes": [],
        "last_id": "",
    }


def _load() -> dict[str, Any]:
    if not MEMORY_PATH.is_file():
        return _empty()
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    base = _empty()
    if isinstance(data.get("profile"), dict):
        base["profile"].update({k: data["profile"].get(k, base["profile"].get(k)) for k in base["profile"]})
    if isinstance(data.get("facts"), list):
        base["facts"] = [f for f in data["facts"] if isinstance(f, dict) and f.get("text")]
    if isinstance(data.get("episodes"), list):
        base["episodes"] = [e for e in data["episodes"] if isinstance(e, dict)]
    base["last_id"] = str(data.get("last_id") or "")
    return base


def _save(data: dict[str, Any]) -> None:
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MEMORY_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(MEMORY_PATH)
    try:
        os.chmod(MEMORY_PATH, 0o600)
    except OSError:
        pass


def snapshot() -> dict[str, Any]:
    with _lock:
        return _load()


def address_as() -> str:
    with _lock:
        name = str((_load().get("profile") or {}).get("address_as") or "").strip()
    return name


def given_name() -> str:
    with _lock:
        name = str((_load().get("profile") or {}).get("given_name") or "").strip()
    return name


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()[:80]


def _clean_fact(text: str) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    text = text.strip(" .;,-")
    if text:
        text = text[0].upper() + text[1:]
    if text and text[-1] not in ".!?":
        text += "."
    return text[:240]


def _blocked(text: str) -> bool:
    return not text or bool(_SECRET.search(text))


def remember(text: str, *, kind: str = "fact", source: str = "javis", pinned: bool = False) -> dict[str, Any] | None:
    body = _clean_fact(text)
    if _blocked(body) or len(body) < 4:
        return None
    kind = kind if kind in {"person", "pref", "project", "place", "decision", "habit", "fact"} else "fact"
    key = _key(body)
    now = datetime.now().isoformat(timespec="seconds")
    with _lock:
        data = _load()
        for fact in data["facts"]:
            existing = _key(str(fact.get("text") or ""))
            if fact.get("key") == key or key in existing or existing in key:
                fact["text"] = body
                fact["kind"] = kind
                fact["updated"] = now
                fact["hits"] = int(fact.get("hits") or 1) + 1
                if pinned:
                    fact["pinned"] = True
                data["last_id"] = fact.get("id") or ""
                _save(data)
                return fact
        fact = {
            "id": "m_" + uuid4().hex[:10],
            "kind": kind,
            "key": key,
            "text": body,
            "source": source,
            "created": now,
            "updated": now,
            "hits": 1,
            "pinned": bool(pinned),
        }
        data["facts"].append(fact)
        data["facts"] = _trim_facts(data["facts"])
        data["last_id"] = fact["id"]
        _save(data)
        return fact


def forget(query: str) -> list[dict[str, Any]]:
    needle = _key(query)
    removed: list[dict[str, Any]] = []
    with _lock:
        data = _load()
        if not needle and data.get("last_id"):
            kept = []
            for fact in data["facts"]:
                if fact.get("id") == data["last_id"]:
                    removed.append(fact)
                else:
                    kept.append(fact)
            data["facts"] = kept
            data["last_id"] = ""
            _save(data)
            return removed
        kept = []
        for fact in data["facts"]:
            blob = _key(f"{fact.get('text')} {fact.get('key')} {fact.get('kind')}")
            if needle and needle in blob:
                removed.append(fact)
            else:
                kept.append(fact)
        profile = data["profile"]
        if needle and any(w in needle for w in ("name", "call me", "address")):
            if "address" in needle or "call" in needle:
                profile["address_as"] = ""
            if "name" in needle:
                profile["given_name"] = ""
        data["facts"] = kept
        if removed and needle:
            data["episodes"] = [
                ep for ep in data["episodes"] if needle not in _key(str(ep.get("summary") or ""))
            ]
        if removed:
            data["last_id"] = ""
        _save(data)
    return removed


def forget_all() -> None:
    with _lock:
        _save(_empty())


def _trim_facts(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(facts) <= MAX_FACTS:
        return facts
    pinned = [f for f in facts if f.get("pinned")]
    rest = [f for f in facts if not f.get("pinned")]
    rest.sort(key=lambda f: (int(f.get("hits") or 0), str(f.get("updated") or "")))
    keep = rest[-(MAX_FACTS - len(pinned)) :] if MAX_FACTS > len(pinned) else []
    return pinned + keep


def note_episode(summary: str) -> None:
    text = re.sub(r"\s+", " ", (summary or "").strip())[:180]
    if len(text) < 16 or _blocked(text) or _CHAT.match(text):
        return
    now = datetime.now().isoformat(timespec="seconds")
    with _lock:
        data = _load()
        if data["episodes"]:
            last = str(data["episodes"][-1].get("summary") or "")
            if _key(last) == _key(text):
                return
        data["episodes"].append({"id": "e_" + uuid4().hex[:8], "when": now, "summary": text})
        data["episodes"] = data["episodes"][-MAX_EPISODES:]
        _save(data)


def briefing(limit: int = 16) -> str:
    with _lock:
        data = _load()
    lines: list[str] = []
    prof = data.get("profile") or {}
    given = str(prof.get("given_name") or "").strip()
    called = str(prof.get("address_as") or "").strip()
    if given or called:
        bits = []
        if given:
            bits.append(f"name {given}")
        if called:
            bits.append(f"address as {called}")
        lines.append("Profile: " + ", ".join(bits) + ".")
    facts = list(data.get("facts") or [])
    facts.sort(key=lambda f: (not f.get("pinned"), -int(f.get("hits") or 0), str(f.get("updated") or "")), reverse=False)
    facts.sort(key=lambda f: (0 if f.get("pinned") else 1, -int(f.get("hits") or 0)))
    for fact in facts[:limit]:
        mark = "pinned " if fact.get("pinned") else ""
        lines.append(f"- [{mark}{fact.get('kind')}] {fact.get('text')}")
    episodes = list(data.get("episodes") or [])[-6:]
    if episodes:
        lines.append("Recent notes:")
        for ep in episodes:
            when = str(ep.get("when") or "")[:10]
            lines.append(f"- {when}: {ep.get('summary')}")
    return "\n".join(lines)


def as_items() -> list[dict[str, str]]:
    with _lock:
        facts = list(_load().get("facts") or [])
    return [{"name": str(f.get("text") or ""), "path": str(f.get("kind") or "fact")} for f in facts[:16]]


def apply_lines(spoken: str) -> tuple[str, list[str]]:
    matches = list(MEMORY_RE.finditer(spoken or ""))
    if not matches:
        return spoken or "", []
    cleaned = MEMORY_RE.sub("", spoken or "").strip()
    notes: list[str] = []
    for match in matches[:4]:
        op = (match.group("op") or "remember").lower()
        arg = (match.group("arg") or "").strip()
        if op == "forget":
            gone = forget(arg)
            notes.append(f"forgot {len(gone)}")
        elif op == "pin":
            fact = remember(arg, pinned=True, source="javis")
            if fact:
                notes.append("pinned")
        else:
            fact = remember(arg, kind=_guess_kind(arg), source="javis")
            if fact:
                notes.append("kept")
    return cleaned, notes


def consider(user_text: str, spoken: str = "") -> list[dict[str, Any]]:
    raw = (user_text or "").strip()
    if not raw:
        return []
    stored: list[dict[str, Any]] = []
    low = raw.lower()

    if _FORGET_ALL.search(low):
        forget_all()
        return []
    if _FORGET_THAT.match(raw):
        forget("")
        return []
    if _FORGET_DISMISS.search(low) and not _EXPLICIT.search(raw):
        return []
    forgot = _FORGET.search(raw)
    if forgot and not _FORGET_DISMISS.search(low):
        forget(forgot.group(1))
        return []

    call = _CALL_ME.search(raw)
    if call:
        name = call.group(1).strip().rstrip(".!")
        _set_profile(address_as=name)
        fact = remember(f"Address him as {name}", kind="person", source="user", pinned=True)
        if fact:
            stored.append(fact)

    named = _MY_NAME.search(raw)
    if named:
        name = named.group(1).strip().rstrip(".!")
        _set_profile(given_name=name)
        fact = remember(f"His name is {name}", kind="person", source="user", pinned=True)
        if fact:
            stored.append(fact)

    explicit = _EXPLICIT.search(raw)
    if explicit:
        fact = remember(explicit.group(1), kind=_guess_kind(explicit.group(1)), source="user")
        if fact:
            stored.append(fact)
        note_episode(raw)
        return stored

    if _CHAT.match(raw) or _TRANSIENT.search(raw) or _blocked(raw):
        return stored
    if raw.endswith("?") and not any(k.search(raw) for k in (_PREFER, _WORK, _LIVE, _DEFAULT, _MY_NAME, _CALL_ME)):
        if len(raw) > 50:
            note_episode(raw)
        return stored

    for rx, kind in ((_PREFER, "pref"), (_WORK, "project"), (_LIVE, "place"), (_DEFAULT, "decision")):
        hit = rx.search(raw)
        if hit:
            fact = remember(hit.group(0), kind=kind, source="user")
            if fact:
                stored.append(fact)
    if stored:
        note_episode(raw)
    elif len(raw) > 48 and not _TRANSIENT.search(raw):
        note_episode(raw)
    return stored


def handle_direct(user_text: str) -> str | None:
    raw = (user_text or "").strip()
    if not raw:
        return None
    low = raw.lower()
    if _FORGET_ALL.search(low):
        forget_all()
        return "Wiped, sir. I will not cling to the old notes."
    if _FORGET_THAT.match(raw) or (_FORGET.search(raw) and not _FORGET_DISMISS.search(low)):
        gone = forget("" if _FORGET_THAT.match(raw) else _FORGET.search(raw).group(1))
        if gone:
            return "Forgotten."
        return "I had nothing matching that."
    if _RECALL.search(low):
        return _speak_recall(raw)
    if _EXPLICIT.search(raw) or _CALL_ME.search(raw) or _MY_NAME.search(raw):
        consider(raw, "")
        return "Filed, sir."
    return None


def wants_recall(user_text: str) -> bool:
    return bool(_RECALL.search(user_text or ""))


def _speak_recall(user_text: str) -> str:
    if re.search(r"my name", user_text or "", re.I):
        name = given_name() or address_as()
        if name:
            return f"I have you as {name}."
        return "You have not given me a name yet."
    with _lock:
        facts = list(_load().get("facts") or [])
    if not facts:
        return "Nothing lasting on file yet, sir."
    bits = [str(f.get("text") or "").rstrip(".") for f in facts[:4]]
    return "I have this: " + " ".join(bits) + "."


def _set_profile(**kwargs: str) -> None:
    with _lock:
        data = _load()
        for key, value in kwargs.items():
            if key in data["profile"]:
                data["profile"][key] = value.strip()
        _save(data)


def _guess_kind(text: str) -> str:
    low = (text or "").lower()
    if re.search(r"\b(prefer|like|dislike|always|never|voice|tea|coffee)\b", low):
        return "pref"
    if re.search(r"\b(project|building|working on|repo|codebase)\b", low):
        return "project"
    if re.search(r"\b(live|city|home|office)\b", low):
        return "place"
    if re.search(r"\b(name|call me|wife|son|daughter|friend)\b", low):
        return "person"
    if re.search(r"\b(from now on|default|decision)\b", low):
        return "decision"
    return "fact"


def load_session() -> list[dict[str, str]]:
    if not SESSION_PATH.is_file():
        return []
    try:
        data = json.loads(SESSION_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []
    turns = data.get("turns") if isinstance(data, dict) else None
    if not isinstance(turns, list):
        return []
    out: list[dict[str, str]] = []
    for item in turns[-MAX_SESSION:]:
        if isinstance(item, dict) and item.get("role") in {"user", "assistant"} and item.get("content"):
            out.append({"role": str(item["role"]), "content": str(item["content"])})
    return out


def save_session(turns: list[dict[str, str]]) -> None:
    SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"turns": turns[-MAX_SESSION:], "updated": time.time()}
    tmp = SESSION_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(SESSION_PATH)


def load_visual() -> dict | None:
    if not VISUAL_PATH.is_file():
        return None
    try:
        data = json.loads(VISUAL_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
    if isinstance(data, dict) and data.get("type"):
        return data
    return None


def save_visual(card: dict | None) -> None:
    if not card:
        return
    VISUAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = VISUAL_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(VISUAL_PATH)


def clear_session() -> None:
    try:
        SESSION_PATH.unlink(missing_ok=True)
    except OSError:
        pass


def maybe_seed_from_auth(name: str) -> None:
    name = (name or "").strip()
    if not name or name.lower() in {"sir", "user", "unknown"}:
        return
    if given_name():
        return
    _set_profile(given_name=name)
    remember(f"Signed in as {name}", kind="person", source="javis")
