from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from javis.config import HOST, PORT
from javis.events import bus

CLASS = "JavisOrb"
HUD_URL = f"http://{HOST}:{PORT}/overlay"
HOST_PY = Path(__file__).with_name("overlay_host.py")
PID_FILE = Path("/tmp/javis-orb-host.pid")

_host: subprocess.Popen | None = None


def _hypr(args: list[str]) -> str:
    try:
        return subprocess.check_output(["hyprctl", *args], text=True, timeout=4)
    except Exception:
        return ""


def _hypr_j(args: list[str]):
    raw = _hypr(args)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _chrome_orb() -> dict | None:
    clients = _hypr_j(["clients", "-j"]) or []
    for win in clients:
        klass = f"{win.get('class') or ''} {win.get('initialClass') or ''}"
        title = f"{win.get('title') or ''} {win.get('initialTitle') or ''}"
        if (
            CLASS in klass
            or "Javis Orb" in title
            or "overlay-Default" in klass
            or "_/overlay" in title
        ):
            return win
    return None


def _close_chrome_orbs() -> None:
    seen: set[str] = set()
    for _ in range(4):
        win = _chrome_orb()
        if not win:
            break
        addr = str(win.get("address") or "")
        if not addr or addr in seen:
            break
        seen.add(addr)
        _hypr(["dispatch", "closewindow", f"address:{addr}"])
        time.sleep(0.1)
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            comm = open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace").read().strip()
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if comm != "chromium":
            continue
        if "javis-orb" in cmd and "profile" in cmd:
            subprocess.run(["kill", pid], check=False)


def _host_alive() -> bool:
    if _host is not None and _host.poll() is None:
        return True
    if PID_FILE.is_file():
        try:
            pid = int(PID_FILE.read_text().strip())
        except ValueError:
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            PID_FILE.unlink(missing_ok=True)
    return False


def _spawn_host(show: bool) -> None:
    global _host
    if not HOST_PY.is_file() or not Path("/usr/bin/python3").is_file():
        return
    env = os.environ.copy()
    env.setdefault("DISPLAY", ":0")
    cmd = ["/usr/bin/python3", str(HOST_PY), HUD_URL]
    if show:
        cmd.append("--show")
    _host = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=env,
    )
    PID_FILE.write_text(str(_host.pid))


def _ensure_host(show: bool = False) -> None:
    if _host_alive():
        return
    _close_chrome_orbs()
    _spawn_host(show)
    time.sleep(0.35)
    if not _host_alive():
        _spawn_chromium_fallback()


def stop_host() -> None:
    global _host
    pid = _host.pid if _host is not None and _host.poll() is None else None
    if pid is None and PID_FILE.is_file():
        try:
            pid = int(PID_FILE.read_text().strip())
        except ValueError:
            pid = None
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    _host = None
    PID_FILE.unlink(missing_ok=True)
    _close_chrome_orbs()


def summon() -> None:
    bus.set_status(summoned=True)
    _ensure_host(show=False)


def dismiss() -> None:
    bus.set_status(summoned=False)
    # The host hides itself when summoned is false.


def _spawn_chromium_fallback() -> None:
    chrome = shutil.which("chromium") or shutil.which("google-chrome-stable")
    if not chrome:
        return
    cmd = (
        f"{chrome} --ozone-platform=x11 --enable-transparent-visuals "
        f"--default-background-color=00000000 --app={HUD_URL} "
        f"--class={CLASS} --name={CLASS} --hide-scrollbars "
        f"--disable-features=Translate --user-data-dir=/tmp/javis-orb-profile"
    )
    _hypr(
        [
            "dispatch",
            "exec",
            f"[float; pin; noborder; noshadow; rounding 0; size 560 640; center] {cmd}",
        ]
    )
    for sel in (
        "match:initial_title 127.0.0.1_/overlay",
        "match:title Javis Orb",
        "match:class JavisOrb",
    ):
        for effect in (
            "float on",
            "pin on",
            "center on",
            "size 560 640",
            "border_size 0",
            "rounding 0",
            "no_shadow on",
            "decorate off",
        ):
            _hypr(["keyword", "windowrule", f"{sel}, {effect}"])
