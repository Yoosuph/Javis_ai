from __future__ import annotations

from collections.abc import Callable

from javis.auth_xai import resolve_xai_token
from javis.brain.compat import stream_openai
from javis.config import XAI_BASE_URL
from javis.events import bus


def stream_reply(
    messages: list[dict[str, str]],
    on_delta: Callable[[str], None],
    *,
    model: str,
    api_key: str = "",
    base_url: str = "",
    temperature: float = 0.65,
) -> str:
    token, source = resolve_xai_token(api_key)
    if not token:
        raise RuntimeError("No Grok CLI session or XAI_API_KEY")
    url = (base_url or XAI_BASE_URL).rstrip("/")
    try:
        return stream_openai(
            api_key=token,
            base_url=url,
            model=model,
            messages=messages,
            on_delta=on_delta,
            temperature=temperature,
        )
    except Exception as exc:
        if "401" in str(exc) and source == "grok-cli":
            token, _ = resolve_xai_token(api_key)
            return stream_openai(
                api_key=token,
                base_url=url,
                model=model,
                messages=messages,
                on_delta=on_delta,
                temperature=temperature,
            )
        if model != "grok-4.6" and "model" in str(exc).lower():
            bus.emit({"type": "log", "message": f"{model} unavailable, using grok-4.6"})
            return stream_openai(
                api_key=token,
                base_url=url,
                model="grok-4.6",
                messages=messages,
                on_delta=on_delta,
                temperature=temperature,
            )
        bus.emit({"type": "log", "message": f"Grok failed: {exc}"})
        raise
