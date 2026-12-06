"""Anmeldung und Abruf der iPad-Fassung: Python statt Electron/Node, alles im selben Prozess.

Gegenstück zu desktop/main.js (getStatus, login, logout, refreshDeadlines, setSchedule) und desktop/lib/backend.js
(readState, readRuns, startSync, cancelSync, setNotifications). Antworten haben dieselbe Form wie dort
(web/src/lib/desktop.ts: DesktopStatus, SyncState, SyncRun, Ok/Fail mit Fehlercodes), auch in Randfällen
(Number(limit) || 20, Boolean(on), parseInt bei der Uhrzeit …).

Unterschiede, weil es auf iOS keine Unterprozesse, kein launchd und keinen macOS-Schlüsselbund gibt:
- startSync startet den Abruf in einem Hintergrund-Thread dieses Prozesses (sync.py mit SyncControl, PFERD in einem
  eigenen Thread) und kehrt sofort zurück. Den Stand schreibt der Abruf wie auf dem Mac nach state.json → getSyncState.
  Optional startSync({"trigger": "auto"}) für Hintergrund-Abrufe der App (Eintrag in runs.jsonl als "auto").
- cancelSync bricht kooperativ ab (Flag + asyncio-Cancel) statt mit SIGTERM; fertige Dateien bleiben.
- „Läuft noch?“ = läuft in diesem Prozess ein Abruf (keine pid-Prüfung). Wurde die App mitten im Abruf beendet,
  meldet getSyncState wie die Mac-App {running: false, lastStatus: "error", interrupted: true}.
- setSchedule speichert nur die Wahl in config.json; den Hintergrund-Abruf plant die native Schicht. active = enabled.
- launchAtLogin ist immer false. Mitteilungen zeigt die native Schicht/Oberfläche, nicht Python.
- Das Passwort liegt nur im iOS-Schlüsselbund (keyring → ios_keyring.py); es wird nie gespeichert oder geloggt.
"""

from __future__ import annotations

import json
import math
import os
import re
import signal
import threading
import time
import traceback
from typing import Any, Optional

from .. import common
from ..common import KEYCHAIN_SERVICE, LOGS, AppError, is_ios, log_detail
from ..sources import ILIAS, kept_on_save, moodle_account, moodle_switch
from .files import apply_moodle_login, apply_moodle_logout, is_configured, moodle_status
from .store import DEFAULT_TARGET, RUNS, STATE, load_config, read_json, save_config

MSG_BUSY = "Already getting new files. Please wait a moment."
MSG_INTERNAL = "Something went wrong. Please try again."
SCHEDULE_EVERY = ("30m", "1h", "3h", "daily")  # wie SCHEDULE_EVERY in backend.js


def _fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "code": code, "message": message}


# ------------------------------------------------------------------ JavaScript-Regeln (Gleichheit mit Node)


def _truthy(v: Any) -> bool:
    """Boolean(v) in JavaScript: [] und {} sind wahr, 0/""/null/NaN falsch."""
    if v is None or v is False or v == "":
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v != 0 and not math.isnan(v)
    return True


def _number(v: Any) -> float:
    """Number(v) in JavaScript (die Fälle, die über die Brücke kommen können)."""
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return 0.0
        if re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?|[+-]?Infinity", s):
            return float(s.replace("Infinity", "inf"))
        return math.nan
    return math.nan


def _parse_int(v: Any) -> float:
    """parseInt(v, 10) in JavaScript: führende Ziffern, sonst NaN."""
    m = re.match(r"\s*([+-]?\d+)", str(v))
    return float(int(m.group(1))) if m else math.nan


def schedule_every(value: Any) -> str:
    """scheduleEvery() in backend.js."""
    return value if isinstance(value, str) and value in SCHEDULE_EVERY else "daily"


# ------------------------------------------------------------------ Abruf im Hintergrund-Thread


