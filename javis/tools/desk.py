from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote_plus

HOME = Path.home()
SEARCH_ROOTS = [
    HOME / "Desktop",
    HOME / "Documents",
    HOME / "Downloads",
    HOME / "Music",
    HOME / "Pictures",
    HOME / "Videos",
    HOME,
]
SKIP_DIR = {
    ".cache",
    ".git",
    ".local",
    ".npm",
    ".cargo",
    ".rustup",
    ".grok",
    "node_modules",
    "__pycache__",
    "miniconda3",
    ".venv",
    "Trash",
}
SKIP_FRAGMENT = ("distro-linux", "node_modules", ".git/", "miniconda3")
AUDIO_EXT = {".mp3", ".flac", ".m4a", ".ogg", ".wav", ".opus", ".aac"}
MAX_HITS = 8
MPV_TITLE = "JavisMusic"


@dataclass
class TaskResult:
    spoken: str
    kind: str
    items: list[dict] = field(default_factory=list)
    ok: bool = True


def _safe_query(raw: str) -> str:
    text = re.sub(r"[^\w\s.+'()&-]", " ", raw or "", flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()[:80]


def _skip(path: Path) -> bool:
    parts = set(path.parts)
    if parts & SKIP_DIR:
        return True
    rendered = str(path)
    return any(frag in rendered for frag in SKIP_FRAGMENT)


def find_files(query: str, audio_only: bool = False) -> TaskResult:
    needle = _safe_query(query)
    if len(needle) < 2:
        return TaskResult("What should I look for, sir?", "find", ok=False)
    hits: list[Path] = []
    roots = [p for p in SEARCH_ROOTS if p.is_dir()]
    # Prefer the obvious folders before a shallow home walk.
    for root in roots:
        if len(hits) >= MAX_HITS:
            break
        maxdepth = "2" if root == HOME else "6"
        cmd = [
            "find",
            str(root),
            "-maxdepth",
            maxdepth,
            "-iname",
            f"*{needle}*",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=6, check=False)
        except Exception:
            continue
        for line in proc.stdout.splitlines():
            path = Path(line)
            if _skip(path):
                continue
            if audio_only and path.suffix.lower() not in AUDIO_EXT:
                continue
            if path in hits:
                continue
            hits.append(path)
            if len(hits) >= MAX_HITS:
                break
    items = [{"name": p.name, "path": str(p), "dir": p.is_dir()} for p in hits]
    if not hits:
        return TaskResult(
            f"Nothing matching {needle} in your usual folders, sir.",
            "find",
            items=[],
            ok=False,
        )
    names = ", ".join(p.name for p in hits[:4])
    extra = f" and {len(hits) - 4} more" if len(hits) > 4 else ""
    return TaskResult(
        f"I found {len(hits)}. Top hits: {names}{extra}.",
        "find",
        items=items,
    )


def open_path(target: str) -> TaskResult:
    text = (target or "").strip()
    if not text:
        return TaskResult("Open what, sir?", "open", ok=False)
    path = Path(text).expanduser()
    if not path.exists():
        found = find_files(text)
        if found.items:
            path = Path(found.items[0]["path"])
        else:
            return found
    opener = shutil.which("xdg-open")
    if not opener:
        return TaskResult("I cannot find xdg-open on this machine.", "open", ok=False)
    subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    label = path.name or str(path)
    return TaskResult(f"Opening {label}, sir.", "open", items=[{"name": label, "path": str(path)}])


def open_url(url: str) -> TaskResult:
    url = (url or "").strip()
    if not url.startswith("http"):
        url = "https://" + url
    opener = shutil.which("xdg-open")
    if opener:
        subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return TaskResult("Opening that now, sir.", "open", items=[{"name": url, "path": url}])


def _audio_hits(query: str) -> list[Path]:
    if query:
        found = find_files(query, audio_only=True)
        return [Path(i["path"]) for i in found.items]
    pool: list[Path] = []
    for folder in (HOME / "Music", HOME / "Downloads"):
        if not folder.is_dir():
            continue
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix.lower() in AUDIO_EXT and not _skip(path):
                pool.append(path)
            if len(pool) >= 20:
                break
    return pool


def _mpv_play(path: Path) -> None:
    mpv = shutil.which("mpv")
    if not mpv:
        raise RuntimeError("mpv missing")
    subprocess.Popen(
        [
            mpv,
            "--no-video",
            "--force-window=no",
            f"--title={MPV_TITLE}",
            "--really-quiet",
            str(path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _playerctl(*args: str) -> bool:
    bin_name = shutil.which("playerctl")
    if not bin_name:
        return False
    try:
        subprocess.run([bin_name, *args], check=False, timeout=3, capture_output=True)
        return True
    except Exception:
        return False


def play_music(query: str = "") -> TaskResult:
    needle = _safe_query(query)
    hits = _audio_hits(needle)
    if hits:
        choice = hits[0]
        try:
            _mpv_play(choice)
        except Exception:
            return open_path(str(choice))
        more = f" I have {len(hits)} matches." if len(hits) > 1 else ""
        return TaskResult(
            f"Playing {choice.stem}, sir.{more}",
            "music",
            items=[{"name": p.name, "path": str(p)} for p in hits[:6]],
        )
    # No library — hand the request to YouTube Music.
    url = "https://music.youtube.com/"
    if needle:
        url = "https://music.youtube.com/search?q=" + quote_plus(needle)
    open_url(url)
    if needle:
        return TaskResult(
            f"No local library match. I opened YouTube Music for {needle}, sir.",
            "music",
        )
    return TaskResult("Your Music folder is empty, sir. I opened YouTube Music.", "music")


def pause_music() -> TaskResult:
    if _playerctl("pause"):
        return TaskResult("Paused, sir.", "music")
    return TaskResult("Nothing is playing that I can pause.", "music", ok=False)


def resume_music() -> TaskResult:
    if _playerctl("play"):
        return TaskResult("Resuming, sir.", "music")
    return play_music("")


def next_track() -> TaskResult:
    if _playerctl("next"):
        return TaskResult("Skipping forward, sir.", "music")
    return TaskResult("No playlist to skip in.", "music", ok=False)


def prev_track() -> TaskResult:
    if _playerctl("previous"):
        return TaskResult("Going back, sir.", "music")
    return TaskResult("No previous track, sir.", "music", ok=False)


def stop_music() -> TaskResult:
    _playerctl("stop")
    subprocess.run(["pkill", "-f", f"title={MPV_TITLE}"], check=False, capture_output=True)
    return TaskResult("Music stopped, sir.", "music")
