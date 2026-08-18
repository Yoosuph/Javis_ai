from __future__ import annotations

from javis.tools.desk import TaskResult

_last: TaskResult | None = None


def remember(result: TaskResult | None) -> None:
    global _last
    if result is None:
        return
    _last = result


def last() -> TaskResult | None:
    return _last


def clear() -> None:
    global _last
    _last = None
