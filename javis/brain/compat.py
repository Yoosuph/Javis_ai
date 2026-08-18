from __future__ import annotations

from collections.abc import Callable

from javis.events import bus


def stream_openai(
    *,
    api_key: str,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    on_delta: Callable[[str], None],
    temperature: float = 0.7,
) -> str:
    from openai import OpenAI

    client = OpenAI(api_key=api_key or "none", base_url=base_url, timeout=90.0)
    try:
        stream = client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            temperature=temperature,
        )
        out: list[str] = []
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content or ""
            if delta:
                out.append(delta)
                on_delta(delta)
        return "".join(out).strip()
    except Exception as exc:
        bus.emit({"type": "log", "message": f"{base_url} chat failed: {exc}"})
        raise
