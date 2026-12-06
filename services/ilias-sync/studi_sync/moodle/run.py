"""Ein Moodle-Lauf über die gewählten Kurse im Format von sync.py (docs/moodle/README.md, Andockpunkte 1 und 2).

- `sync_courses(run, client, courses, target)`: trägt die Moodle-Kurse in einen `sync.Run` ein wie der PFERD-Weg:
  `start_course`/`finish_course` (Dauer je Kurs für `course_history()` und die Restzeit), `run.courses[cid]` mit
  `status` (done/error/cancelled), `added`, `changed`, `problems`, laufend `state.json` über `run.state()`;
  `run.added`/`run.changed` als `{course, path}` (`changed` mit `previous`), Pfade relativ zum Kursordner in der Form
  auf der Platte; `run.problems` als `{course, message}`. Für M3: `_sync_logged` ruft das für die Moodle-Kurse auf.
- `sync_in_run(run, cfg, courses, target)`: die Moodle-Phase in `sync._sync_logged` (M3, Weiche Teil 2a): Zugang aus
  config.json (`sources.moodle_account`) und Schlüsselbund (`credentials`, bei Passwort-Anmeldung stille Neuanmeldung
  höchstens einmal), dann `sync_courses`, danach die Moodle-Fristen (`deadlines.refresh` → moodle-deadlines.json).
- `run_once(...)`: eigenständiger Lauf nur mit Moodle-Kursen (Tests, später ein Befehl `moodle-sync`). Erkennt erste
  Importe wie `_sync_logged` (leerer Kursordner), bestimmt den Status (ok/error/offline/login/cancelled) und schreibt
  denselben `runs.jsonl`-Eintrag und dasselbe `state.json` am Ende.

Abbrechen nur über das Flag von `SyncControl` (`run.control`), siehe files.py Punkt 7.
"""

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Optional

from ..common import RUNS, STATE, AppError, log_detail, write_json
from ..sync import Run, SyncControl, folder_name
from . import files
from .client import MSG_TOKEN_INVALID, MoodleClient, MoodleSite, MoodleToken

# Codes, bei denen der ganze Lauf nicht weiterkommt (alle weiteren Kurse würden gleich scheitern)
_FATAL = {"token_invalid", "mobile_disabled", "maintenance", "unreachable", "moodle_down", "access_denied",
          "password_expired", "account_suspended", "policy_not_accepted",
          # Konto-Probleme gelten für jeden Kurs (ergänzt R15, Test der Tests): nicht jeden Kurs einzeln versuchen
          "wrong_password", "sso_required", "account_unconfirmed", "password_reset_needed", "guest_not_allowed"}
# Status „login“ nur, wenn eine neue Anmeldung hilft (die App zeigt dann „Sign in again“ und sperrt den Abruf);
# abgelaufenes Passwort, Richtlinie, gesperrtes Konto löst der Studi auf der Moodle-Seite → Status „error“ mit Text
_LOGIN = {"token_invalid", "wrong_password", "sso_required"}
MSG_OFFLINE = "Can't reach Moodle"
MSG_KEYCHAIN = "Could not read your Moodle sign-in on this Mac. Please sign in again."
MSG_BROKEN_COURSE = "Moodle: this course entry is broken. Choose your courses again."
MSG_COURSE_FAILED = "Moodle: couldn't update this course"


def course_folder(target: Path, course: dict[str, Any]) -> Path:
    """Kursordner wie in sync.py/backend.js: `folder` aus config.json, sonst aus dem Titel."""
    return target / (course.get("folder") or folder_name(course["title"]))


def moodle_id(course: dict[str, Any]) -> int:
    """Moodle-Kurs-Id aus `id` = „mdl-<Ziffern>“; ein vorhandenes `refId` muss dazu passen. Sonst ValueError (so
    landet nie ein ILIAS-Kurs oder ein vertauschter Eintrag im falschen Ordner)."""
    m = re.fullmatch(r"mdl-([0-9]{1,18})", str(course.get("id", "")))
    if not m or int(m.group(1)) <= 0:
        raise ValueError("keine Moodle-Kurs-Id")
    ref = course.get("refId")
    if ref is not None and str(ref) != m.group(1):
        raise ValueError("refId passt nicht zur Id")
    return int(m.group(1))


