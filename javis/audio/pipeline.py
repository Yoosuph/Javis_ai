from __future__ import annotations

import random
import threading
import time
from enum import Enum

import numpy as np

from javis.audio.capture import Mic
from javis.audio.stt import Transcriber
from javis.audio.tts import Speaker, chime
from javis.audio.vad import SpeechGate
from javis.audio.wake import find_wake, is_hush, is_sleep
from javis.brain.router import Brain
from javis.auth_xai import session_public
from javis.config import (
    FOLLOWUP_SECONDS,
    LISTEN_SILENCE,
    MAX_UTTERANCE,
    MIN_UTTERANCE,
    SAMPLE_RATE,
    SLEEP_SECONDS,
    STANDBY_SILENCE,
)
from javis.desktop import dismiss, summon
from javis.settings import brain_mode, public_view, voice_spec
from javis.events import bus

ACKS = ("Yes, sir?", "At once, sir.", "Listening, sir.")


class Phase(str, Enum):
    STANDBY = "standby"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


class Pipeline:
    def __init__(self) -> None:
        self.mic = Mic()
        self.vad = SpeechGate()
        self.stt = Transcriber()
        self.tts = Speaker()
        self.brain = Brain()
        self.phase = Phase.STANDBY
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ptt = False
        self._ptt_buf: list[np.ndarray] = []
        self._utter: list[np.ndarray] = []
        self._in_speech = False
        self._silence_s = 0.0
        self._speech_s = 0.0
        self._follow_until = 0.0
        self._deaf_until = 0.0
        self._last_active = time.time()
        self._asleep = False
        self._lock = threading.Lock()
        self._busy = threading.Lock()
        self._stt_lock = threading.Lock()
        self._ring: list[np.ndarray] = []
        self._ring_n = 0
        self._last_wake_scan = 0.0
        self._last_barge_scan = 0.0
        self._cancel = False
        self.ready = False

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._boot_and_run, name="javis-ear", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.hush()
        self.mic.stop()

    def hush(self) -> None:
        """Cut speech immediately and listen again. Does not shut the service down."""
        self._cancel = True
        self.tts.interrupt()
        bus.set_status(card=None, card_until=0, message="Stopped. Your move.")
        now = time.time()
        self._deaf_until = now + 0.35
        self._follow_until = now + FOLLOWUP_SECONDS
        self._last_active = now
        if self.phase in {Phase.SPEAKING, Phase.THINKING}:
            self._set_phase(Phase.LISTENING, "Stopped. Your move.")

    def set_ptt(self, on: bool) -> None:
        blob = np.zeros(0, dtype=np.float32)
        with self._lock:
            if on and not self._ptt:
                self._ptt_buf.clear()
                self.hush()
                summon()
                self._set_phase(Phase.LISTENING, "Listening, sir.")
            if not on and self._ptt:
                blob = self._concat(self._ptt_buf)
                self._ptt_buf.clear()
            self._ptt = on
        if on:
            return
        if blob.size:
            threading.Thread(target=self._handle_pcm, args=(blob, False), daemon=True).start()
        else:
            self._arm_followup()

    def push_browser_pcm(self, pcm: np.ndarray) -> None:
        threading.Thread(target=self._handle_pcm, args=(pcm, False), daemon=True).start()

    def ask_text(self, text: str) -> None:
        threading.Thread(target=self._handle_text, args=(text, False), daemon=True).start()

    def apply_voice(self) -> None:
        self.tts.apply(voice_spec())
        bus.set_status(voice=self.tts.voice_id, tts=self.tts.engine, brain=brain_mode())

    def refresh_status(self) -> None:
        auth = session_public()
        view = public_view()
        bus.set_status(
            brain=brain_mode(),
            brain_ready=view.get("brain_ready"),
            auth_name=auth.get("name"),
            auth_signed_in=auth.get("signed_in"),
            voice=self.tts.voice_id,
        )

    def sleep(self) -> None:
        self._cancel = True
        self.tts.interrupt()
        self.brain.reset()
        self._follow_until = 0
        self._asleep = True
        bus.set_status(card=None, card_until=0)
        self._set_phase(Phase.STANDBY, "Sleeping. Say Javis.")
        dismiss()

    def _boot_and_run(self) -> None:
        try:
            self.stt.load()
            self.tts.load()
            self.mic.start()
            self._deaf_until = time.time() + 1.6
            self._last_active = time.time()
            self.ready = True
            auth = session_public()
            view = public_view()
            bus.set_status(
                ready=True,
                brain=brain_mode(),
                brain_ready=view.get("brain_ready"),
                auth_name=auth.get("name"),
                auth_signed_in=auth.get("signed_in"),
                voice=self.tts.voice_id,
                state=Phase.STANDBY.value,
                message="Standing by. Say Javis.",
            )
            self._run_loop()
        except Exception as exc:
            bus.set_status(ready=False, state="error", message=str(exc))
            bus.emit({"type": "log", "message": f"Pipeline failed: {exc}"})

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            block = self.mic.pull()
            if block.size == 0:
                time.sleep(0.02)
                self._check_followup_timeout()
                continue
            rms, speech = self.vad.update(block)
            # Never drive the orb from fan/room energy — only confirmed speech or TTS.
            if speech and self.phase in (Phase.LISTENING,):
                bus.level(rms, True, source="mic")
            elif self.phase not in (Phase.SPEAKING,):
                bus.level(0.0, False, source="mic")

            with self._lock:
                ptt = self._ptt
            if ptt:
                self._ptt_buf.append(block)
                continue

            if self.phase in (Phase.THINKING, Phase.SPEAKING):
                self._push_ring(block)
                if speech:
                    self._maybe_scan_barge()
                continue
            if time.time() < self._deaf_until:
                continue

            if self.phase == Phase.STANDBY:
                # Wake is a rolling burst scan — never send fan/room to full STT.
                self._push_ring(block)
                self._maybe_scan_wake(speech)
                if not speech:
                    self._check_followup_timeout()
                continue

            if speech:
                if not self._in_speech:
                    self._in_speech = True
                    self._utter = []
                    self._speech_s = 0.0
                    self._silence_s = 0.0
                self._utter.append(block)
                self._speech_s += len(block) / SAMPLE_RATE
                self._silence_s = 0.0
                if self._speech_s >= MAX_UTTERANCE:
                    self._flush_utterance()
            else:
                if self._in_speech:
                    self._utter.append(block)
                    self._silence_s += len(block) / SAMPLE_RATE
                    if self._silence_s >= LISTEN_SILENCE:
                        self._flush_utterance()
                else:
                    self._check_followup_timeout()

    def _flush_utterance(self) -> None:
        speech_s = self._speech_s
        pcm = self._concat(self._utter)
        self._in_speech = False
        self._utter = []
        self._speech_s = 0.0
        self._silence_s = 0.0
        if speech_s < MIN_UTTERANCE or pcm.size == 0:
            return
        require_wake = self.phase == Phase.STANDBY and time.time() > self._follow_until
        threading.Thread(
            target=self._handle_pcm,
            args=(pcm, require_wake),
            daemon=True,
        ).start()

    def _handle_pcm(self, pcm: np.ndarray, require_wake: bool) -> None:
        # Wake spotting stays unlocked so room noise cannot block a typed command.
        if require_wake:
            self._handle_pcm_locked(pcm, True)
            return
        if not self._busy.acquire(blocking=False):
            return
        try:
            self._handle_pcm_locked(pcm, False)
        finally:
            self._busy.release()

    def _push_ring(self, block: np.ndarray) -> None:
        self._ring.append(block)
        self._ring_n += len(block)
        while self._ring_n > SAMPLE_RATE * 3 and self._ring:
            dropped = self._ring.pop(0)
            self._ring_n -= len(dropped)

    def _maybe_scan_wake(self, vad_speech: bool = False) -> None:
        now = time.time()
        if now - self._last_wake_scan < 0.55:
            return
        if self._ring_n < int(SAMPLE_RATE * 0.40):
            return
        pcm = self._concat(self._ring)
        n_recent = int(SAMPLE_RATE * 0.55)
        recent = pcm[-n_recent:]
        prior = pcm[:-n_recent] if pcm.size > n_recent else pcm[:0]
        recent_rms = float(np.sqrt(np.mean(np.square(recent, dtype=np.float64)))) if recent.size else 0.0
        prior_rms = float(np.sqrt(np.mean(np.square(prior, dtype=np.float64)))) if prior.size else 0.0
        peak = float(np.max(np.abs(recent))) if recent.size else 0.0
        # Fan is steady; a spoken "javis" lifts the last half-second.
        burst = peak >= 0.016 and recent_rms >= max(0.008, prior_rms * 1.55)
        if not burst and not (vad_speech and peak >= 0.014):
            return
        if not self._stt_lock.acquire(blocking=False):
            return
        self._last_wake_scan = now
        snap = pcm[-int(SAMPLE_RATE * 1.8) :].copy()
        threading.Thread(target=self._scan_wake, args=(snap,), daemon=True).start()

    def _scan_wake(self, pcm: np.ndarray) -> None:
        text = ""
        try:
            text = self.stt.transcribe(pcm, wake=True)
        finally:
            self._stt_lock.release()
        if text:
            bus.emit({"type": "log", "message": f"ear: {text}"})
            bus.set_status(ear=text)
        woke, rest = find_wake(text)
        if not woke:
            return
        if not self._busy.acquire(blocking=False):
            return
        try:
            self._asleep = False
            self._last_active = time.time()
            self._ring = []
            self._ring_n = 0
            summon()
            bus.emit({"type": "heard", "text": text})
            if rest:
                self._handle_text(rest, already_heard=True)
            else:
                self._acknowledge()
        finally:
            self._busy.release()

    def _handle_pcm_locked(self, pcm: np.ndarray, require_wake: bool) -> None:
        if not require_wake:
            bus.set_status(message="Transcribing…")
        if not self._stt_lock.acquire(timeout=8):
            return
        try:
            text = self.stt.transcribe(pcm, wake=require_wake)
        finally:
            self._stt_lock.release()
        if text:
            bus.set_status(ear=text)
        if not text:
            if not require_wake:
                bus.emit({"type": "heard", "text": ""})
                self._set_phase(Phase.STANDBY if time.time() > self._follow_until else Phase.LISTENING)
            else:
                bus.set_status(message="Standing by. Say Javis.")
            return
        woke, rest = find_wake(text)
        if require_wake and not woke:
            return
        spoken = rest if woke else text
        if woke:
            self._asleep = False
            self._last_active = time.time()
            summon()
        if woke and not spoken:
            bus.emit({"type": "heard", "text": text})
            self._acknowledge()
            return
        bus.emit({"type": "heard", "text": text})
        self._handle_text(spoken, already_heard=True)

    def _acknowledge(self) -> None:
        chime()
        line = random.choice(ACKS)
        self._set_phase(Phase.SPEAKING, line)
        bus.emit({"type": "reply", "text": line, "done": True})
        bus.set_status(card=None, card_until=0)
        self.tts.speak(line)
        self._arm_followup()

    def _handle_text(self, text: str, already_heard: bool = False) -> None:
        text = (text or "").strip()
        if not text:
            return
        if not already_heard and not self._busy.acquire(blocking=False):
            return
        owned = not already_heard
        try:
            self._handle_text_locked(text, already_heard)
        finally:
            if owned:
                self._busy.release()

    def _maybe_scan_barge(self) -> None:
        now = time.time()
        if now - self._last_barge_scan < 0.55:
            return
        if self._ring_n < int(SAMPLE_RATE * 0.35):
            return
        if not self._stt_lock.acquire(blocking=False):
            return
        self._last_barge_scan = now
        snap = self._concat(self._ring)[-int(SAMPLE_RATE * 1.6) :].copy()
        threading.Thread(target=self._scan_barge, args=(snap,), daemon=True).start()

    def _scan_barge(self, pcm: np.ndarray) -> None:
        text = ""
        try:
            text = self.stt.transcribe(pcm, wake=True)
        finally:
            self._stt_lock.release()
        if not text:
            return
        woke, rest = find_wake(text)
        if not woke and not is_hush(text) and not is_sleep(text):
            return
        leftover = rest if woke else text
        self.hush()
        bus.emit({"type": "heard", "text": text})
        if is_sleep(text):
            self.sleep()
            return
        if leftover and not is_hush(leftover):
            threading.Thread(
                target=self._handle_text,
                args=(leftover, True),
                daemon=True,
            ).start()

    def _handle_text_locked(self, text: str, already_heard: bool = False) -> None:
        if not text:
            return
        self._cancel = False
        self._asleep = False
        self._last_active = time.time()
        summon()
        if not already_heard:
            bus.emit({"type": "heard", "text": text})
        if is_hush(text) and not is_sleep(text):
            self.hush()
            return
        if is_sleep(text):
            self.hush()
            self.sleep()
            return

        self._set_phase(Phase.THINKING, "Computing…")
        acc: list[str] = []

        def on_delta(piece: str) -> None:
            acc.append(piece)
            bus.emit({"type": "reply", "text": "".join(acc), "done": False})

        answer = self.brain.reply(text, on_delta)
        card = getattr(self.brain, "last_card", None)
        bus.emit({"type": "reply", "text": answer, "done": True})
        if self._cancel:
            self._cancel = False
            self._arm_followup()
            return
        if card:
            card = dict(card)
            spoken = self._speakable(answer)
            card["write_ms"] = int(max(2800, min(16000, len(spoken) * 75)))
            bus.emit({"type": "card", "card": card})
            bus.set_status(card=card, card_until=0)
        else:
            spoken = self._speakable(answer)
            bus.set_status(card=None, card_until=0)
        self._set_phase(Phase.SPEAKING, "Speaking.")
        self.tts.speak(spoken)
        if self._cancel:
            self._cancel = False
            self._arm_followup()
            return
        if card:
            bus.set_status(card=card, card_until=time.time() + 6.5)
        self._arm_followup()

    def _arm_followup(self) -> None:
        now = time.time()
        self._deaf_until = now + 1.8
        self._follow_until = now + FOLLOWUP_SECONDS
        self._last_active = now
        self._set_phase(Phase.LISTENING, "Your move.")

    def _check_followup_timeout(self) -> None:
        now = time.time()
        if self.phase == Phase.LISTENING and self._follow_until and now > self._follow_until:
            if not self._in_speech and not self._ptt:
                self._follow_until = 0
                self._set_phase(Phase.STANDBY, "Standing by. Say Javis.")
                dismiss()
        if (
            self.phase == Phase.STANDBY
            and not self._asleep
            and not self._in_speech
            and not self._ptt
            and now - self._last_active >= SLEEP_SECONDS
        ):
            self._asleep = True
            self._set_phase(Phase.STANDBY, "Sleeping. Say Javis.")
            dismiss()

    def _set_phase(self, phase: Phase, message: str | None = None) -> None:
        self.phase = phase
        payload = {"state": phase.value}
        if message is not None:
            payload["message"] = message
        bus.set_status(**payload)

    @staticmethod
    def _concat(chunks: list[np.ndarray]) -> np.ndarray:
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    @staticmethod
    def _speakable(text: str) -> str:
        cleaned = text.replace("**", "").replace("`", "")
        return cleaned.strip()
