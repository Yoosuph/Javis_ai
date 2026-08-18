from __future__ import annotations

import re
import shutil
import subprocess
from datetime import datetime
from platform import node


def _mem_cpu() -> tuple[str, str]:
    try:
        import psutil

        vm = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.15)
        return f"{cpu:.0f} percent", f"{vm.percent:.0f} percent"
    except Exception:
        try:
            load = open("/proc/loadavg", encoding="utf-8").read().split()[0]
            mem = open("/proc/meminfo", encoding="utf-8").read()
            nums: dict[str, int] = {}
            for line in mem.splitlines()[:5]:
                parts = line.replace(":", "").split()
                if len(parts) >= 2 and parts[1].isdigit():
                    nums[parts[0]] = int(parts[1])
            used = 100.0 * (
                1 - nums.get("MemAvailable", 0) / max(nums.get("MemTotal", 1), 1)
            )
            return f"load {load}", f"{used:.0f} percent"
        except Exception:
            return "unknown", "unknown"


def think(text: str, user_name: str = "sir") -> str:
    t = (text or "").strip()
    low = t.lower()

    if re.search(r"\b(who are you|your name|what are you)\b", low):
        return (
            f"Javis. Local ears, local voice, and a holographic pane on this desk. "
            f"Sign in with Grok on this machine — the same X account you already use — "
            f"and I can think properly, {user_name}."
        )

    if re.search(r"\b(hello|hi|hey|good morning|good evening|good afternoon)\b", low):
        hour = datetime.now().hour
        if hour < 12:
            greet = "Good morning"
        elif hour < 18:
            greet = "Good afternoon"
        else:
            greet = "Good evening"
        return f"{greet}, {user_name}. I'm here."

    if re.search(r"\b(how are you|status|how are we)\b", low):
        cpu, mem = _mem_cpu()
        return f"Systems are up. Processor {cpu}, memory {mem}. Awaiting a useful order."

    if re.search(r"\b(time|what time|the time)\b", low):
        return f"It's {datetime.now().strftime('%-I:%M %p')}."

    if re.search(r"\b(date|what day|today)\b", low):
        return f"Today is {datetime.now().strftime('%A, %-d %B')}."

    if re.search(r"\b(thank|thanks)\b", low):
        return "Of course."

    opened = _maybe_open(low)
    if opened:
        return opened

    if re.search(r"\b(help|what can you do)\b", low):
        return (
            "Say Javis, then I can find files, launch apps, manage windows, "
            "change volume or brightness, screenshot, lock, play music, or report the desk. "
            "I keep a private memory of what is worth keeping. "
            "Sign in with Grok and I will decide when the canvas is worth using."
        )

    return (
        "I heard you, but I'm on local faculties only — enough for time, status, and opening things. "
        "Open Faculties and use your Grok CLI login, or add another model API."
    )


def _maybe_open(low: str) -> str | None:
    mapping = {
        r"\b(youtube)\b": "https://www.youtube.com",
        r"\b(github)\b": "https://github.com",
        r"\b(gmail|email)\b": "https://mail.google.com",
        r"\b(google)\b": "https://www.google.com",
    }
    url = None
    for pat, target in mapping.items():
        if re.search(pat, low) and re.search(r"\b(open|launch|go to|pull up)\b", low):
            url = target
            break
    m = re.search(r"\b(?:open|launch)\s+(https?://\S+)", low)
    if m:
        url = m.group(1)
    if not url:
        return None
    opener = shutil.which("xdg-open")
    if opener:
        subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opening that now on {node() or 'this machine'}."
    return f"I would open {url}, but I can't find xdg-open."
