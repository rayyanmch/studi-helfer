"""Graph-Ansicht auf dem iPad: wie desktop/lib/graph.js (window.studi.graph), Text liest textindex.py im App-Prozess.

Erstmals gebaut wird der Index, wenn jemand sucht oder den Graph öffnet (build); die Oberfläche fragt den Zwischenstand mit
progress ab (keine Ereignisse über die Brücke). Danach liest jeder Bau nur neue/geänderte PDFs.
"""

from __future__ import annotations

import threading
from typing import Any

from ..textindex import INDEX, TOPICS, refresh
from .store import read_json

_lock = threading.Lock()
_progress: dict[str, int] | None = None


def topics() -> dict[str, Any]:
    data = read_json(TOPICS, None) or {}
    return {"built": data.get("built"), "files": data.get("files") or {}}


def index() -> dict[str, Any]:
    data = read_json(INDEX, None) or {}
    files = {p: e["t"] for p, e in (data.get("files") or {}).items() if isinstance(e, dict) and e.get("t")}
    return {"built": data.get("built"), "files": files}


def build() -> dict[str, Any]:
    global _progress
    if not _lock.acquire(blocking=False):
        return {"ok": False, "code": "busy", "message": "Ordo is already reading your files."}
    try:
        _progress = {"done": 0, "total": 0}

        def step(done: int, total: int) -> None:
            global _progress
            _progress = {"done": done, "total": total}

        res = refresh(progress=step)
        return {"ok": True, "count": res["count"], "read": res["read"]}
    finally:
        _progress = None
        _lock.release()


def progress() -> dict[str, int] | None:
    return _progress
