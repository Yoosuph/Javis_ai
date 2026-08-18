from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from platform import node

from javis.tools.desk import TaskResult

HOME = Path.home()
SCREEN_DIR = HOME / "Pictures" / "Screenshots"
APP_DIRS = [
    Path("/usr/share/applications"),
    HOME / ".local/share/applications",
]
APP_ALIAS = {
    "browser": ("firefox", "chromium", "google-chrome", "chrome", "brave"),
    "chrome": ("google-chrome", "chromium", "chrome"),
    "terminal": ("kitty", "alacritty", "foot", "wezterm", "gnome-terminal"),
    "files": ("thunar", "nautilus", "dolphin", "nemo", "pcmanfm"),
    "editor": ("code", "codium", "zed", "nvim", "gedit"),
    "vscode": ("code", "codium"),
    "code": ("code", "codium"),
    "music": ("spotify", "rhythmbox", "clementine"),
}
_APP_CACHE: list[dict] | None = None


def _run(cmd: list[str], timeout: float = 4.0) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except Exception:
        return None


def _hypr_j(args: list[str]):
    proc = _run(["hyprctl", *args], timeout=3)
    if not proc or not proc.stdout:
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def _pct(raw: str) -> int | None:
    text = (raw or "").strip().lower().replace("percent", "").replace("%", "")
    text = re.sub(r"[^0-9.]", "", text)
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if value <= 1.5:
        value *= 100
    return max(0, min(100, int(round(value))))


def volume_now() -> tuple[int, bool]:
    proc = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if not proc:
        return 0, False
    muted = "MUTED" in (proc.stdout or "").upper()
    match = re.search(r"([0-9.]+)", proc.stdout or "")
    level = int(round(float(match.group(1)) * 100)) if match else 0
    return max(0, min(150, level)), muted


def volume_set(arg: str = "") -> TaskResult:
    level = _pct(arg)
    if level is None:
        return TaskResult("What volume, sir?", "volume", ok=False)
    proc = _run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{level}%"])
    if not proc:
        return TaskResult("I cannot reach the volume control.", "volume", ok=False)
    return TaskResult(f"Volume at {level} percent, sir.", "volume")


def volume_up(_: str = "") -> TaskResult:
    _run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "6%+"])
    level, _muted = volume_now()
    return TaskResult(f"Volume up, {level} percent.", "volume")


def volume_down(_: str = "") -> TaskResult:
    _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "6%-"])
    level, _muted = volume_now()
    return TaskResult(f"Volume down, {level} percent.", "volume")


def mute(_: str = "") -> TaskResult:
    _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"])
    return TaskResult("Muted, sir.", "volume")


def unmute(_: str = "") -> TaskResult:
    _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
    return TaskResult("Unmuted, sir.", "volume")


def brightness_now() -> int:
    proc = _run(["brightnessctl", "-m"])
    if not proc or not proc.stdout:
        return -1
    parts = proc.stdout.strip().split(",")
    for part in parts:
        if part.endswith("%"):
            try:
                return int(part[:-1])
            except ValueError:
                pass
    return -1


def brightness_set(arg: str = "") -> TaskResult:
    level = _pct(arg)
    if level is None:
        return TaskResult("How bright, sir?", "bright", ok=False)
    proc = _run(["brightnessctl", "set", f"{level}%"])
    if not proc:
        return TaskResult("No brightness control on this display.", "bright", ok=False)
    return TaskResult(f"Brightness at {level} percent.", "bright")


def brightness_up(_: str = "") -> TaskResult:
    _run(["brightnessctl", "set", "+8%"])
    level = brightness_now()
    spoken = f"Brighter, {level} percent." if level >= 0 else "Brighter, sir."
    return TaskResult(spoken, "bright")


def brightness_down(_: str = "") -> TaskResult:
    _run(["brightnessctl", "set", "8%-"])
    level = brightness_now()
    spoken = f"Dimmer, {level} percent." if level >= 0 else "Dimmer, sir."
    return TaskResult(spoken, "bright")


def screenshot(_: str = "") -> TaskResult:
    SCREEN_DIR.mkdir(parents=True, exist_ok=True)
    path = SCREEN_DIR / datetime.now().strftime("javis-%Y%m%d-%H%M%S.png")
    grim = shutil.which("grim")
    if not grim:
        return TaskResult("I have no screenshot tool, sir.", "shot", ok=False)
    proc = _run([grim, str(path)], timeout=6)
    if not path.is_file():
        err = (proc.stderr or "").strip() if proc else ""
        return TaskResult(err or "The capture failed.", "shot", ok=False)
    notify("Captured", path.name)
    return TaskResult(
        f"Screenshot saved as {path.name}.",
        "shot",
        items=[{"name": path.name, "path": str(path)}],
    )


