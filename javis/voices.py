from __future__ import annotations

from pathlib import Path

from javis.config import MODELS

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

PIPER_CATALOG = {
    "en_GB-alan-medium": {
        "onnx": f"{HF}/en/en_GB/alan/medium/en_GB-alan-medium.onnx",
        "json": f"{HF}/en/en_GB/alan/medium/en_GB-alan-medium.onnx.json",
    },
    "en_GB-northern_english_male-medium": {
        "onnx": f"{HF}/en/en_GB/northern_english_male/medium/en_GB-northern_english_male-medium.onnx",
        "json": f"{HF}/en/en_GB/northern_english_male/medium/en_GB-northern_english_male-medium.onnx.json",
    },
}


def piper_paths(name: str) -> tuple[Path, Path]:
    folder = MODELS / "piper"
    return folder / f"{name}.onnx", folder / f"{name}.onnx.json"
