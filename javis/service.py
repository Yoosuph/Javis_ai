from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from javis.config import HOST, PORT, ROOT

PID_FILE = Path("/tmp/javis-service.pid")
LOG_FILE = Path("/tmp/javis-service.log")
ORB_PID = Path("/tmp/javis-orb-host.pid")


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def running_pid() -> int | None:
    if PID_FILE.is_file():
        try:
            pid = int(PID_FILE.read_text().strip())
        except ValueError:
            pid = None
        if pid and _pid_alive(pid):
            return pid
        PID_FILE.unlink(missing_ok=True)
    for pid_s in os.listdir("/proc"):
        if not pid_s.isdigit():
            continue
        try:
            cmd = open(f"/proc/{pid_s}/cmdline", "rb").read().replace(b"\x00", b" ").decode()
        except OSError:
            continue
        if " -m javis " in cmd and "--port" in cmd and str(PORT) in cmd:
            if "--start" in cmd or "--stop" in cmd:
                continue
            return int(pid_s)
    return None


def _port_up() -> bool:
    sock = socket.socket()
    sock.settimeout(0.25)
    try:
        sock.connect((HOST, PORT))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def status() -> int:
    pid = running_pid()
    if pid and _port_up():
        print(f"javis: running (pid {pid})  http://{HOST}:{PORT}")
        return 0
    if pid:
        print(f"javis: process {pid} is up but the port is quiet")
        return 1
    print("javis: stopped")
    return 1


def hush() -> int:
    """Cut current speech. Leaves the service running if it is up."""
    url = f"http://{HOST}:{PORT}/api/hush"
    try:
        req = urllib.request.Request(url, method="POST", data=b"")
        with urllib.request.urlopen(req, timeout=1.2) as resp:
            resp.read()
        print("javis: hushed")
        return 0
    except (urllib.error.URLError, TimeoutError, OSError):
        pass
    from javis.audio.players import kill_stray_players

    n = kill_stray_players()
    print("javis: cut leftover speech" if n else "javis: nothing speaking")
    return 0


def stop() -> int:
    pid = running_pid()
    if pid:
        try:
            os.killpg(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        for _ in range(20):
            if not _pid_alive(pid):
                break
            time.sleep(0.1)
        if _pid_alive(pid):
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
    from javis.audio.players import kill_stray_players

    kill_stray_players()
    if ORB_PID.is_file():
        try:
            opid = int(ORB_PID.read_text().strip())
            if _pid_alive(opid):
                os.kill(opid, signal.SIGTERM)
        except (ValueError, OSError):
            pass
        ORB_PID.unlink(missing_ok=True)
    for pid_s in os.listdir("/proc"):
        if not pid_s.isdigit():
            continue
        try:
            comm = open(f"/proc/{pid_s}/comm").read().strip()
            cmd = open(f"/proc/{pid_s}/cmdline", "rb").read().replace(b"\x00", b" ").decode()
        except OSError:
            continue
        if comm.startswith("python") and "overlay_host.py" in cmd:
            try:
                os.kill(int(pid_s), signal.SIGTERM)
            except OSError:
                pass
    PID_FILE.unlink(missing_ok=True)
    print("javis: stopped")
    return 0


def start(host: str = HOST, port: int = PORT) -> int:
    pid = running_pid()
    if pid and _port_up():
        print(f"javis: already running (pid {pid})")
        return 0
    if pid:
        stop()

    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    log = open(LOG_FILE, "ab", buffering=0)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "javis",
            "--no-browser",
            "--host",
            host,
            "--port",
            str(port),
        ],
        cwd=str(ROOT),
        env=env,
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
    PID_FILE.write_text(str(proc.pid))
    url = f"http://{host}:{port}/api/health"
    for _ in range(40):
        time.sleep(0.25)
        if proc.poll() is not None:
            print(f"javis: failed to start — see {LOG_FILE}")
            PID_FILE.unlink(missing_ok=True)
            return 1
        try:
            with urllib.request.urlopen(url, timeout=0.4) as resp:
                if resp.status == 200:
                    print(f"javis: started (pid {proc.pid})")
                    print(f"        say javis   ·   {url.replace('/api/health', '')}")
                    return 0
        except (urllib.error.URLError, TimeoutError, OSError):
            continue
    print(f"javis: started but health is slow — see {LOG_FILE}")
    return 0