def lock_screen(_: str = "") -> TaskResult:
    for cmd in (["hyprlock"], ["loginctl", "lock-session"]):
        if shutil.which(cmd[0]):
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return TaskResult("Locking the session, sir.", "lock")
    return TaskResult("I cannot find a lock screen.", "lock", ok=False)


def notify(title: str, body: str = "") -> TaskResult:
    title = (title or "Javis").strip() or "Javis"
    body = (body or "").strip()
    if shutil.which("notify-send"):
        _run(["notify-send", "-a", "Javis", title, body])
    return TaskResult("Noted, sir.", "notify")


def clipboard_read(_: str = "") -> TaskResult:
    proc = _run(["wl-paste", "-n"])
    if not proc:
        return TaskResult("No clipboard tool, sir.", "clip", ok=False)
    text = (proc.stdout or "").strip()
    if not text:
        return TaskResult("The clipboard is empty.", "clip", ok=False)
    preview = text.replace("\n", " ")
    if len(preview) > 160:
        preview = preview[:157] + "…"
    return TaskResult(
        f"Clipboard: {preview}",
        "clip",
        items=[{"name": "clipboard", "path": text[:4000]}],
    )


def clipboard_write(text: str) -> TaskResult:
    text = (text or "").strip()
    if not text:
        return TaskResult("Copy what, sir?", "clip", ok=False)
    bin_name = shutil.which("wl-copy")
    if not bin_name:
        return TaskResult("No clipboard tool, sir.", "clip", ok=False)
    try:
        subprocess.run([bin_name], input=text, text=True, timeout=3, check=False)
    except Exception:
        return TaskResult("I could not write the clipboard.", "clip", ok=False)
    return TaskResult("Copied, sir.", "clip")


def list_folder(target: str = "") -> TaskResult:
    raw = (target or "").strip() or "Downloads"
    aliases = {
        "downloads": HOME / "Downloads",
        "desktop": HOME / "Desktop",
        "documents": HOME / "Documents",
        "pictures": HOME / "Pictures",
        "music": HOME / "Music",
        "videos": HOME / "Videos",
        "home": HOME,
    }
    path = aliases.get(raw.lower())
    if path is None:
        cand = Path(raw).expanduser()
        path = cand if cand.exists() else aliases.get(raw.lower().rstrip("s"), HOME / raw)
    if not path or not path.is_dir():
        return TaskResult(f"I cannot see a folder called {raw}.", "folder", ok=False)
    entries = []
    try:
        kids = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError:
        return TaskResult("That folder is not readable.", "folder", ok=False)
    for kid in kids:
        if kid.name.startswith("."):
            continue
        entries.append({"name": kid.name + ("/" if kid.is_dir() else ""), "path": str(kid), "dir": kid.is_dir()})
        if len(entries) >= 12:
            break
    if not entries:
        return TaskResult(f"{path.name} is empty, sir.", "folder", items=[])
    names = ", ".join(e["name"] for e in entries[:4])
    return TaskResult(f"{path.name} has {len(entries)} I can see. {names}.", "folder", items=entries)


def machine_status(_: str = "") -> TaskResult:
    cpu, mem = _cpu_mem()
    disk = _disk()
    bat = _battery()
    vol, muted = volume_now()
    bri = brightness_now()
    net = network_now()
    bits = [
        f"processor {cpu}",
        f"memory {mem}",
        f"disk {disk}",
        f"volume {vol} percent" + (" muted" if muted else ""),
    ]
    if bri >= 0:
        bits.append(f"brightness {bri} percent")
    if bat:
        bits.append(f"battery {bat}")
    if net:
        bits.append(net)
    items = [{"name": b, "path": b} for b in bits]
    return TaskResult("Desk report: " + "; ".join(bits) + ".", "status", items=items)


def network_status(_: str = "") -> TaskResult:
    text = network_now() or "No network tool."
    return TaskResult(text, "net", items=[{"name": text, "path": text}])