class _SyncJob:
    def __init__(self, auto: bool):
        from ..sync import SyncControl

        self.auto = auto
        self.control = SyncControl()
        self.started_at = time.time()  # vor Run.started in sync.py: daran erkennt get_sync_state den eigenen Stand
        self.thread = threading.Thread(target=self._run, name="ordo-sync", daemon=True)

    def alive(self) -> bool:
        return self.thread.is_alive()

    def _run(self) -> None:
        from ..sync import sync

        try:
            record = sync(auto=self.auto, control=self.control)
            _app_log({"type": "result", "status": record["status"], "added": len(record["added"]),
                      "changed": len(record["changed"]), "problems": record["problems"], "courses": record["courses"]})
        except AppError as e:
            _app_log({"type": "error", "code": e.code, "message": e.message})
        except BaseException:  # noqa: BLE001 – Thread darf nie still sterben; Technik nur ins Log
            _app_log_text(traceback.format_exc())
            _app_log({"type": "error", "code": "internal", "message": MSG_INTERNAL})
        finally:
            if is_ios():  # aufgeschobenes Umbenennen nachholen, sobald dieser Thread fertig ist
                threading.Thread(target=self._apply_layout_after, name="ordo-layout", daemon=True).start()

    def _apply_layout_after(self) -> None:
        """Wie applyLayout beim Start der Mac-App: Ordner an die Module anpassen (z. B. nach Umbenennen
        während eines Abrufs). Wartet, bis der Abruf-Thread wirklich zu Ende ist."""
        self.thread.join()
        try:
            from . import _WRITE_LOCK
            from .files import apply_layout

            with _WRITE_LOCK:
                apply_layout()
        except Exception as e:  # noqa: BLE001
            log_detail("layout", e)


_lock = threading.Lock()
_job: Optional[_SyncJob] = None


def _active_job() -> Optional[_SyncJob]:
    job = _job
    return job if job is not None and job.alive() else None


