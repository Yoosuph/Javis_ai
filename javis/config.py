from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

FRONTEND = ROOT / "frontend"
MODELS = ROOT / "models"
BIN = ROOT / "bin"

HOST = os.getenv("JAVIS_HOST", "127.0.0.1")
PORT = int(os.getenv("JAVIS_PORT", "7749"))

XAI_API_KEY = (os.getenv("XAI_API_KEY") or "").strip()
XAI_BASE_URL = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1")
MODEL = os.getenv("JAVIS_MODEL", "grok-4.6")

STT_MODEL = os.getenv("JAVIS_STT_MODEL", "tiny.en")
WAKE_WORD = os.getenv("JAVIS_WAKE_WORD", "javis").strip().lower() or "javis"
USER_NAME = os.getenv("JAVIS_USER_NAME", "sir").strip() or "sir"

SAMPLE_RATE = 16_000
BLOCK_SIZE = 512

FOLLOWUP_SECONDS = 12.0
SLEEP_SECONDS = 180.0
LISTEN_SILENCE = 0.55
STANDBY_SILENCE = 0.45
MIN_UTTERANCE = 0.40
MAX_UTTERANCE = 14.0

PIPER_VOICE = os.getenv("JAVIS_PIPER_VOICE", "en_GB-alan-medium")
PIPER_VOICE_ONNX = MODELS / "piper" / f"{PIPER_VOICE}.onnx"
PIPER_VOICE_JSON = MODELS / "piper" / f"{PIPER_VOICE}.onnx.json"

WHISPER_DIR = MODELS / "whisper"


def brain_mode() -> str:
    from javis.settings import brain_mode as live

    return live()