def sync_courses(run: Run, client: MoodleClient, courses: list[dict[str, Any]], target: Path,
                 log: Callable[[str], None] = lambda s: None) -> dict[str, Any]:
    """Moodle-Kurse nacheinander abrufen und in `run` eintragen (siehe Modul-Text). Gibt zurück, ob der Lauf an
    der Anmeldung (`login`) oder am Netz (`offline`) scheiterte und welcher Fehlercode zum Abbruch führte."""
    out: dict[str, Any] = {"login": False, "offline": False, "fatal": None, "network": 0}

    def cancelled() -> bool:
        """Selber Prozess: Flag von SyncControl; Mac (M3): der SIGTERM-Handler setzt nur run.cancelled."""
        return run.cancelled or (run.control is not None and run.control.cancelled)

    for c in courses:
        cid = c["id"]
        if cancelled() or out["fatal"]:
            break
        run.start_course(cid)
        entry = run.courses[cid]

        def problem(message: str, cid: str = cid, entry: dict[str, Any] = entry) -> None:
            item = {"course": cid, "message": message}
            if item not in run.problems:
                run.problems.append(item)
            entry["problems"].append(message)

        def applied(kind: str, rel: str, previous: Optional[str], cid: str = cid,
                    entry: dict[str, Any] = entry) -> None:
            # direkt in run.added/changed, nicht in run.live: _after_pferd übernähme run.live sonst ein zweites Mal
            item: dict[str, Any] = {"course": cid, "path": rel}
            if kind == "changed":
                item["previous"] = previous
                run.changed.append(item)
            else:
                run.added.append(item)
            entry[kind] += 1

        try:
            mid, folder = moodle_id(c), course_folder(target, c)
        except (ValueError, KeyError, TypeError) as e:
            log(f"Moodle {cid}: ungültiger Kurs ({type(e).__name__})")
            problem(MSG_BROKEN_COURSE)
            entry["status"] = "error"
            run.finish_course(cid)
            continue
        try:
            result = files.sync_course(client, mid, folder, cancelled=cancelled,
                                       progress=lambda p: run.state(moodleProgress=p), on_applied=applied)
        except AppError as e:
            log(f"Moodle {cid}: {e.code}")
            if cancelled():  # z. B. Netzfehler, weil während einer hängenden Abfrage abgebrochen wurde
                entry["status"] = "cancelled"
                run.finish_course(cid)
                break
            problem(e.message)
            entry["status"] = "error"
            out["login"] = out["login"] or e.code in _LOGIN
            if e.code == "unreachable":
                out["network"] += 1
            if e.code in _FATAL:
                out["fatal"] = e.code
                out["fatal_message"] = e.message
            run.finish_course(cid)
            continue
        except Exception as e:  # noqa: BLE001 – ein Kurs darf den Lauf nie ohne Eintrag beenden (volle Platte …)
            log_detail(f"moodle-course-{cid}", RuntimeError(type(e).__name__))
            problem(MSG_COURSE_FAILED)
            entry["status"] = "error"
            run.finish_course(cid)
            continue
        out["network"] += result.get("unreachable", 0)
        for message in result["problems"]:
            problem(message)
        if result["cancelled"]:
            entry["status"] = "cancelled"
        else:
            entry["status"] = "error" if entry["problems"] else "done"
        run.finish_course(cid)
        log(f"Moodle {cid}: {entry['added']} neu, {entry['changed']} geändert, {len(result['problems'])} Probleme, "
            f"{result['downloads']} geladen in {result['seconds']} s")
    if cancelled():
        run.cancelled = True
    for c in courses:  # nur die eigenen Kurse (im selben Run können ILIAS-Kurse auf PFERD warten)
        entry = run.courses.get(c["id"])
        if entry is not None and entry["status"] in ("running", "waiting"):
            entry["status"] = "cancelled" if run.cancelled else "error"
            if entry["status"] == "error" and out.get("fatal_message"):
                # fataler Fehler im ersten Kurs (Konto, Netz, Wartung): die übrigen Kurse bekamen keinen Versuch,
                # sie bekommen denselben Text (sonst zeigt die App für sie nichts; Skeptiker R27)
                entry["problems"].append(out["fatal_message"])
    if run.current in {c["id"] for c in courses}:
        run.current = None
    mine = {c["id"] for c in courses}
    own_problems = [p for p in run.problems if p["course"] in mine]
    out["offline"] = bool(own_problems) and out["network"] >= len(own_problems)  # nur Netzfehler, wie sync.py
    return out


def open_client(cfg: dict[str, Any]) -> MoodleClient:
    """Zugang für einen Lauf: Konto aus config.json (Block `moodle`, nur in gültiger Form), Token aus dem Schlüsselbund.
    Ohne Konto oder Token → AppError `token_invalid` (eigenständiger Lauf: Status login; im Abruf von sync.py:
    `moodleLogin`, siehe sync_in_run). Bei
    Passwort-Anmeldung holt der Client ein abgelaufenes Token höchstens einmal still neu und speichert es."""
    from ..sources import moodle_account
    from . import credentials

    import keyring.errors

    account = moodle_account(cfg)
    if account is None:
        raise AppError("token_invalid", MSG_TOKEN_INVALID)
    url, username = account["url"], account["username"]
    try:
        token = credentials.load_token(url, username)
    except keyring.errors.KeyringError as e:  # wie ILIAS: Schlüsselbund verweigert → „keychain“, nicht „internal“
        log_detail("moodle-keychain", e)
        raise AppError("keychain", MSG_KEYCHAIN) from None
    if token is None:
        raise AppError("token_invalid", MSG_TOKEN_INVALID)
    relogin: Optional[Callable[[], MoodleToken]] = None
    if account["login"] == "password":
        def relogin() -> MoodleToken:
            try:
                password = credentials.load_password(url, username)
            except keyring.errors.KeyringError as e:
                log_detail("moodle-keychain", e)
                raise AppError("keychain", MSG_KEYCHAIN) from None
            if not password:
                raise AppError("token_invalid", MSG_TOKEN_INVALID)
            site = MoodleSite(url)
            try:
                new = site.login_password(username, password)
            finally:
                site.close()
            try:
                credentials.save(url, username, new, password)
            except keyring.errors.KeyringError as e:
                log_detail("moodle-keychain", e)
                raise AppError("keychain", MSG_KEYCHAIN) from None
            return new
    return MoodleClient(url, token, relogin=relogin)


