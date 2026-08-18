from __future__ import annotations

import io
import os
import signal
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

from javis.audio.players import PLAYER_MARK, kill_stray_players
from javis.auth_xai import resolve_xai_token
from javis.bootstrap import ensure_piper_voice
from javis.config import SAMPLE_RATE
from javis.events import bus
from javis.settings import voice_spec

try:
    import sounddevice as sd
except Exception:  # pragma: no cover
    sd = None


class Speaker:
    def __init__(self) -> None:
        self.engine = "none"
        self.voice_id = "piper-alan"
        self._voice = None
        self._sample_rate = 22050
        self._stop = False
        self._piper_name = ""
        self._player: subprocess.Popen | None = None
        self._player_lock = threading.Lock()

    def load(self) -> None:
        self.apply(voice_spec())

    def apply(self, spec: dict | None = None) -> None:
        spec = spec or voice_spec()
        self.voice_id = spec["id"]
        self._stop = False
        bus.set_status(message="Tuning voice…", tts="loading")
        if spec.get("engine") == "xai":
            token, _src = resolve_xai_token()
            if token:
                self._voice = None
                self.engine = f"xai-{spec.get('voice_id') or 'leo'}"
                bus.set_status(tts=self.engine)
                return
            bus.emit({"type": "log", "message": "xAI voice needs Grok login; using local Alan."})
            spec = voice_spec("piper-alan")
            self.voice_id = spec["id"]
        try:
            name = spec.get("piper") or "en_GB-alan-medium"
            if name != self._piper_name or self._voice is None:
                path = ensure_piper_voice(name)
                from piper import PiperVoice

                self._voice = PiperVoice.load(str(path))
                self._piper_name = name
                cfg = getattr(self._voice, "config", None)
                if cfg is not None and getattr(cfg, "sample_rate", None):
                    self._sample_rate = int(cfg.sample_rate)
            self.engine = f"piper-{name.split('-')[1] if '-' in name else name}"
            bus.set_status(tts=self.engine)
            return
        except Exception as exc:
            bus.emit({"type": "log", "message": f"Piper load failed: {exc}"})

        if shutil.which("espeak-ng") or shutil.which("espeak"):
            self.engine = "espeak"
            bus.set_status(tts="espeak")
            return
        self.engine = "none"
        bus.set_status(tts="none")

    def interrupt(self) -> None:
        self._stop = True
        self._kill_player()
        kill_stray_players()
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass

    def _kill_player(self) -> None:
        with self._player_lock:
            proc = self._player
            self._player = None
        if proc is None or proc.poll() is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=0.4)
        except Exception:
            pass

    def speak(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        self._stop = False
        spec = voice_spec(self.voice_id)
        audio, rate = None, self._sample_rate
        if spec.get("engine") == "xai" and self.engine.startswith("xai"):
            audio, rate = self._synth_xai(text, str(spec.get("voice_id") or "leo"))
        if audio is None:
            audio, rate = self._synth_local(text)
        if audio is None or self._stop:
            return
        self._play(audio, rate)

    def _synth_local(self, text: str) -> tuple[np.ndarray | None, int]:
        if self._voice is not None:
            return self._synth_piper(text), self._sample_rate
        if self.engine == "espeak":
            return self._synth_espeak(text)
        return None, self._sample_rate

    def _synth_piper(self, text: str) -> np.ndarray:
        chunks: list[np.ndarray] = []
        synthesize = getattr(self._voice, "synthesize", None)
        if callable(synthesize):
            try:
                try:
                    stream = synthesize(text, length_scale=1.08)
                except TypeError:
                    stream = synthesize(text)
                for chunk in stream:
                    if self._stop:
                        break
                    audio = getattr(chunk, "audio_int16_bytes", None)
                    if audio:
                        chunks.append(np.frombuffer(audio, dtype=np.int16))
                    elif hasattr(chunk, "audio_float_array"):
                        arr = np.asarray(chunk.audio_float_array, dtype=np.float32)
                        chunks.append((np.clip(arr, -1, 1) * 32767).astype(np.int16))
                    elif isinstance(chunk, (bytes, bytearray)):
                        chunks.append(np.frombuffer(chunk, dtype=np.int16))
            except TypeError:
                chunks = []
        if chunks:
            pcm = np.concatenate(chunks)
            return pcm.astype(np.float32) / 32768.0

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self._sample_rate)
            synth_wav = getattr(self._voice, "synthesize_wav", None)
            if callable(synth_wav):
                synth_wav(text, wav)
        raw = buf.getvalue()
        if len(raw) < 44:
            return np.zeros(0, dtype=np.float32)
        with wave.open(io.BytesIO(raw), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
            self._sample_rate = wav.getframerate()
        return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0

    def _synth_xai(self, text: str, voice_id: str) -> tuple[np.ndarray | None, int]:
        token, _src = resolve_xai_token()
        if not token:
            return None, self._sample_rate
        import httpx

        try:
            resp = httpx.post(
                "https://api.x.ai/v1/tts",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "text": text,
                    "voice_id": voice_id,
                    "language": "en",
                    "output_format": {"codec": "wav", "sample_rate": 24000},
                },
                timeout=60.0,
            )
            if resp.status_code >= 400:
                resp = httpx.post(
                    "https://api.x.ai/v1/tts",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"text": text, "voice_id": voice_id, "language": "en"},
                    timeout=60.0,
                )
            resp.raise_for_status()
        except Exception as exc:
            bus.emit({"type": "log", "message": f"xAI TTS failed: {exc}"})
            return None, self._sample_rate
        return _decode_audio(resp.content, resp.headers.get("content-type", ""))

    def _synth_espeak(self, text: str) -> tuple[np.ndarray | None, int]:
        bin_name = shutil.which("espeak-ng") or shutil.which("espeak")
        if not bin_name:
            return None, SAMPLE_RATE
        try:
            proc = subprocess.run(
                [bin_name, "-v", "en-gb", "-s", "145", "--stdout", text],
                capture_output=True,
                check=False,
                timeout=30,
            )
        except Exception:
            return None, SAMPLE_RATE
        if proc.returncode != 0 or not proc.stdout:
            return None, SAMPLE_RATE
        try:
            with wave.open(io.BytesIO(proc.stdout), "rb") as wav:
                rate = wav.getframerate()
                frames = wav.readframes(wav.getnframes())
                sw = wav.getsampwidth()
        except Exception:
            return None, SAMPLE_RATE
        if sw == 2:
            pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            pcm = np.frombuffer(frames, dtype=np.uint8).astype(np.float32)
            pcm = (pcm - 128.0) / 128.0
        return pcm, rate

    def _play(self, audio: np.ndarray, rate: int) -> None:
        if audio.size == 0:
            return
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 0.02:
            audio = audio * (0.88 / peak)
        hop = max(1, int(rate * 0.08))
        for i in range(0, min(audio.size, hop * 3), hop):
            bus.level(min(1.0, float(np.sqrt(np.mean(np.square(audio[i : i + hop])))) * 3.2), True, source="tts")
        path = Path(tempfile.mkstemp(prefix=PLAYER_MARK, suffix=".wav")[1])
        data = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(rate))
            wf.writeframes(data.tobytes())
        try:
            self._play_file(path)
        finally:
            path.unlink(missing_ok=True)

    def _play_file(self, path: Path) -> None:
        players = []
        if shutil.which("ffplay"):
            players.append(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-af", "volume=1.3", str(path)]
            )
        if shutil.which("pw-play"):
            players.append(["pw-play", str(path)])
        if shutil.which("paplay"):
            players.append(["paplay", str(path)])
        for cmd in players:
            if self._stop:
                return
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except Exception:
                continue
            with self._player_lock:
                self._player = proc
            while proc.poll() is None:
                if self._stop:
                    self._kill_player()
                    return
                time.sleep(0.04)
            with self._player_lock:
                if self._player is proc:
                    self._player = None
            if proc.returncode in {0, None}:
                return
        if sd is not None:
            try:
                with wave.open(str(path), "rb") as wf:
                    rate = wf.getframerate()
                    pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
                hop = max(1, int(rate * 0.08))
                for i in range(0, pcm.size, hop):
                    if self._stop:
                        try:
                            sd.stop()
                        except Exception:
                            pass
                        return
                    sd.play(pcm[i : i + hop], rate, blocking=True)
            except Exception as exc:
                bus.emit({"type": "log", "message": f"Playback failed: {exc}"})


