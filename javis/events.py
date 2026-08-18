from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any

from fastapi import WebSocket


class EventBus:
    """Thread-safe fan-out to HUD websocket clients."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[WebSocket] = set()
        self._lock = threading.Lock()
        self._last_level = 0.0
        self.status: dict[str, Any] = {
            "state": "booting",
            "brain": "unknown",
            "mic": False,
            "tts": "none",
            "stt": "none",
            "ready": False,
            "message": "Initialising faculties…",
            "heard": "",
            "reply": "",
            "summoned": False,
            "rms": 0.0,
            "speech": False,
            "level_source": "mic",
            "card": None,
            "card_until": 0,
        }

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def snapshot(self) -> dict[str, Any]:
        return dict(self.status)

    def set_status(self, **kwargs: Any) -> None:
        self.status.update(kwargs)
        self.emit({"type": "status", **self.snapshot()})

    def emit(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "heard":
            self.status["heard"] = event.get("text") or ""
        if kind == "reply":
            self.status["reply"] = event.get("text") or ""
        event.setdefault("ts", time.time())
        loop = self.loop
        if loop is None or not loop.is_running():
            return
        asyncio.run_coroutine_threadsafe(self._broadcast(event), loop)

    def level(self, rms: float, speech: bool, source: str = "mic") -> None:
        now = time.time()
        if now - self._last_level < 0.04:
            return
        self._last_level = now
        value = round(float(rms), 4)
        self.status["rms"] = value
        self.status["speech"] = bool(speech)
        self.status["level_source"] = source
        self.emit(
            {
                "type": "level",
                "rms": value,
                "speech": speech,
                "source": source,
            }
        )

    async def register(self, ws: WebSocket) -> None:
        await ws.accept()
        with self._lock:
            self.clients.add(ws)
        await ws.send_text(json.dumps({"type": "status", **self.snapshot()}))

    def drop(self, ws: WebSocket) -> None:
        with self._lock:
            self.clients.discard(ws)

    async def _broadcast(self, event: dict[str, Any]) -> None:
        payload = json.dumps(event)
        dead: list[WebSocket] = []
        with self._lock:
            clients = list(self.clients)
        for ws in clients:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.drop(ws)


bus = EventBus()
