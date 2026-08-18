from __future__ import annotations

import shutil
import subprocess
import threading
from collections import deque

import numpy as np

from javis.config import SAMPLE_RATE
from javis.events import bus

BLOCK = 800  # 50 ms at 16 kHz — same frame as Talk's detector


class Mic:
    """ffmpeg Pulse/PipeWire capture: 16 kHz mono, 80 Hz high-pass."""

    def __init__(self) -> None:
        self.rate = SAMPLE_RATE
        self._q: deque[np.ndarray] = deque()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.ok = False
        self.backend = "none"

    def start(self) -> bool:
        cmd = self._cmd()
        if not cmd:
            bus.emit({"type": "log", "message": "No ffmpeg/pw-record capture backend"})
            return False
        try:
            self._stop.clear()
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=BLOCK * 4,
            )
        except Exception as exc:
            bus.set_status(mic=False)
            bus.emit({"type": "log", "message": f"Microphone failed: {exc}"})
            return False
        self.ok = True
        bus.set_status(mic=True)
        self._thread = threading.Thread(target=self._read, name="javis-mic", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=1)
            except Exception:
                self._proc.kill()
        self._proc = None
        self.ok = False

    def _cmd(self) -> list[str] | None:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            self.backend = "ffmpeg-pulse"
            return [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "pulse",
                "-i",
                "default",
                "-ac",
                "1",
                "-ar",
                str(self.rate),
                "-af",
                "highpass=f=80",
                "-f",
                "s16le",
                "pipe:1",
            ]
        if shutil.which("pw-record"):
            self.backend = "pw-record"
            return [
                "pw-record",
                "--rate",
                str(self.rate),
                "--channels",
                "1",
                "--format",
                "s16",
                "-",
            ]
        return None

    def _read(self) -> None:
        stream = self._proc.stdout if self._proc else None
        if stream is None:
            return
        want = BLOCK * 2
        while not self._stop.is_set():
            raw = stream.read(want)
            if not raw:
                break
            n = len(raw) // 2
            if n <= 0:
                continue
            pcm = np.frombuffer(raw[: n * 2], dtype="<i2").astype(np.float32) / 32768.0
            with self._lock:
                self._q.append(pcm)
                pending = sum(len(b) for b in self._q)
                while pending > self.rate * 4 and self._q:
                    dropped = self._q.popleft()
                    pending -= len(dropped)

    def pull(self) -> np.ndarray:
        with self._lock:
            if not self._q:
                return np.zeros(0, dtype=np.float32)
            chunks = list(self._q)
            self._q.clear()
        return np.concatenate(chunks)
