"""Ablage der iPad-Fassung: Config und JSON-Dateien wie in desktop/lib/backend.js.

Auf dem Mac schreibt Electron (Node) config.json. Auf dem iPad gibt es kein Node, dort schreibt
diese Python-Fassung dieselben Dateien mit denselben Regeln. So lassen sich Datenkopien zwischen
Mac und iPad austauschen, und die Paritätstests können Node und Python auf denselben Daten vergleichen.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..common import CONFIG, DATA_DIR, RUNS, STATE

__all__ = ["CONFIG", "DATA_DIR", "RUNS", "STATE", "DEFAULT_TARGET", "read_json", "write_json", "load_config", "save_config"]

# ~/Uni auf dem Mac; auf dem iPad setzt die native Schicht ORDO_DEFAULT_TARGET auf <Documents>/Uni.
DEFAULT_TARGET = Path(os.environ.get("ORDO_DEFAULT_TARGET") or Path.home() / "Uni")


def read_json(path: Path, fallback: Any) -> Any:
    """Wie readJson() in backend.js: bei fehlender oder kaputter Datei der Ersatzwert."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def write_json(path: Path, data: Any) -> None:
    """Wie writeJson() in backend.js: erst in .tmp schreiben, dann umbenennen (nie halbe Dateien)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_config() -> dict[str, Any]:
    """Wie loadConfig() in backend.js (gleiche Standardwerte)."""
    base: dict[str, Any] = {
        "username": None,
        "targetDir": None,
        "courses": [],
        "schedule": {"enabled": False, "time": "07:00", "every": "daily"},
        "notifications": True,
        "randomDelayMin": 15,
    }
    stored = read_json(CONFIG, {})
    if isinstance(stored, dict):
        base.update(stored)
    return base


def save_config(cfg: dict[str, Any]) -> None:
    write_json(CONFIG, cfg)
