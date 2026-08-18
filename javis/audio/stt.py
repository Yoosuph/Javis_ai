from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from javis.config import ROOT
from javis.events import bus

TALK_PY = Path.home() / ".grok" / "skills" / "talk" / "scripts" / "talk.py"
WHISPER_MODEL = Path.home() / ".local" / "share" / "talk" / "ggml-small.en-q5_1.bin"
TINY_DIR = (
    ROOT
    / "models"
    / "whisper"
    / "models--Systran--faster-whisper-tiny.en"
    / "snapshots"
    / "0d3d19a32d3338f10357c0889762bd8d64bbdeba"
)


class Transcriber:
    def __init__(self) -> None:
        self.name = "none"
        self._fw = None

    def load(self) -> None:
        if self._load_faster_whisper():
            return
        if TALK_PY.is_file() and shutil.which("whisper-cli") and WHISPER_MODEL.is_file():
            self.name = "talk+whisper-cli"
        elif shutil.which("whisper-cli") and WHISPER_MODEL.is_file():
            self.name = "whisper-cli"
        else:
            self.name = "none"
        bus.set_status(stt=self.name)

    def _load_faster_whisper(self) -> bool:
        try:
            from faster_whisper import WhisperModel
        except Exception:
            return False
        path = str(TINY_DIR) if (TINY_DIR / "model.bin").is_file() else "tiny.en"
        try:
            self._fw = WhisperModel(path, device="cpu", compute_type="int8")
        except Exception:
            try:
                self._fw = WhisperModel(path, device="cpu", compute_type="float32")
            except Exception as exc:
                bus.emit({"type": "log", "message": f"faster-whisper load failed: {exc}"})
                self._fw = None
                return False
        self.name = "faster-whisper-tiny.en"
        bus.set_status(stt=self.name)
        return True

    def transcribe(self, pcm: np.ndarray, sample_rate: int = 16_000, wake: bool = False) -> str:
        if pcm.size < int(sample_rate * 0.18):
            return ""
        peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
        if 0.012 < peak < 0.45:
            pcm = pcm * (0.55 / peak)
        if self._fw is not None:
            text = self._faster(pcm, sample_rate, wake=wake)
            return _clean(text or "")
        wav = _write_wav(pcm, sample_rate)
        try:
            text = self._whisper_cli(wav, wake=wake) or self._talk(wav)
            return _clean(text or "")
        finally:
            wav.unlink(missing_ok=True)

    def _faster(self, pcm: np.ndarray, sample_rate: int, wake: bool) -> str | None:
        audio = np.ascontiguousarray(pcm, dtype=np.float32)
        kwargs = {
            "language": "en",
            "beam_size": 1,
            "best_of": 1,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "without_timestamps": True,
            "no_speech_threshold": 0.45 if wake else 0.6,
        }
        if wake:
            kwargs["initial_prompt"] = "Javis."
        try:
            segments, _info = self._fw.transcribe(audio, **kwargs)
            text = " ".join(seg.text.strip() for seg in segments).strip()
        except Exception as exc:
            bus.emit({"type": "log", "message": f"STT failed: {exc}"})
            return None
        return text or None

    def _talk(self, wav: Path) -> str | None:
        if not TALK_PY.is_file():
            return None
        py = "/usr/bin/python3"
        if not Path(py).is_file():
            py = shutil.which("python3") or "python3"
        proc = subprocess.run(
            [py, str(TALK_PY), "transcribe", "--file", str(wav), "--plain"],
            check=False,
            capture_output=True,
            text=True,
            timeout=25,
        )
        if proc.returncode != 0:
            return None
        return (proc.stdout or "").strip() or None

    def _whisper_cli(self, wav: Path, wake: bool = False) -> str | None:
        binary = shutil.which("whisper-cli")
        if not binary or not WHISPER_MODEL.is_file():
            return None
        env = os.environ.copy()
        env["DEBUGINFOD_URLS"] = ""
        cmd = [
            binary,
            "-m",
            str(WHISPER_MODEL),
            "-f",
            str(wav),
            "-l",
            "en",
            "-nt",
            "-np",
            "-t",
            "4",
            "-bs",
            "1",
            "-bo",
            "1",
        ]
        if wake:
            cmd.extend(["--prompt", "Javis."])
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
        )
        if proc.returncode != 0:
            return None
        lines = []
        for ln in (proc.stdout or "").splitlines():
            s = ln.strip()
            if s and not s.startswith("["):
                lines.append(s)
        return " ".join(lines).strip() or None


def _clean(text: str) -> str:
    low = text.lower().strip().strip(" .!?")
    if low in {"", "[blank_audio]", "[beep]", "[music]", "[silence]", "you", "the", ".", "thanks", "thank you"}:
        return ""
    return text.strip()


def _write_wav(pcm: np.ndarray, rate: int) -> Path:
    path = Path(tempfile.mkstemp(prefix="javis-", suffix=".wav")[1])
    data = (np.clip(pcm, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(data.tobytes())
    return path
