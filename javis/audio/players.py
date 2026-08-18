from __future__ import annotations

import os
import signal

PLAYER_MARK = "javis-say-"


def kill_stray_players() -> int:
    """Stop leftover ffplay/pw-play/paplay that outlive the Javis process."""
    killed = 0
    my_pid = os.getpid()
    for pid_s in os.listdir("/proc"):
        if not pid_s.isdigit():
            continue
        pid = int(pid_s)
        if pid == my_pid:
            continue
        try:
            comm = open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace").read().strip()
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if comm not in {"ffplay", "pw-play", "paplay", "aplay"}:
            continue
        if PLAYER_MARK not in cmd and "javis" not in cmd.lower():
            continue
        try:
            os.kill(pid, signal.SIGKILL)
            killed += 1
        except OSError:
            pass
    return killed
