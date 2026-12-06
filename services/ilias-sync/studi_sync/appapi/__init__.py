"""iPad-/iPhone-Fassung der Mac-Schnittstelle `window.studi` (web/src/lib/desktop.ts, StudiDesktop).

Auf dem Mac beantwortet Electron (desktop/main.js + desktop/lib/*.js) diese Aufrufe. Auf iOS gibt es
weder Node noch Unterprozesse: Die native Schicht (mobile/ios, OrdoCore) startet Python einmal in der
App und ruft für jede Methode `call(method, args_json)` auf. Ergebnis ist JSON in genau der Form,
die desktop.ts beschreibt (Fehler als {"ok": false, "code": …, "message": …}).

Regel für alle Module hier: Verhalten wie die Node-Fassung (Quelle der Wahrheit). Paritätstests
vergleichen beide auf derselben Datenkopie (mobile/parity/).

Aufteilung:
  store.py      Config und JSON-Dateien (wie backend.js)
  modules.py    Port von desktop/lib/modules.js
  files.py      getFiles, Ordner-Layout, Umbenennen, Farbe, „gesehen“, listCourses, saveSetup
  schedule.py   Port von desktop/lib/schedule.js
  unidates.py   Port von desktop/lib/uni-dates.js
  deadlines.py  getDeadlines (zusammenführen), eigene Termine, Ausblenden, Wahltermine, Kalender, Erledigt
  session.py    getStatus, login, logout, startSync, cancelSync, getSyncState, getRuns, refreshDeadlines,
                Benachrichtigungen; Abruf in diesem Prozess statt als Unterprozess (iOS)
  syncfiles.py  Abgleich zwischen Geräten (window.studi.sync, docs/sync.md): Datendateien, Lernzettel-PDFs
  study.py      Lernbereich ohne KI (window.studi.study): Karten lernen, Lernzettel öffnen, Glossar
  graph.py      Graph-Ansicht (window.studi.graph): Volltext und Themenwörter der PDFs (textindex.py)
"""

from __future__ import annotations

import json
import threading
import traceback
from typing import Any, Callable

from ..common import log_detail

# Methode → (Modul, Funktion). Argumente kommen als Liste in derselben Reihenfolge wie in desktop.ts.
_METHODS: dict[str, tuple[str, str]] = {
    # session.py
    "getStatus": ("session", "get_status"),
    "login": ("session", "login"),
    "logout": ("session", "logout"),
    "startSync": ("session", "start_sync"),
    "cancelSync": ("session", "cancel_sync"),
    "getSyncState": ("session", "get_sync_state"),
    "getRuns": ("session", "get_runs"),
    "refreshDeadlines": ("session", "refresh_deadlines"),
    "refreshRules": ("session", "refresh_rules"),
    "setNotifications": ("session", "set_notifications"),
    "setSchedule": ("session", "set_schedule"),
    "moodleCheck": ("session", "moodle_check"),
    "moodleLogin": ("session", "moodle_login"),
    "moodleLogout": ("session", "moodle_logout"),
    # files.py
    "listCourses": ("files", "list_courses"),
    "saveSetup": ("files", "save_setup"),
    "moodleCourses": ("files", "list_moodle_courses"),
    "getFiles": ("files", "get_files"),
    "renameModule": ("files", "rename_module"),
    "setModuleColor": ("files", "set_module_color"),
    "markSeen": ("files", "mark_seen"),
    # deadlines.py
    "getDeadlines": ("deadlines", "get_deadlines"),
    "getDoneDeadlines": ("deadlines", "get_done_deadlines"),
    "setDeadlineDone": ("deadlines", "set_deadline_done"),
    "setSlotChoice": ("deadlines", "set_slot_choice"),
    "getCustomEvents": ("deadlines", "get_custom_events"),
    "saveCustomEvent": ("deadlines", "save_custom_event"),
    "deleteCustomEvent": ("deadlines", "delete_custom_event"),
    "setEventHidden": ("deadlines", "set_event_hidden"),
    "getCalendars": ("deadlines", "get_calendars"),
    "addCalendar": ("deadlines", "add_calendar"),
    "removeCalendar": ("deadlines", "remove_calendar"),
    # mail.py (window.studi.unimail)
    "unimail.status": ("mail", "status"),
    "unimail.connect": ("mail", "connect"),
    "unimail.disconnect": ("mail", "disconnect"),
    "unimail.mails": ("mail", "mails"),
    "unimail.modify": ("mail", "modify"),
    "unimail.send": ("mail", "send"),
    # syncfiles.py (window.studi.sync, docs/sync.md)
    "sync.stamps": ("syncfiles", "stamps"),
    "sync.read": ("syncfiles", "read"),
    "sync.patch": ("syncfiles", "patch"),
    "sync.blobInfo": ("syncfiles", "blob_info"),
    "sync.blobUpload": ("syncfiles", "blob_upload"),
    "sync.blobDownload": ("syncfiles", "blob_download"),
    # study.py (window.studi.study, ohne KI)
    "study.status": ("study", "status"),
    "study.get": ("study", "get"),
    "study.review": ("study", "review"),
    "study.suspend": ("study", "suspend"),
    "study.resetCards": ("study", "reset_cards"),
    "study.sheets": ("study", "list_sheets"),
    "study.openSheet": ("study", "open_sheet"),
    "study.deleteSheet": ("study", "delete_sheet"),
    "study.sheetState": ("study", "sheet_state"),
    "study.glossary": ("study", "glossary"),
    "study.saveGlossary": ("study", "save_glossary"),
    "study.weekTitles": ("study", "week_titles"),
    "study.cancel": ("study", "cancel"),
    "study.analyze": ("study", "analyze"),
    "study.createSheet": ("study", "create_sheet"),
    # graph.py (window.studi.graph, Volltext und Themen der PDFs, ohne KI)
    "graph.topics": ("graph", "topics"),
    "graph.index": ("graph", "index"),
    "graph.build": ("graph", "build"),
    "graph.progress": ("graph", "progress"),
    # Selbsttest der Brücke
    "ping": ("", "ping"),
    # Wie watchDeadlineFiles in main.js: Oberfläche lädt Fristen neu, wenn sich diese Dateien ändern
    "deadlineStamp": ("", "deadline_stamp"),
}