def network_now() -> str:
    proc = _run(["nmcli", "-t", "-f", "STATE,CONNECTIVITY", "general"])
    if not proc or not proc.stdout:
        return ""
    line = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    state, _, conn = line.partition(":")
    active = _run(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active"])
    names = []
    if active and active.stdout:
        for row in active.stdout.splitlines()[:3]:
            names.append(row.split(":")[0])
    label = ", ".join(names) if names else state or "unknown"
    return f"network {label}, {conn or state or 'unknown'}"


def list_windows(_: str = "") -> TaskResult:
    clients = _clients()
    if not clients:
        return TaskResult("I cannot see any windows, sir.", "windows", ok=False)
    items = []
    for win in clients[:16]:
        title = (win.get("title") or win.get("class") or "window").strip()
        items.append(
            {
                "name": title[:80],
                "path": win.get("class") or "",
                "address": win.get("address") or "",
                "workspace": str(((win.get("workspace") or {}) if isinstance(win.get("workspace"), dict) else {}).get("id") or ""),
            }
        )
    names = ", ".join(i["name"][:28] for i in items[:4])
    extra = f" and {len(items) - 4} more" if len(items) > 4 else ""
    return TaskResult(f"{len(items)} windows. {names}{extra}.", "windows", items=items)


def focus_window(query: str) -> TaskResult:
    win = _match_window(query)
    if not win:
        return TaskResult("I cannot see that window.", "windows", ok=False)
    addr = win.get("address") or ""
    if addr:
        _run(["hyprctl", "dispatch", "focuswindow", f"address:{addr}"])
    else:
        _run(["hyprctl", "dispatch", "focuswindow", f"class:{win.get('class')}"])
    label = (win.get("title") or win.get("class") or "it").strip()
    return TaskResult(f"Focusing {label[:60]}.", "windows")


def close_window(query: str) -> TaskResult:
    win = _match_window(query) if (query or "").strip() else _active_window()
    if not win:
        return TaskResult("Which window should I close, sir?", "windows", ok=False)
    addr = win.get("address") or ""
    if not addr:
        return TaskResult("I cannot address that window.", "windows", ok=False)
    _run(["hyprctl", "dispatch", "closewindow", f"address:{addr}"])
    label = (win.get("title") or win.get("class") or "it").strip()
    return TaskResult(f"Closing {label[:60]}.", "windows")


def workspace(arg: str) -> TaskResult:
    text = (arg or "").strip().lower()
    if text in {"next", "+", "right"}:
        return next_workspace()
    if text in {"prev", "previous", "-", "left"}:
        return prev_workspace()
    match = re.search(r"(\d+)", text)
    if not match:
        return TaskResult("Which workspace, sir?", "ws", ok=False)
    num = match.group(1)
    _run(["hyprctl", "dispatch", "workspace", num])
    return TaskResult(f"Workspace {num}, sir.", "ws")


def next_workspace(_: str = "") -> TaskResult:
    _run(["hyprctl", "dispatch", "workspace", "e+1"])
    return TaskResult("Next workspace.", "ws")


def prev_workspace(_: str = "") -> TaskResult:
    _run(["hyprctl", "dispatch", "workspace", "e-1"])
    return TaskResult("Previous workspace.", "ws")


def launch_app(query: str) -> TaskResult:
    app = match_app(query)
    if app:
        launcher = shutil.which("gtk-launch")
        if launcher and app.get("id"):
            subprocess.Popen(
                [launcher, app["id"]],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        elif app.get("exec"):
            _run(["hyprctl", "dispatch", "exec", app["exec"]])
        else:
            return TaskResult(f"I found {app.get('name')}, but cannot launch it.", "launch", ok=False)
        return TaskResult(f"Launching {app.get('name') or query}, sir.", "launch", items=[app])
    binary = shutil.which((query or "").strip().split()[0]) if query else None
    if binary:
        subprocess.Popen([binary], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return TaskResult(f"Launching {Path(binary).name}, sir.", "launch")
    return TaskResult(f"I cannot find an application called {query}.", "launch", ok=False)


def match_app(query: str) -> dict | None:
    needle = re.sub(r"[^a-z0-9]+", " ", (query or "").lower()).strip()
    if not needle:
        return None
    apps = _apps()
    by_id = {str(app.get("id") or "").lower(): app for app in apps}
    wanted = list(APP_ALIAS.get(needle, ())) + [
        needle.replace(" ", "-"),
        needle.replace(" ", ""),
        needle,
    ]
    for key in wanted:
        if key in by_id:
            return by_id[key]
    for app in apps:
        if (app.get("name") or "").lower() == needle:
            return app
    scored: list[tuple[int, dict]] = []
    for app in apps:
        blob = " ".join(
            [
                str(app.get("id") or ""),
                str(app.get("name") or ""),
                str(app.get("exec") or ""),
                str(app.get("wm") or ""),
            ]
        ).lower()
        score = 0
        for key in wanted:
            if not key:
                continue
            if key == (app.get("id") or "").lower():
                score += 6
            elif key in blob:
                score += 2
            if key == (app.get("name") or "").lower():
                score += 5
        if score:
            scored.append((score, app))
    if not scored:
        return None
    scored.sort(key=lambda pair: (-pair[0], pair[1].get("name") or ""))
    return scored[0][1]


def _apps() -> list[dict]:
    global _APP_CACHE
    if _APP_CACHE is not None:
        return _APP_CACHE
    found: list[dict] = []
    seen: set[str] = set()
    for folder in APP_DIRS:
        if not folder.is_dir():
            continue
        for path in folder.glob("*.desktop"):
            if path.stem in seen or path.name.startswith("wine-extension"):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "NoDisplay=true" in text or "Hidden=true" in text:
                continue
            meta = {"id": path.stem, "name": "", "exec": "", "wm": "", "path": str(path)}
            for line in text.splitlines():
                if line.startswith("Name=") and not meta["name"]:
                    meta["name"] = line.split("=", 1)[1].strip()
                elif line.startswith("Exec=") and not meta["exec"]:
                    cmd = line.split("=", 1)[1].strip()
                    cmd = re.sub(r"\s+%[a-zA-Z]", "", cmd).strip()
                    meta["exec"] = cmd
                elif line.startswith("StartupWMClass="):
                    meta["wm"] = line.split("=", 1)[1].strip()
            if meta["name"] or meta["exec"]:
                seen.add(path.stem)
                found.append(meta)
    _APP_CACHE = found
    return found


def _clients() -> list[dict]:
    raw = _hypr_j(["clients", "-j"]) or []
    if not isinstance(raw, list):
        return []
    out = []
    for win in raw:
        if not isinstance(win, dict):
            continue
        if win.get("mapped") is False:
            continue
        out.append(win)
    return out


def _active_window() -> dict | None:
    win = _hypr_j(["activewindow", "-j"])
    return win if isinstance(win, dict) and win.get("address") else None


def _match_window(query: str) -> dict | None:
    needle = re.sub(r"[^a-z0-9]+", " ", (query or "").lower()).strip()
    if not needle:
        return _active_window()
    if needle in {"this", "that", "it", "the window", "window"}:
        return _active_window()
    best = None
    best_score = 0
    for win in _clients():
        klass = str(win.get("class") or "").lower()
        title = str(win.get("title") or "").lower()
        score = 0
        if needle == klass or needle in klass:
            score += 6
        if needle in title:
            score += 3
        if score > best_score:
            best, best_score = win, score
    return best


def _cpu_mem() -> tuple[str, str]:
    try:
        import psutil

        vm = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.12)
        return f"{cpu:.0f} percent", f"{vm.percent:.0f} percent"
    except Exception:
        try:
            load = open("/proc/loadavg", encoding="utf-8").read().split()[0]
            info = open("/proc/meminfo", encoding="utf-8").read()
            nums: dict[str, int] = {}
            for line in info.splitlines()[:6]:
                parts = line.replace(":", "").split()
                if len(parts) >= 2 and parts[1].isdigit():
                    nums[parts[0]] = int(parts[1])
            used = 100.0 * (1 - nums.get("MemAvailable", 0) / max(nums.get("MemTotal", 1), 1))
            return f"load {load}", f"{used:.0f} percent"
        except Exception:
            return "unknown", "unknown"


def _disk() -> str:
    try:
        usage = shutil.disk_usage(str(HOME))
        pct = 100.0 * usage.used / max(usage.total, 1)
        return f"{pct:.0f} percent"
    except Exception:
        return "unknown"


def _battery() -> str:
    root = Path("/sys/class/power_supply")
    if not root.is_dir():
        return ""
    for bat in sorted(root.glob("BAT*")):
        cap = bat / "capacity"
        st = bat / "status"
        try:
            pct = cap.read_text(encoding="utf-8").strip()
            status = st.read_text(encoding="utf-8").strip().lower() if st.is_file() else ""
            return f"{pct} percent {status}".strip()
        except OSError:
            continue
    return ""


def focused_label() -> str:
    win = _active_window()
    if not win:
        return "none"
    klass = win.get("class") or "?"
    title = (win.get("title") or "")[:70]
    return f"{klass} — {title}" if title else str(klass)


def workspace_now() -> str:
    mon = _hypr_j(["activeworkspace", "-j"])
    if isinstance(mon, dict):
        return str(mon.get("id") or mon.get("name") or "?")
    return "?"
