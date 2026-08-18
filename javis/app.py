from __future__ import annotations

import asyncio
import base64
import json
import threading
import time
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from javis.audio.pipeline import Pipeline
from javis.config import FRONTEND, HOST, PORT
from javis.events import bus
from javis.settings import (
    delete_provider,
    public_view,
    set_active,
    set_voice,
    upsert_provider,
)

pipeline = Pipeline()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bus.bind_loop(asyncio.get_running_loop())
    view = public_view()
    bus.set_status(
        brain=view.get("brain") or "local",
        brain_ready=view.get("brain_ready"),
        auth_signed_in=bool((view.get("auth") or {}).get("signed_in")),
        auth_name=(view.get("auth") or {}).get("name"),
        state="booting",
        message="Initialising faculties…",
    )
    pipeline.start()
    yield
    pipeline.stop()
    from javis.desktop import stop_host

    stop_host()


app = FastAPI(title="Javis", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
async def hud() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/overlay")
async def overlay() -> FileResponse:
    return FileResponse(FRONTEND / "overlay.html")


@app.get("/panel")
async def panel() -> FileResponse:
    return FileResponse(
        FRONTEND / "panel.html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, **bus.snapshot()}


@app.get("/api/pulse")
async def pulse() -> dict:
    snap = bus.snapshot()
    return {
        "ok": True,
        "state": snap.get("state"),
        "rms": float(snap.get("rms") or 0),
        "speech": bool(snap.get("speech")),
        "source": snap.get("level_source") or "mic",
        "card": snap.get("card"),
        "card_until": float(snap.get("card_until") or 0),
    }


@app.get("/api/settings")
async def get_settings() -> dict:
    return public_view()


@app.post("/api/providers")
async def add_provider(payload: dict) -> dict:
    try:
        view = upsert_provider(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    pipeline.refresh_status()
    return view


@app.delete("/api/providers/{provider_id}")
async def remove_provider(provider_id: str) -> dict:
    try:
        view = delete_provider(provider_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    pipeline.refresh_status()
    return view


@app.post("/api/brain")
async def choose_brain(payload: dict) -> dict:
    try:
        view = set_active(str(payload.get("id") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    pipeline.refresh_status()
    return view


@app.post("/api/voice")
async def choose_voice(payload: dict) -> dict:
    try:
        view = set_voice(str(payload.get("id") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    pipeline.apply_voice()
    return view


@app.post("/api/mic/pause")
async def pause_mic() -> dict:
    # PipeWire can share the digital mic. Never drop Javis's ear
    # or the wake word dies the moment Talk PTT fires.
    return {"ok": True, "mic": pipeline.mic.ok, "shared": True}


@app.post("/api/card")
async def api_card(payload: dict) -> dict:
    from javis.card import extract_card

    if payload.get("type"):
        _, card = extract_card(".\nCARD: " + json.dumps(payload))
        if card is None and payload.get("type") not in {"text", "none", "joke"}:
            card = payload
        if card is not None and payload.get("write_ms"):
            card["write_ms"] = payload.get("write_ms")
    else:
        card = None
    bus.set_status(card=card, card_until=0 if card is None else time.time() + 8)
    if card:
        bus.emit({"type": "card", "card": card})
    return {"ok": True, "card": card}


@app.post("/api/hush")
async def api_hush() -> dict:
    pipeline.hush()
    return {"ok": True, "hushed": True}


@app.post("/api/summon")
async def api_summon() -> dict:
    from javis.desktop import summon

    summon()
    return {"ok": True, "summoned": True}


@app.post("/api/test/wake")
async def test_wake() -> dict:
    """Feed a local 'Javis' clip through the same path as the microphone."""
    from pathlib import Path
    import wave

    path = Path("/tmp/say-javis.wav")
    if not path.is_file():
        raise HTTPException(404, "no canned wake clip")
    with wave.open(str(path), "rb") as wf:
        pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        sr = wf.getframerate()
    if sr and sr != 16_000 and pcm.size:
        n = int(round(pcm.size * 16_000 / sr))
        x = np.linspace(0, 1, pcm.size)
        xi = np.linspace(0, 1, max(n, 1))
        pcm = np.interp(xi, x, pcm).astype(np.float32)
    threading.Thread(target=pipeline._handle_pcm, args=(pcm, True), daemon=True).start()
    return {"ok": True, "samples": int(pcm.size)}


@app.post("/api/mic/resume")
async def resume_mic() -> dict:
    alive = bool(pipeline.mic.ok and pipeline.mic._proc and pipeline.mic._proc.poll() is None)
    if alive:
        return {"ok": True, "mic": True}
    ok = pipeline.mic.start()
    bus.set_status(mic=ok, message="Standing by. Say Javis." if ok else "Microphone failed.")
    return {"ok": ok, "mic": ok}


@app.post("/api/voice/preview")
async def preview_voice() -> dict:
    threading.Thread(
        target=pipeline.tts.speak,
        args=("Online, sir. Faculties aligned.",),
        daemon=True,
    ).start()
    return {"ok": True}


@app.websocket("/ws")
async def ws_hud(ws: WebSocket) -> None:
    await bus.register(ws)
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            kind = msg.get("type")
            if kind == "ptt":
                pipeline.set_ptt(bool(msg.get("on")))
            elif kind == "text":
                pipeline.ask_text(str(msg.get("text") or ""))
            elif kind == "sleep":
                pipeline.sleep()
            elif kind == "cancel":
                pipeline.hush()
                pipeline.sleep()
            elif kind == "audio":
                pcm = _decode_pcm(msg.get("pcm"), int(msg.get("sr") or 16_000))
                if pcm.size:
                    pipeline.push_browser_pcm(pcm)
            elif kind == "open":
                from javis.tools.runtime import execute, publish

                result = execute("open_path", str(msg.get("path") or ""))
                publish(result)
    except WebSocketDisconnect:
        bus.drop(ws)
    except Exception:
        bus.drop(ws)


def _decode_pcm(b64, sr: int) -> np.ndarray:
    if not b64:
        return np.zeros(0, dtype=np.float32)
    try:
        raw = base64.b64decode(b64)
    except Exception:
        return np.zeros(0, dtype=np.float32)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if sr and sr != 16_000 and pcm.size:
        # Linear resample — good enough for a held-space utterance.
        n = int(round(pcm.size * 16_000 / sr))
        x = np.linspace(0, 1, pcm.size)
        xi = np.linspace(0, 1, max(n, 1))
        pcm = np.interp(xi, x, pcm).astype(np.float32)
    return pcm


def main() -> None:
    import argparse
    import threading
    import webbrowser

    import uvicorn

    parser = argparse.ArgumentParser(prog="javis", description="Javis — holographic voice aide")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--kiosk", action="store_true", help="Open Chromium fullscreen")
    parser.add_argument("--start", action="store_true", help="Start Javis in the background")
    parser.add_argument("--stop", action="store_true", help="Stop the background Javis service")
    parser.add_argument("--hush", action="store_true", help="Cut current speech; leave Javis running")
    parser.add_argument("--restart", action="store_true", help="Restart the background service")
    parser.add_argument("--status", action="store_true", help="Show whether Javis is running")
    args = parser.parse_args()

    from javis.service import hush as svc_hush
    from javis.service import start as svc_start
    from javis.service import status as svc_status
    from javis.service import stop as svc_stop

    if args.hush:
        raise SystemExit(svc_hush())
    if args.stop:
        raise SystemExit(svc_stop())
    if args.status:
        raise SystemExit(svc_status())
    if args.restart:
        svc_stop()
        raise SystemExit(svc_start(args.host, args.port))
    if args.start:
        raise SystemExit(svc_start(args.host, args.port))

    url = f"http://{args.host}:{args.port}/"
    if not args.no_browser:
        threading.Thread(target=_open_hud, args=(url, args.kiosk), daemon=True).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


def _open_hud(url: str, kiosk: bool) -> None:
    import shutil
    import subprocess
    import time

    time.sleep(0.8)
    chrome = (
        shutil.which("chromium")
        or shutil.which("google-chrome-stable")
        or shutil.which("google-chrome")
    )
    flags = [
        f"--app={url}",
        "--new-window",
        "--disable-features=Translate",
        "--class=JavisHUD",
    ]
    if kiosk:
        flags.append("--start-fullscreen")
    if chrome:
        try:
            subprocess.Popen(
                [chrome, *flags],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except Exception:
            pass
    webbrowser.open(url)