_DEADLINE_FILES = ("deadlines.json", "sheet-deadlines.json", "calendar-events.json", "orga-events.json",
                   "moodle-deadlines.json")


def deadline_stamp(*args: Any) -> dict[str, Any]:
    """Änderungszeiten der Fristen-Dateien als ein Text (Gegenstück zu watchDeadlineFiles in main.js)."""
    from ..common import DATA_DIR

    parts = []
    for name in _DEADLINE_FILES:
        try:
            parts.append(str((DATA_DIR / name).stat().st_mtime_ns // 1_000_000))
        except OSError:
            parts.append("0")
    return {"stamp": "|".join(parts)}


def ping(*args: Any) -> dict[str, Any]:
    import platform
    import sys

    return {"ok": True, "python": sys.version.split()[0], "platform": sys.platform, "machine": platform.machine(), "args": list(args)}


def _resolve(method: str) -> Callable[..., Any]:
    mod_name, fn_name = _METHODS[method]
    if not mod_name:
        return globals()[fn_name]
    import importlib

    mod = importlib.import_module(f"{__name__}.{mod_name}")
    return getattr(mod, fn_name)


# Methoden, die Dateien im Datenordner lesen-ändern-schreiben. Auf dem Mac laufen sie nacheinander (ein
# Node-Prozess), auf dem iPad parallel (mehrere Threads): ohne Sperre gingen Änderungen verloren.
_WRITES = {
    "login", "logout", "saveSetup", "moodleLogout", "renameModule", "setModuleColor", "markSeen", "setDeadlineDone",
    "setSlotChoice", "saveCustomEvent", "deleteCustomEvent", "setEventHidden", "addCalendar", "removeCalendar",
    "setNotifications", "setSchedule", "refreshRules", "unimail.connect", "unimail.disconnect",
    # sync.blobUpload/blobDownload nicht: das Netz läuft ohne Sperre, nur das Eintragen in sheets.json sperrt selbst
    "sync.patch", "study.review", "study.suspend", "study.resetCards", "study.deleteSheet", "study.saveGlossary",
}
_WRITE_LOCK = threading.RLock()  # moodleLogin nimmt sie selbst, erst nach der Anmeldung im Netz (session.py)
_started = False
_start_lock = threading.Lock()


def _on_first_call() -> None:
    """Einmal je Prozess vor dem ersten Aufruf: Pfade nach App-Update anpassen, Ordner an die Module anpassen
    (wie applyLayout beim Start der Mac-App)."""
    global _started
    if _started:
        return
    with _start_lock:
        if _started:
            return
        try:
            from .relocate import relocate_if_moved

            relocate_if_moved()
        except Exception as e:  # noqa: BLE001 – darf den Aufruf nie verhindern
            log_detail("relocate", e)
        try:
            import os

            if os.environ.get("ORDO_PLATFORM") == "ios":
                from .files import apply_layout

                with _WRITE_LOCK:
                    apply_layout()
        except Exception as e:  # noqa: BLE001
            log_detail("layout", e)
        _started = True


def call(method: str, args_json: str = "[]") -> str:
    """Einstieg für die native Schicht. Gibt immer JSON zurück, nie eine Ausnahme."""
    _on_first_call()
    try:
        if method not in _METHODS:
            return json.dumps({"ok": False, "code": "unsupported", "message": f"Not available on this device: {method}"})
        args = json.loads(args_json or "[]")
        if not isinstance(args, list):
            args = [args]
        fn = _resolve(method)
        if method in _WRITES:
            with _WRITE_LOCK:
                result = fn(*args)
        else:
            result = fn(*args)
        from ..common import json_text

        return json_text(result, indent=None, default=str)
    except Exception as e:  # noqa: BLE001 – Fehler gehen als Antwort an die Oberfläche, Technik ins Log
        log_detail(f"appapi.{method}", e)
        traceback.print_exc()
        return json.dumps({"ok": False, "code": "internal", "message": "Something went wrong. Try again."})


def methods() -> list[str]:
    return sorted(_METHODS)