def _abort_on_stop(run: Run, client: Any) -> None:
    """Stop beendet laufende Anfragen des Clients (R37); nachgebaute Clients in Tests haben kein `abort`."""
    abort = getattr(client, "abort", None)
    if callable(abort):
        run.add_moodle_abort(abort)


def sync_in_run(run: Run, cfg: dict[str, Any], courses: list[dict[str, Any]], target: Path,
                log: Callable[[str], None] = lambda s: None) -> dict[str, Any]:
    """Moodle-Phase im selben Run wie der ILIAS-Abruf (sync._sync_logged). Gibt wie `sync_courses` zurück, ob der
    Lauf an der Anmeldung (`login`) oder am Netz (`offline`) scheiterte. Scheitert schon der Zugang (kein Konto, kein
    Token, Seite nicht erreichbar), gilt das für jeden Moodle-Kurs: Status error mit Text, nichts geladen."""
    try:
        client = open_client(cfg)
    except AppError as e:
        log(f"Moodle: kein Zugang ({e.code})")
        for c in courses:
            entry = run.courses.get(c["id"])
            if entry is None:
                continue
            entry["status"] = "error"
            entry["problems"].append(e.message)
            item = {"course": c["id"], "message": e.message}
            if item not in run.problems:
                run.problems.append(item)
        return {"login": e.code in _LOGIN, "offline": e.code == "unreachable", "fatal": e.code,
                "network": len(courses) if e.code == "unreachable" else 0}
    _abort_on_stop(run, client)  # Stop beendet auch eine Anfrage, auf die Moodle noch nicht geantwortet hat
    try:
        out = sync_courses(run, client, courses, target, log)
        if not run.cancelled and not out["fatal"]:
            from . import deadlines

            stopped = lambda: run.cancelled or (run.control is not None and run.control.cancelled)  # noqa: E731
            try:
                n = len(deadlines.refresh(client, [c["id"] for c in courses], stop=stopped)["deadlines"])
                log(f"Fristen aus Moodle: {n}")
            except deadlines.DeadlinesStopped:
                log("Moodle-Fristen: abgebrochen (alter Stand bleibt)")
            except Exception as e:  # noqa: BLE001 – Fristen lassen den Lauf nicht scheitern (wie bei ILIAS)
                log(f"Moodle-Fristen konnten nicht aktualisiert werden: {type(e).__name__}")
        return out
    finally:
        client.close()


def run_once(client: MoodleClient, courses: list[dict[str, Any]], target: Path, trigger: str = "manual",
             control: Optional[SyncControl] = None, write: bool = True,
             log: Callable[[str], None] = lambda s: None) -> dict[str, Any]:
    """Ein eigenständiger Moodle-Lauf; gibt den `runs.jsonl`-Eintrag zurück (und schreibt ihn mit `write`)."""
    run = Run(trigger, courses, control)
    if not write:
        run.state = lambda **extra: None  # type: ignore[method-assign]  – auch kein Zwischenstand
    target = Path(os.path.expanduser(str(target)))
    target.mkdir(parents=True, exist_ok=True)
    for c in courses:  # erster Import wie in _sync_logged: Kursordner fehlt oder ohne sichtbare Datei
        folder = course_folder(target, c)
        if not folder.is_dir() or not any(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")):
            run.initial.add(c["id"])
    run.state()
    _abort_on_stop(run, client)
    out = sync_courses(run, client, courses, target, log)
    if run.cancelled:
        status = "cancelled"
    elif out["offline"]:
        status = "offline"  # wie sync.py: alle Probleme sind Netzfehler (auch wenn schon Kurse fertig sind)
        if all(c["status"] != "done" for c in run.courses.values()):
            run.problems = [{"course": None, "message": MSG_OFFLINE}]
    elif out["login"]:
        status = "login"
    elif run.problems or any(c["status"] != "done" for c in run.courses.values()):
        status = "error"
    else:
        status = "ok"
    ended = time.time()
    record = {
        "id": str(int(run.started)), "start": run.started, "end": ended,
        "duration": round(ended - run.started, 1), "trigger": trigger, "status": status,
        "attempts": 1, "exit": 0 if status == "ok" else 1, "iliasDown": False, "courses": run.courses,
        "initialCourses": sorted(run.initial), "added": run.added, "changed": run.changed, "deleted": run.deleted,
        "problems": run.problems,
    }
    if write:
        with open(RUNS, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        write_json(STATE, {"running": False, "lastEnd": ended, "lastStatus": status})
    return record