def _decode_audio(blob: bytes, content_type: str) -> tuple[np.ndarray | None, int]:
    if blob[:4] == b"RIFF":
        try:
            with wave.open(io.BytesIO(blob), "rb") as wav:
                rate = wav.getframerate()
                frames = wav.readframes(wav.getnframes())
                sw = wav.getsampwidth()
            if sw == 2:
                pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            else:
                pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            return pcm, rate
        except Exception:
            pass
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None, 24000
    suffix = ".mp3"
    if "wav" in content_type:
        suffix = ".wav"
    elif "ogg" in content_type:
        suffix = ".ogg"
    tmp = Path(tempfile.mkstemp(suffix=suffix)[1])
    try:
        tmp.write_bytes(blob)
        proc = subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-i",
                str(tmp),
                "-f",
                "f32le",
                "-acodec",
                "pcm_f32le",
                "-ac",
                "1",
                "-ar",
                "24000",
                "pipe:1",
            ],
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return None, 24000
        pcm = np.frombuffer(proc.stdout, dtype=np.float32)
        return pcm, 24000
    finally:
        tmp.unlink(missing_ok=True)


def chime() -> None:
    if sd is None:
        return
    sr = 22050
    t = np.linspace(0, 0.18, int(sr * 0.18), endpoint=False)
    wave1 = np.sin(2 * np.pi * 523.25 * t) * np.exp(-t * 14)
    wave2 = np.sin(2 * np.pi * 784.0 * t) * np.exp(-t * 11) * 0.55
    audio = (wave1 + wave2).astype(np.float32) * 0.22
    try:
        sd.play(audio, sr, blocking=True)
    except Exception:
        pass
