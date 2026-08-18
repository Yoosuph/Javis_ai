from __future__ import annotations

from collections.abc import Callable

from javis.brain import grok, local
from javis.brain.compat import stream_openai
from javis.brain.persona import address, system_prompt
from javis.card import extract_card
from javis.events import bus
from javis.settings import active_provider, brain_mode, provider_ready
from javis.tools.runtime import apply_action_line, maybe_act


class Brain:
    def __init__(self) -> None:
        self.history: list[dict[str, str]] = []
        self.mode = brain_mode()
        self.last_card: dict | None = None

    def reset(self) -> None:
        self.history.clear()
        self.last_card = None

    def reply(self, user_text: str, on_delta: Callable[[str], None] | None = None) -> str:
        user_text = (user_text or "").strip()
        if not user_text:
            return f"I didn't catch that, {address()}."

        self.last_card = None
        acted = maybe_act(user_text)
        if acted is not None:
            if on_delta:
                on_delta(acted.spoken)
            self._remember(user_text, acted.spoken)
            return acted.spoken

        prov = active_provider()
        self.mode = brain_mode()
        if not provider_ready(prov):
            text = local.think(user_text, address())
            text, card = extract_card(text)
            self.last_card = card
            if on_delta:
                on_delta(text)
            self._remember(user_text, text)
            return text

        messages = [{"role": "system", "content": system_prompt(self.mode)}]
        messages.extend(self.history[-12:])
        messages.append({"role": "user", "content": user_text})
        acc: list[str] = []

        def _delta(piece: str) -> None:
            acc.append(piece)
            if on_delta:
                on_delta(piece)

        try:
            if (prov.get("kind") or "") == "xai":
                text = grok.stream_reply(
                    messages,
                    _delta,
                    model=str(prov.get("model") or "grok-4.6"),
                    api_key=str(prov.get("api_key") or ""),
                    base_url=str(prov.get("base_url") or ""),
                )
            else:
                text = stream_openai(
                    api_key=str(prov.get("api_key") or "none"),
                    base_url=str(prov.get("base_url") or ""),
                    model=str(prov.get("model") or ""),
                    messages=messages,
                    on_delta=_delta,
                )
        except Exception as exc:
            bus.emit({"type": "log", "message": f"Cloud brain failed, local fallback: {exc}"})
            text = local.think(user_text, address())
            text, card = extract_card(text)
            self.last_card = card
            if on_delta and not acc:
                on_delta(text)
        text = (text or "").strip() or f"I lost the thread for a moment, {address()}."
        text, acted = apply_action_line(text)
        if acted is not None:
            text = acted.spoken
            if on_delta:
                on_delta(text)
        text, card = extract_card(text)
        self.last_card = card
        self._remember(user_text, text)
        return text

    def _remember(self, user_text: str, text: str) -> None:
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": text})
        self.history = self.history[-16:]
