from __future__ import annotations

import numpy as np


class SpeechGate:
    """Adaptive floor + Talk ZCR. A PC fan is steady energy; speech is bursty."""

    FRAME = 800  # 50 ms @ 16 kHz
    ZC_LO = 0.012
    ZC_HI = 0.38
    OPEN_FRAMES = 3
    CLOSE_FRAMES = 10

    def __init__(self) -> None:
        self._carry = np.zeros(0, dtype=np.float32)
        self._voiced_run = 0
        self._quiet_run = 0
        self._speech = False
        self._floor = None
        self._floor_buf: list[float] = []

    def update(self, block: np.ndarray) -> tuple[float, bool]:
        if block.size:
            self._carry = np.concatenate([self._carry, block]) if self._carry.size else block.copy()
        last_rms = 0.0
        while self._carry.size >= self.FRAME:
            frame = self._carry[: self.FRAME]
            self._carry = self._carry[self.FRAME :]
            last_rms, voiced = self._frame(frame)
            if voiced:
                self._voiced_run += 1
                self._quiet_run = 0
                if self._voiced_run >= self.OPEN_FRAMES:
                    self._speech = True
            else:
                self._quiet_run += 1
                if self._quiet_run >= 2:
                    self._voiced_run = 0
                if self._quiet_run >= self.CLOSE_FRAMES:
                    self._speech = False
                self._learn(last_rms)
        return last_rms, self._speech

    def _learn(self, rms: float) -> None:
        if rms <= 0:
            return
        if self._floor is None:
            self._floor_buf.append(rms)
            if len(self._floor_buf) >= 16:
                self._floor = float(np.median(self._floor_buf))
            return
        self._floor = 0.97 * self._floor + 0.03 * min(rms, self._floor * 1.4)

    def _frame(self, frame: np.ndarray) -> tuple[float, bool]:
        rms = float(np.sqrt(np.mean(np.square(frame), dtype=np.float64)))
        signs = frame >= 0
        zc = float(np.count_nonzero(signs[1:] != signs[:-1])) / max(len(frame), 1)
        floor = self._floor if self._floor is not None else 0.008
        # Speech must beat the learned room/fan floor by a real margin.
        above = rms >= max(floor * 1.8, floor + 0.006) and rms >= 0.008
        speechy = self.ZC_LO <= zc <= self.ZC_HI
        return rms, above and speechy
