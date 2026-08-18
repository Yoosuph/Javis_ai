from __future__ import annotations

from datetime import datetime
from platform import node

from javis.tools import ops, session


def machine_briefing() -> str:
    vol, muted = ops.volume_now()
    bri = ops.brightness_now()
    lines = [
        f"Time: {datetime.now().strftime('%A, %-d %B %Y, %-I:%M %p')}",
        f"Host: {node() or 'this machine'}",
        f"Volume: {vol} percent" + (" (muted)" if muted else ""),
        f"Brightness: {bri} percent" if bri >= 0 else "Brightness: unknown",
        f"Workspace: {ops.workspace_now()}",
        f"Focused: {ops.focused_label()}",
        f"Network: {ops.network_now() or 'unknown'}",
    ]
    windows = ops.list_windows().items
    if windows:
        lines.append("Open windows:")
        for win in windows[:10]:
            ws = win.get("workspace") or ""
            klass = win.get("path") or ""
            lines.append(f"  - [{ws}] {klass}: {win.get('name')}")
    last = session.last()
    if last and last.items:
        lines.append(f"Last {last.kind} results (they may say first/second/that one):")
        for i, item in enumerate(last.items[:8], 1):
            extra = item.get("path") or ""
            lines.append(f"  {i}. {item.get('name')} {extra}".rstrip())
    return "\n".join(lines)
