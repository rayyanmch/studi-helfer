"""iPad/iPhone: gespeicherte Pfade an den aktuellen App-Ordner anpassen.

iOS legt jede App in einen Ordner mit wechselnder Kennung (…/Containers/Data/Application/<UUID>/).
Nach einem Update oder Neuinstallieren ändert sich die UUID, die Daten zieht iOS mit um. In config.json
und den JSON-Dateien stehen aber absolute Pfade (targetDir, Dateien in Fristen, Läufen, Seitenformaten …).
Ohne Anpassung fände die App danach keine Dateien mehr. Deshalb beim Start einmal prüfen: Zeigt targetDir
noch auf einen Ordner „…/Documents/Uni“ eines anderen App-Ordners, wird der alte Wurzelpfad überall durch
den neuen ersetzt. Auf dem Mac passiert hier nichts.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from ..common import DATA_DIR, log_detail
from .store import CONFIG, load_config, save_config

_SUFFIX = "/Documents/Uni"
_TEXT_FILES = (".json", ".jsonl", ".cfg", ".txt")
_done = False
_lock = threading.Lock()  # alle ersten Aufrufe warten, bis der Umzug fertig ist


def relocate_if_moved() -> bool:
    """True, wenn Pfade umgeschrieben wurden. Läuft je Prozess nur einmal und nur auf iOS.

    Gleichzeitige erste Aufrufe (Oberfläche + native Schicht beim Start) warten aufeinander. Sonst
    rechnete z. B. refreshRules mit dem alten Pfad, fände keine Dateien und überschriebe den Stundenplan.
    """
    global _done
    if _done or os.environ.get("ORDO_PLATFORM") != "ios":
        return False
    with _lock:
        if _done:
            return False
        try:
            return _relocate()
        finally:
            _done = True


def _relocate() -> bool:
    current = os.environ.get("ORDO_DEFAULT_TARGET", "")
    if not current.endswith(_SUFFIX) or not CONFIG.exists():
        return False
    cfg = load_config()
    stored = cfg.get("targetDir")
    if not isinstance(stored, str) or stored == current or not stored.endswith(_SUFFIX):
        return False
    old_root, new_root = stored[: -len(_SUFFIX)], current[: -len(_SUFFIX)]
    if not old_root or Path(stored).is_dir():
        return False  # alter Ordner gibt es noch: kein Umzug, nichts anfassen
    changed = 0
    for path in DATA_DIR.rglob("*"):
        if not path.is_file() or path.suffix not in _TEXT_FILES or path.name.endswith(".tmp"):
            continue
        if path == CONFIG:
            continue  # zuletzt, siehe unten
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if old_root not in text:
            continue
        try:
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(text.replace(old_root, new_root), encoding="utf-8")
            os.replace(tmp, path)
            changed += 1
        except OSError as e:
            log_detail("relocate", e)
    # config.json zuletzt: Bricht der Umzug ab, zeigt targetDir noch auf den alten Ordner und der nächste
    # Start macht weiter (bereits umgeschriebene Dateien enthalten den alten Pfad nicht mehr, das schadet nicht)
    try:
        text = CONFIG.read_text(encoding="utf-8").replace(old_root, new_root)
        tmp = CONFIG.with_name(CONFIG.name + ".relocate.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, CONFIG)
        changed += 1
    except OSError as e:
        log_detail("relocate", e)
    cfg = load_config()
    if cfg.get("targetDir") != current:
        cfg["targetDir"] = current
        save_config(cfg)
    print(f"[relocate] App-Ordner umgezogen, {changed} Dateien angepasst", flush=True)
    return True
