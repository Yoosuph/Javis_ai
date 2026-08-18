from __future__ import annotations

import re
from collections.abc import Callable

from javis.brain import grok, local, memory
from javis.brain.canvas import decide_card
from javis.brain.compat import stream_openai
from javis.brain.persona import address, system_prompt
from javis.brain.visual import (
    card_only_prompt,
    fallback_board,
    parse_card_blob,
    usable_card,
    wants_again,
    wants_visual,
)
from javis.card import extract_card, list_from_items
from javis.audio.wake import repair_heard
from javis.events import bus
from javis.settings import active_provider, brain_mode, provider_ready
from javis.tools.briefing import machine_briefing
from javis.tools.runtime import apply_action_lines, fallback_act, maybe_act

_LIKELY_DESK = re.compile(
    r"\b(open|close|launch|play|pause|volume|mute|bright|screenshot|lock|"
    r"find|search|workspace|focus|clipboard|status|battery|wifi|list)\b",
    re.I,
)


class Brain:
    def __init__(self) -> None:
        self.history: list[dict[str, str]] = memory.load_session()
        self.mode = brain_mode()
        self.last_card: dict | None = None
        self.last_visual: dict | None = memory.load_visual()
        try:
            from javis.auth_xai import session_public

            memory.maybe_seed_from_auth(str((session_public() or {}).get("name") or ""))
        except Exception:
            pass

    def reset(self) -> None:
        self.history.clear()
        self.last_card = None
        memory.clear_session()

    def reply(self, user_text: str, on_delta: Callable[[str], None] | None = None) -> str:
        user_text = repair_heard((user_text or "").strip())
        if not user_text:
            return f"I didn't catch that, {address()}."

        self.last_card = None
        prov = active_provider()
        self.mode = brain_mode()

        if not provider_ready(prov):
            return self._local_reply(user_text, on_delta)

        try:
            briefing = machine_briefing()
        except Exception as exc:
            bus.emit({"type": "log", "message": f"Briefing failed: {exc}"})
            briefing = ""
        try:
            prompt = system_prompt(self.mode, briefing, memory.briefing())
        except Exception as exc:
            bus.emit({"type": "log", "message": f"Persona failed: {exc}"})
            prompt = f"You are Javis. Address the user as {address()}. Keep replies short and spoken."
        messages = [{"role": "system", "content": prompt}]
        messages.extend(self.history[-20:])
        messages.append({"role": "user", "content": user_text})
        acc: list[str] = []

        def _delta(piece: str) -> None:
            acc.append(piece)
            if on_delta:
                on_delta(piece)

        try:
            temp = 0.45 if _LIKELY_DESK.search(user_text) else 0.65
            if (prov.get("kind") or "") == "xai":
                text = grok.stream_reply(
                    messages,
                    _delta,
                    model=str(prov.get("model") or "grok-4.6"),
                    api_key=str(prov.get("api_key") or ""),
                    base_url=str(prov.get("base_url") or ""),
                    temperature=temp,
                )
            else:
                text = stream_openai(
                    api_key=str(prov.get("api_key") or "none"),
                    base_url=str(prov.get("base_url") or ""),
                    model=str(prov.get("model") or ""),
                    messages=messages,
                    on_delta=_delta,
                    temperature=temp,
                )
        except Exception as exc:
            bus.emit({"type": "log", "message": f"Cloud brain failed, local fallback: {exc}"})
            return self._local_reply(user_text, on_delta if not acc else None)

        text = (text or "").strip() or f"I lost the thread for a moment, {address()}."
        text, results = apply_action_lines(text)
        if not results:
            acted = fallback_act(user_text)
            if acted is not None:
                text = acted.spoken
                results = [acted]
                if on_delta and not acc:
                    on_delta(text)
        text, _notes = memory.apply_lines(text)
        memory.consider(user_text, text)
        text, card = extract_card(text)
        task = results[-1] if results else None
        card = usable_card(card, user_text, text) or decide_card(user_text, text, card, task)
        card = self._ensure_visual(user_text, text, card, prov)
        self.last_card = card
        if card:
            self.last_visual = card
            try:
                memory.save_visual(card)
            except Exception:
                pass
        self._maybe_recall_card(user_text)
        self._remember(user_text, text)
        return text

    def _local_reply(self, user_text: str, on_delta: Callable[[str], None] | None) -> str:
        direct = memory.handle_direct(user_text)
        if direct:
            memory.consider(user_text, direct)
            if on_delta:
                on_delta(direct)
            self._maybe_recall_card(user_text)
            self._remember(user_text, direct)
            return direct
        acted = maybe_act(user_text)
        if acted is not None:
            text = acted.spoken
            if on_delta:
                on_delta(text)
            self.last_card = decide_card(user_text, text, None, acted)
            memory.consider(user_text, text)
            self._remember(user_text, text)
            return text
        text = local.think(user_text, address())
        text, card = extract_card(text)
        memory.consider(user_text, text)
        self.last_card = decide_card(user_text, text, card, None)
        if on_delta:
            on_delta(text)
        self._remember(user_text, text)
        return text

    def _ensure_visual(self, user_text: str, spoken: str, card, prov: dict) -> dict | None:
        good = usable_card(card, user_text, spoken)
        if good:
            return good
        if wants_again(user_text) and self.last_visual:
            return self.last_visual
        if not wants_visual(user_text):
            return card
        ctx = ""
        for item in reversed(self.history):
            if item.get("role") == "assistant" and len(item.get("content") or "") > 80:
                ctx = str(item["content"])
                break
        try:
            messages = card_only_prompt(user_text, spoken, ctx)

            def _quiet(_piece: str) -> None:
                return None

            temp = 0.2
            if (prov.get("kind") or "") == "xai":
                raw = grok.stream_reply(
                    messages,
                    _quiet,
                    model=str(prov.get("model") or "grok-4.6"),
                    api_key=str(prov.get("api_key") or ""),
                    base_url=str(prov.get("base_url") or ""),
                    temperature=temp,
                )
            else:
                raw = stream_openai(
                    api_key=str(prov.get("api_key") or "none"),
                    base_url=str(prov.get("base_url") or ""),
                    model=str(prov.get("model") or ""),
                    messages=messages,
                    on_delta=_quiet,
                    temperature=temp,
                )
        except Exception as exc:
            bus.emit({"type": "log", "message": f"Visual card retry failed: {exc}"})
            return None
        repaired = usable_card(parse_card_blob(raw), user_text, spoken)
        if repaired:
            bus.emit({"type": "log", "message": f"Visual card filled ({repaired.get('type')})"})
            return repaired
        spare = fallback_board(user_text, spoken, ctx)
        if spare:
            bus.emit({"type": "log", "message": "Visual card used local fallback board"})
            return spare
        bus.emit({"type": "log", "message": "Visual card retry produced nothing usable"})
        return None

    def _maybe_recall_card(self, user_text: str) -> None:
        if self.last_card or not memory.wants_recall(user_text):
            return
        items = memory.as_items()
        if items:
            self.last_card = list_from_items("Memory", items)

    def _remember(self, user_text: str, text: str) -> None:
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": text})
        self.history = self.history[-24:]
        try:
            memory.save_session(self.history)
        except Exception:
            pass