def _app_log_text(text: str) -> None:
    """Wie logs/app-sync.log auf dem Mac (dort landet die Ausgabe des Unterprozesses)."""
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        with open(LOGS / "app-sync.log", "a", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")
    except OSError:
        pass


def _app_log(obj: dict[str, Any]) -> None:
    _app_log_text(json.dumps(obj, ensure_ascii=False))


def _pid_alive(pid: Any) -> bool:
    """pidAlive() in backend.js (nur Mac mit ORDO_INPROCESS=1; auf iOS nie andere Prozesse prüfen)."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _state_alive(state: dict[str, Any]) -> bool:
    """Läuft der Abruf, den state.json meldet, noch? Im selben Prozess: läuft unser Thread."""
    if _active_job() is not None:
        return True
    if is_ios():
        return False  # state.json von einem früheren Start der App, die mitten im Abruf beendet wurde
    pid = state.get("pid")
    return pid != os.getpid() and _pid_alive(pid)  # Mac-Test: z. B. ein Abruf von launchd


def _number_or(value: Any, fallback: float) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else fallback


def get_sync_state() -> dict[str, Any]:
    """readState() in backend.js. Im selben Prozess zusätzlich: Ist gerade ein Abruf gestartet, der state.json noch
    nicht geschrieben hat (erste Millisekunden), gilt er schon als laufend. Sonst sähe die App den Endstand des
    vorigen Laufs oder den eines beendeten Prozesses und hielte den neuen Lauf für fertig."""
    state = read_json(STATE, {"running": False})
    if not isinstance(state, dict):
        state = {"running": False}
    job = _active_job()
    if job is not None:
        if _truthy(state.get("running")):
            mine = _number_or(state.get("startedAt"), 0) >= job.started_at
        else:
            mine = _number_or(state.get("lastEnd"), 0) >= job.started_at  # eigener Endstand, Thread endet gleich
        if not mine:
            return {"running": True, "trigger": "auto" if job.auto else "manual", "startedAt": job.started_at,
                    "currentCourse": None, "order": [], "courses": {}, "etaSeconds": None, "etaAt": time.time()}
        return state
    if _truthy(state.get("running")) and not _state_alive(state):
        return {"running": False, "lastStatus": "error", "interrupted": True}
    return state


def _precheck() -> Optional[dict[str, Any]]:
    """Gleiche Prüfungen wie am Anfang von sync.sync(). Auf dem Mac merkt man das nur im Log des Unterprozesses;
    hier bekommt die Oberfläche gleich den passenden Fehler statt eines Abrufs, der sofort scheitert."""
    import os

    from ..sources import MOODLE, courses_of, ilias_pferd_courses  # dieselbe Auswahl wie sync.sync()

    cfg = common.load_config()
    ilias = ilias_pferd_courses(cfg)
    moodle = courses_of(cfg, MOODLE, os.environ)
    if not cfg.get("username") and (ilias or not moodle):
        return _fail("not_logged_in", "You are not signed in. Please sign in again.")
    if not cfg.get("targetDir"):
        return _fail("not_configured", "Choose a folder for your files first.")
    if not ilias and not moodle:
        return _fail("not_configured", "Pick at least one course first.")
    return None


def start_sync(options: Any = None) -> dict[str, Any]:
    """startSync() in backend.js: startet den Abruf und kehrt sofort zurück. options: {"trigger": "auto"} optional."""
    global _job
    auto = isinstance(options, dict) and options.get("trigger") == "auto"
    with _lock:
        if _active_job() is not None or get_sync_state().get("running"):
            return _fail("busy", MSG_BUSY)
        problem = _precheck()
        if problem is not None:
            return problem
        job = _SyncJob(auto)
        _job = job
        job.thread.start()
    return {"ok": True}


def cancel_sync() -> dict[str, Any]:
    """cancelSync() in backend.js. Fertige Dateien bleiben, der Lauf endet mit Status "cancelled"."""
    job = _active_job()
    if job is not None:
        job.control.cancel()
        return {"ok": True}
    if not is_ios():  # Mac-Test mit ORDO_INPROCESS=1: Abruf eines anderen Prozesses wie gewohnt per SIGTERM
        state = get_sync_state()
        pid = state.get("pid")
        if state.get("running") and isinstance(pid, int) and pid != os.getpid():
            try:
                os.kill(pid, signal.SIGTERM)
                return {"ok": True}
            except OSError as e:
                return _fail("internal", str(e))
    return _fail("invalid", "No sync is running.")


def wait_for_sync(timeout: Optional[float] = None) -> bool:
    """Für Tests und Hintergrund-Aufgaben: wartet, bis der laufende Abruf fertig ist. False = noch nicht fertig."""
    job = _active_job()
    if job is None:
        return True
    job.thread.join(timeout)
    return not job.alive()


def get_runs(limit: Any = None) -> list[dict[str, Any]]:
    """getRuns(limit) in main.js: readRuns(Math.min(Number(limit) || 20, 200))."""
    n = _number(limit)
    if math.isnan(n) or n == 0:
        n = 20.0
    n = min(n, 200.0)
    try:
        text = RUNS.read_text(encoding="utf-8")
    except OSError:
        return []
    lines = text.strip().split("\n")
    start = -n  # lines.slice(-n), wie in JavaScript (Bruchzahlen abschneiden, negativ = vom Ende)
    if start == math.inf:
        lines = []
    elif start != -math.inf:
        lines = lines[int(math.trunc(start)):]
    runs: list[dict[str, Any]] = []
    for line in lines:
        try:
            runs.append(json.loads(line))
        except ValueError:
            continue  # kaputte Zeile überspringen
    return runs


# ------------------------------------------------------------------ Status, Anmeldung


def _schedule_of(cfg: dict[str, Any]) -> dict[str, Any]:
    sched = cfg.get("schedule")
    return dict(sched) if isinstance(sched, dict) else {}


def get_status() -> dict[str, Any]:
    """getStatus() in main.js."""
    cfg = load_config()
    runs = get_runs(1)
    last = runs[-1] if runs else None
    sched = _schedule_of(cfg)
    moodle = moodle_status(cfg)
    last_sync = None
    if last:
        end = last.get("end")
        last_sync = {
            "at": end * 1000 if isinstance(end, (int, float)) and not isinstance(end, bool) else None,
            "status": last.get("status"),
            "added": len(last.get("added") or []),
            "iliasDown": _truthy(last.get("iliasDown")),
        }
    return {
        "loggedIn": _truthy(cfg.get("username")),
        "username": cfg.get("username"),
        "targetDir": cfg.get("targetDir"),
        "defaultTargetDir": str(DEFAULT_TARGET),
        "configured": is_configured(cfg),
        # Kein launchd: „aktiv“ heißt hier, dass die App Hintergrund-Abrufe planen soll (macht die native Schicht).
        "schedule": {**sched, "every": schedule_every(sched.get("every")), "active": _truthy(sched.get("enabled"))},
        "lastSync": last_sync,
        "sync": get_sync_state(),
        "notifications": cfg.get("notifications") is not False,
        "launchAtLogin": False,
        # Moodle-Konto nur mit Schalter an (sonst fehlt das Feld, wie main.js)
        **({"moodle": moodle} if moodle else {}),
    }


def _device() -> str:
    return "device" if is_ios() else "Mac"


def _password_for(username: str) -> str:
    """Wie _password_for() in __main__.py."""
    import keyring
    import keyring.errors

    try:
        password = keyring.get_password(KEYCHAIN_SERVICE, username)
    except keyring.errors.KeyringError as e:
        log_detail("keychain", e)
        raise AppError("keychain", "Could not read your saved password. Please sign in again.") from None
    if not password:
        raise AppError("not_logged_in", "Your saved password is missing. Please sign in again.")
    return password


def login(username: Any = None, password: Any = None) -> dict[str, Any]:
    """login() in main.js + cmd_login in __main__.py: bei ILIAS prüfen, Passwort in den Schlüsselbund, Kennung merken."""
    if not isinstance(username, str) or not isinstance(password, str):
        return _fail("wrong_password", "Enter your university username and password.")
    if "\n" in password:
        return _fail("wrong_password", "The password contains invalid characters.")
    username = username.strip()
    password = password.rstrip("\r\n")  # wie readline().rstrip("\r\n") im Helfer
    if not username or not password:
        return _fail("wrong_password", "Enter your university ID and password.")
    try:
        import keyring
        import keyring.errors

        from ..ilias import login as ilias_login

        ilias_login(username, password)
        try:
            keyring.set_password(KEYCHAIN_SERVICE, username, password)
        except keyring.errors.KeyringError as e:
            log_detail("keychain", e)
            return _fail("keychain", f"Could not save your password on this {_device()}. Please try again.")
    except AppError as e:
        return _fail(e.code, e.message)
    except Exception as e:  # noqa: BLE001 – Technik nur ins Log
        log_detail("login", e)
        return _fail("internal", MSG_INTERNAL)
    cfg = load_config()
    old = cfg.get("username")
    if old and old != username:
        # anderes Konto: alte ILIAS-Kursauswahl passt nicht mehr (Moodle-Kurse bleiben, wie main.js)
        cfg["courses"] = kept_on_save(cfg["courses"], ILIAS)
        if is_ios():  # iPad: Passwort des alten Kontos nicht im Schlüsselbund liegen lassen
            _delete_password(old)
    cfg["username"] = username
    save_config(cfg)
    return {"ok": True, "username": username}


def _delete_password(username: str) -> None:
    """Schlüsselbund-Eintrag löschen; „gibt es nicht“ ist kein Fehler, echte Fehler nur ins Log."""
    try:
        import keyring
        import keyring.errors

        try:
            keyring.delete_password(KEYCHAIN_SERVICE, username)
        except keyring.errors.PasswordDeleteError:
            pass
    except Exception as e:  # noqa: BLE001 – Node wertet das Ergebnis des Helfers auch nicht aus
        log_detail("keychain", e)


def logout() -> dict[str, Any]:
    """logout() in main.js: Schlüsselbund-Eintrag weg, automatischer Abruf aus. Dateien bleiben."""
    job = _active_job()
    if job is not None:  # iPad: laufenden Abruf nicht nach dem Abmelden weiterlaufen lassen
        job.control.cancel()
    cfg = load_config()
    if cfg.get("username"):
        _delete_password(cfg["username"])
    cfg["username"] = None
    cfg["schedule"] = {**_schedule_of(cfg), "enabled": False}
    save_config(cfg)
    return {"ok": True}


# ------------------------------------------------------------------ Moodle (hinter dem Schalter, docs/moodle/)

_MOODLE_OFF = {"ok": False, "code": "invalid", "message": "Moodle is turned off."}
_SYNC_BUSY = {"ok": False, "code": "busy", "message": "Wait until Ordo has finished checking for new files."}


def _moodle_call(name: str, fn: Any) -> dict[str, Any]:
    """Moodle-Funktion aufrufen wie der Helfer: AppError → Fail, sonst verständlicher Satz, Technik ins Log."""
    try:
        return fn()
    except AppError as e:
        return _fail(e.code, e.message)
    except Exception as e:  # noqa: BLE001
        log_detail(name, e)
        return _fail("internal", MSG_INTERNAL)


def moodle_check(url: Any = None) -> dict[str, Any]:
    """moodleCheck() in desktop/lib/moodle-ipc.js (Prüfung der Eingabe in account.check, wie der Helfer)."""
    if not moodle_switch(load_config(), os.environ):
        return dict(_MOODLE_OFF)
    if not isinstance(url, str):
        return _fail("invalid", "Enter your university's Moodle address.")
    from ..moodle import account

    return _moodle_call("moodle-check", lambda: {"ok": True, **account.check(url)})


def _forget(account: Any, url: str, username: str) -> None:
    """Schlüssel eines Kontos löschen; scheitert der Schlüsselbund, nur ins Log (wie moodle-ipc.js auf dem Mac)."""
    try:
        account.logout([(url, username)])
    except Exception as e:  # noqa: BLE001
        log_detail("moodle-keychain", e)


def moodle_login(url: Any = None, username: Any = None, password: Any = None) -> dict[str, Any]:
    """moodleLogin() in desktop/lib/moodle-ipc.js. Netz ohne Schreibsperre (die Anmeldung kann dauern), danach unter
    der Sperre: anderes Konto → alter Schlüssel weg, Kurse und Stand weg; hat inzwischen ein Abruf begonnen, wird ein
    neues Konto nicht übernommen und sein gerade gespeicherter Schlüssel wieder entfernt."""
    if not moodle_switch(load_config(), os.environ):
        return dict(_MOODLE_OFF)
    if not isinstance(url, str) or not isinstance(username, str) or not isinstance(password, str):
        return _fail("wrong_password", "Enter your Moodle username and password.")
    if _active_job() is not None:
        return dict(_SYNC_BUSY)
    from ..moodle import account

    res = _moodle_call("moodle-login", lambda: {"ok": True, **account.login(url, username, password, _device())})
    if not res.get("ok"):
        return res
    from . import _WRITE_LOCK

    with _WRITE_LOCK:
        cfg = load_config()
        prev = cfg.get("moodle") if isinstance(cfg.get("moodle"), dict) else {}
        same = prev.get("url") == res["url"] and prev.get("username") == res["username"]
        if not same and _active_job() is not None:
            _forget(account, res["url"], res["username"])
            return dict(_SYNC_BUSY)
        if not same and isinstance(prev.get("url"), str) and isinstance(prev.get("username"), str):
            _forget(account, prev["url"], prev["username"])
        return apply_moodle_login({"url": res["url"], "username": res["username"], "login": res["login"]})


def moodle_logout() -> dict[str, Any]:
    """moodleLogout() in desktop/lib/moodle-ipc.js: Schlüssel weg, Konto gilt als abgemeldet; ILIAS bleibt. Geht auch
    mit Schalter aus, aber nicht während eines Abrufs (dessen stille Neuanmeldung legte den Schlüssel wieder an)."""
    if _active_job() is not None:
        return dict(_SYNC_BUSY)
    from ..moodle import account

    cfg = load_config()
    block = cfg.get("moodle") if isinstance(cfg.get("moodle"), dict) else {}
    candidates = [(block.get("url"), block.get("username"))]
    found = moodle_account(cfg)
    if found is not None:
        candidates.append((found["url"], found["username"]))
    res = _moodle_call("moodle-logout", lambda: (account.logout(candidates), {"ok": True})[1])
    if not res.get("ok"):
        return res
    return apply_moodle_logout()


# ------------------------------------------------------------------ Fristen, Einstellungen


def refresh_deadlines() -> dict[str, Any]:
    """refreshDeadlines in main.js (Helfer-Befehl „deadlines“): ILIAS-Kalender, Übungsblätter, Kalender, Orga-Folien."""
    from ..sync import DATA_LOCK

    try:
        username = common.load_config().get("username")
        if not username:
            raise AppError("not_logged_in", "You are not signed in. Please sign in again.")
        from ..ilias import login as ilias_login

        session = ilias_login(username, _password_for(username))
        with DATA_LOCK:  # nicht gleichzeitig mit den Schritten nach einem Abruf schreiben
            from ..calendars import refresh as refresh_calendars
            from ..deadlines import refresh
            from ..orga import refresh as refresh_orga
            from ..sheets import refresh as refresh_sheets

            result = refresh(session)
            refresh_sheets()
            refresh_calendars()
            refresh_orga()
        return {"ok": True, "count": len(result["deadlines"])}
    except AppError as e:
        return _fail(e.code, e.message)
    except Exception as e:  # noqa: BLE001
        log_detail("deadlines", e)
        return _fail("internal", MSG_INTERNAL)


def refresh_rules() -> dict[str, Any]:
    """applyNewRules in main.js: Stundenplan (orga) und Fristen aus Übungsblättern ohne ILIAS neu rechnen.

    Ruft die native Schicht einmal je App-Fassung auf (neue Regeln gelten sofort nach dem Update).
    Läuft gerade ein Abruf, rechnet der ohnehin danach; dann nichts tun.
    """
    from pathlib import Path

    from ..sync import DATA_LOCK

    target = common.load_config().get("targetDir")
    if not isinstance(target, str) or not Path(target).is_dir():
        # Ohne Uni-Ordner fände die Erkennung keine Dateien und überschriebe Stundenplan/Fristen mit nichts
        return {"ok": True, "skipped": True}
    if not DATA_LOCK.acquire(blocking=False):
        return {"ok": True, "skipped": True}
    try:
        from ..orga import refresh as refresh_orga
        from ..sheets import refresh as refresh_sheets

        refresh_orga()
        refresh_sheets()
        return {"ok": True}
    except Exception as e:  # noqa: BLE001
        log_detail("rules", e)
        return _fail("internal", MSG_INTERNAL)
    finally:
        DATA_LOCK.release()


def set_notifications(on: Any = None) -> dict[str, Any]:
    """setNotifications() in backend.js."""
    cfg = load_config()
    cfg["notifications"] = _truthy(on)
    save_config(cfg)
    return {"ok": True}


def set_schedule(schedule: Any = None) -> dict[str, Any]:
    """setSchedule() in main.js + applySchedule() in backend.js, ohne launchd: nur die Wahl speichern."""
    cfg = load_config()
    current = _schedule_of(cfg)
    s = schedule if isinstance(schedule, dict) else {}
    every = s.get("every") if s.get("every") is not None else current.get("every")
    new = {
        "enabled": _truthy(s.get("enabled")),
        "time": s["time"] if isinstance(s.get("time"), str) else current.get("time"),
        "every": schedule_every(every),
    }
    if not new["enabled"]:
        res: dict[str, Any] = {"ok": True, "enabled": False}
    else:
        parts = str(new["time"] or "07:00").split(":")
        hour = _parse_int(parts[0])
        minute = _parse_int(parts[1]) if len(parts) > 1 else math.nan
        if not (0 <= hour < 24 and 0 <= minute < 60):  # NaN fällt durch wie in JavaScript
            return _fail("invalid", "Enter the time as HH:MM.")
        res = {"ok": True, "enabled": True, "time": new["time"], "every": new["every"]}
        if new["time"] is None:
            del res["time"]  # undefined fehlt in JSON
    if new["time"] is None:
        del new["time"]
    cfg["schedule"] = new
    save_config(cfg)
    return res
