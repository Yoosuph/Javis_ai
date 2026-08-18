from __future__ import annotations

import urllib.request
from pathlib import Path

from javis.voices import PIPER_CATALOG, piper_paths


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "javis/0.1"})
    with urllib.request.urlopen(req, timeout=180) as src, tmp.open("wb") as out:
        while True:
            chunk = src.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)


def ensure_piper_voice(name: str = "en_GB-alan-medium") -> Path:
    spec = PIPER_CATALOG.get(name)
    if spec is None:
        name = "en_GB-alan-medium"
        spec = PIPER_CATALOG[name]
    onnx, meta = piper_paths(name)
    if not onnx.is_file():
        _download(spec["onnx"], onnx)
    if not meta.is_file():
        _download(spec["json"], meta)
    return onnx
