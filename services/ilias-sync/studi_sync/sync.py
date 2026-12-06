"""Ein Sync-Lauf: pferd.cfg aus config.json erzeugen, PFERD starten, Ausgabe auswerten.

Den Fortschritt schreibt der Lauf laufend nach state.json. Electron beobachtet diese Datei,
egal ob der Lauf aus der App oder automatisch über launchd gestartet wurde.
Nach dem Lauf kommt ein Eintrag nach runs.jsonl (Grundlage für „Neu seit letztem Sync“).

Mac: PFERD läuft als eigener Prozess (pferd-run), Abbrechen per SIGTERM. iOS (oder ORDO_INPROCESS=1): alles im selben
Prozess, PFERD in einem eigenen Thread (pferd_run.InProcessRun), Abbrechen kooperativ über SyncControl, keine
Mitteilungen per osascript, keine Zufallsverzögerung und keine 10-min-Wiederholungen (den Zeitpunkt bestimmt die App).

Vorbild: Rayyans ~/ilias-sync/sync.py.
"""

import ast
import fcntl
import json
import os
import queue
import random
import re
import signal
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional

from .common import (
    BASE_URL, CLIENT_ID, DATA_DIR, ILIAS_HOST, KEYCHAIN_SERVICE, LOCK, LOGS, PFERD_CFG, RUNS, STATE,
    AppError, emit, inprocess, internet_ok, is_ios, load_config, log_detail, self_command, write_json,
)

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
NET_ERRORS = ("ConnectionTimeoutError", "ClientConnectorError", "ServerDisconnectedError",
              "Cannot connect to host", "Connection timeout", "Temporary failure in name resolution",
              "nodename nor servname")
AUTH_ERRORS = ("Configured username is invalid", "AuthError", "EOFError", "Login failed",
               "Could not find the login form")
STATUS_LINE = re.compile(r"^\s*(Added|Changed|Deleted)\s+(['\"].*['\"])\s*$")


def folder_name(title: str) -> str:
    """Ordnername für einen Kurs. Ein Semester-Vorsatz wie "[WS26/27] " fällt weg."""
    title = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", title) or title
    name = re.sub(r"[/:\\\n\r\t]+", " - ", title).strip(" .")
    return re.sub(r"\s{2,}", " ", name)[:120] or "Kurs"


def _cfg_value(value: str) -> str:
    return value.replace("\n", " ").strip()


def write_pferd_config(cfg: dict[str, Any], courses: list[dict[str, Any]]) -> None:
    lines = [
        "# Automatisch erzeugt von Ordo. Änderungen werden beim nächsten Sync überschrieben.",
        "[DEFAULT]",
        f"working_dir = {_cfg_value(cfg['targetDir'])}",
        "check_for_updates = no",
        "show_not_deleted = no",
        "",
        "[auth:ilias]",
        "type = keyring",
        f"username = {_cfg_value(cfg['username'])}",
        f"keyring_name = {KEYCHAIN_SERVICE}",
    ]
    for c in courses:
        target = c["refId"] if c["kind"] == "crs" else f"{BASE_URL}/goto.php?target=grp_{c['refId']}"
        lines += [
            "",
            f"[crawl:{c['id']}]",
            "type = ilias-web",
            f"base_url = {BASE_URL}",
            "login_type = local",
            f"client_id = {CLIENT_ID}",
            "auth = auth:ilias",
            # Geänderte Dateien aus ILIAS übernehmen (alte Fassung sichert pferd_run.py vorher),
            # lokal nie etwas löschen. local-first würde geänderte Dateien nie aktualisieren.
            "on_conflict = no-delete",
            # Mehrere Anfragen gleichzeitig: deutlich schneller als 1, für ILIAS noch zurückhaltend.
            "tasks = 2",
            "downloads = 2",
            f"videos = {'yes' if c.get('videos') else 'no'}",
            "forums = no",
            "links = ignore",
            f"target = {target}",
            f"output_dir = {_cfg_value(c.get('folder') or folder_name(c['title']))}",
            "transform =",
            r"  \..+ -name-re-> !",
            r"  .+\.html -name-re-> !",
        ]
    PFERD_CFG.write_text("\n".join(lines) + "\n", encoding="utf-8")


def wait_for_host(host: str, port: int, timeout_s: int, log: Any, sleep: Callable[[float], None] = time.sleep,
                  label: str = "ILIAS") -> bool:
    """Bis zu `timeout_s` warten, bis `host:port` eine Verbindung annimmt (Aufwachen ohne Netz)."""
    deadline = time.time() + timeout_s
    first = True
    while True:
        try:
            socket.create_connection((host, port), timeout=5).close()
            return True
        except OSError:
            if time.time() > deadline:
                return False
            if first:
                log(f"{label} nicht erreichbar, warte bis zu {timeout_s} s auf Netzwerk …")
                first = False
            sleep(5)


def wait_for_network(timeout_s: int, log: Any, sleep: Callable[[float], None] = time.sleep) -> bool:
    return wait_for_host(ILIAS_HOST, 443, timeout_s, log, sleep, "ILIAS")


def _moodle_host(cfg: Any) -> Optional[tuple[str, int]]:
    """Ziel fürs Warten vor einem reinen Moodle-Lauf: Host und Port der Moodle-Seite aus dem Konto in config.json (nur
    gültige Adressen), sonst None. Geht die Verbindung wie im Moodle-Client (`requests` mit `trust_env`) über einen
    Proxy aus Umgebung oder Systemeinstellungen, ist der Proxy das Ziel (Prüfer R35: sonst wartete ein Netz, das nur
    über den Proxy hinausgeht, jedes Mal umsonst die volle Zeit)."""
    from urllib.parse import urlsplit

    from .sources import moodle_account  # nur Standardbibliothek

    account = moodle_account(cfg)
    if account is None:
        return None
    target = account["url"]
    try:
        import requests.utils

        proxy = requests.utils.select_proxy(target, requests.utils.get_environ_proxies(target))
    except Cancelled:  # Stop (SIGTERM) während Import oder Abfrage: weiterreichen, nicht verschlucken (Test der Tests R36)
        raise
    except Exception as e:  # noqa: BLE001 – Proxy-Einstellungen nicht lesbar: direkt wie ohne Proxy
        log_detail("moodle-proxy", RuntimeError(type(e).__name__))  # nur die Art: keine Proxy-Adresse ins Protokoll
        proxy = None
    if proxy:
        target = proxy if "://" in proxy else f"http://{proxy}"
    try:  # kaputte Proxy-Adresse (z. B. „http://[::1“ von Hand): kein Ziel, die Moodle-Phase meldet den Fehler
        parts = urlsplit(target)
        port = parts.port
    except ValueError:
        return None
    if not parts.hostname:
        return None
    return parts.hostname, port or (443 if parts.scheme == "https" else 80)


def notify(text: str) -> None:
    if inprocess():  # iOS: kein osascript; Mitteilungen zeigt dort die App selbst
        return
    text = text.replace('"', "'")
    subprocess.run(["osascript", "-e", f'display notification "{text}" with title "Ordo"'],
                   capture_output=True)


class Cancelled(Exception):
    """Abbruch per SIGTERM (Mac) bzw. SyncControl (selber Prozess), während gerade kein PFERD läuft (Wartezeit)."""


class SyncControl:
    """Abbrechen im selben Prozess (iOS): Flag statt SIGTERM. cancel() darf aus jedem Thread kommen.

    Hooks (z. B. „PFERD-Task beenden“) laufen beim Abbrechen; wer sich nach dem Abbrechen anmeldet, wird sofort gerufen.
    """

    def __init__(self) -> None:
        self.event = threading.Event()
        self._lock = threading.Lock()
        self._hooks: list[Callable[[], None]] = []

    @property
    def cancelled(self) -> bool:
        return self.event.is_set()

    def cancel(self) -> None:
        # Ohne Sperre: darf auch aus einem Signal-Handler kommen (Kommandozeile mit ORDO_INPROCESS=1).
        self.event.set()
        for hook in list(self._hooks):
            try:
                hook()
            except Exception:  # noqa: BLE001 – Abbrechen soll nie selbst scheitern
                pass

    def add_hook(self, hook: Callable[[], None]) -> Callable[[], None]:
        with self._lock:
            self._hooks.append(hook)
        if self.event.is_set():
            hook()

        def remove() -> None:
            with self._lock:
                if hook in self._hooks:
                    self._hooks.remove(hook)

        return remove

    def sleep(self, seconds: float) -> None:
        if self.event.wait(seconds):
            raise Cancelled()


# Sperren im selben Prozess: ein Abruf zur Zeit; Fristen-Dateien nicht von zwei Threads gleichzeitig schreiben
# (Abruf und appapi refreshDeadlines). Auf dem Mac (ein Abruf je Prozess) ändern sie nichts.
_RUN_LOCK = threading.Lock()
DATA_LOCK = threading.RLock()


@contextmanager
def _exclusive(in_process: bool) -> Iterator[None]:
    """Nur ein Abruf zur Zeit: Datei-Sperre (auch gegen andere Prozesse, z. B. launchd) und im selben Prozess eine
    Thread-Sperre. Die Datei-Sperre wird am Ende freigegeben; im selben Prozess bliebe sie sonst ewig gehalten."""
    if in_process and not _RUN_LOCK.acquire(blocking=False):
        raise AppError("busy", "Already getting new files. Please wait a moment.")
    try:
        lock = open(LOCK, "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise AppError("busy", "Already getting new files. Please wait a moment.") from None
        try:
            yield
        finally:
            lock.close()
    finally:
        if in_process:
            _RUN_LOCK.release()


def learnmods_enabled() -> bool:
    """Selbstlerneinheiten holen? Die PDFs druckt Electron; auf iOS gibt es das (noch) nicht, dort nur mit
    ORDO_LEARNMODS=1 (wenn die native Schicht die HTML-Dateien selbst druckt). ORDO_LEARNMODS=0 schaltet ab."""
    value = os.environ.get("ORDO_LEARNMODS")
    if value is not None:
        return value == "1"
    return not is_ios()


def course_history() -> dict[str, float]:
    """Typische Dauer pro Kurs (Median der letzten 3 normalen Läufe, ohne erste Importe) für die Restzeit."""
    durations: dict[str, list[float]] = {}
    try:
        lines = RUNS.read_text(encoding="utf-8").strip().splitlines()[-40:]
    except OSError:
        return {}
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        initial = set(r.get("initialCourses") or [])
        for cid, c in (r.get("courses") or {}).items():
            if cid not in initial and c.get("status") == "done" and c.get("duration"):
                durations.setdefault(cid, []).append(float(c["duration"]))
    out = {}
    for cid, ds in durations.items():
        last = sorted(ds[-3:])
        out[cid] = last[len(last) // 2]
    return out


def app_running() -> bool:
    """Läuft die App gerade? Dann schickt sie selbst die Mitteilungen (klickbar)."""
    try:
        pid = int((DATA_DIR / "app.pid").read_text().strip())
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def source_label(course_ids: list[Any]) -> str:
    """Quelle neuer Dateien für Mitteilungen: „ILIAS“ (wie bisher), „Moodle“ oder „ILIAS and Moodle“ (Kurs-Id „mdl-…“)."""
    moodle = {str(c).startswith("mdl-") for c in course_ids}
    return "ILIAS and Moodle" if moodle == {True, False} else "Moodle" if moodle == {True} else "ILIAS"


def run_notice(status: str, added: list[dict[str, Any]], courses: dict[str, Any], moodle_login: bool,
               moodle_signed_out: bool = False) -> Optional[str]:
    """Mitteilung am Ende eines automatischen Laufs (ohne Fristen-Erinnerung). Ohne Moodle-Kurse genau wie bisher.
    Mit Moodle-Kursen (Prüfer R34): neue Dateien werden auch gemeldet, wenn die andere Quelle einen Fehler hat; fehlt
    nur die Moodle-Anmeldung, sagt die Mitteilung das – nach bewusstem Abmelden (kein Konto) aber gar nichts dazu."""
    n = len(added)
    if not any(str(cid).startswith("mdl-") for cid in courses):
        if status == "login":
            return "Your ILIAS sign-in expired. Please sign in again in Ordo."
        if status == "offline":
            # Kein Netz beim Aufwachen ist normal; keine Mitteilung ohne Handlungsmöglichkeit.
            # Der nächste Lauf (oder der Start der App) holt es nach, die App zeigt den Stand.
            return None
        if status != "ok":
            return "Couldn't check for new files. Open Ordo for details."
        return f"{n} new file{'s' if n != 1 else ''} from {source_label([a.get('course') for a in added])}" if n else None
    if status == "login":  # ILIAS-Anmeldung abgelaufen: wie bisher, sie führt in der App zur ILIAS-Anmeldung
        return "Your ILIAS sign-in expired. Please sign in again in Ordo."
    if status == "offline":
        return None
    files = f"{n} new file{'s' if n != 1 else ''} from {source_label([a.get('course') for a in added])}" if n else None
    if status == "ok":
        return files
    ilias_error = any(not str(cid).startswith("mdl-") and isinstance(c, dict) and c.get("status") == "error"
                      for cid, c in courses.items())
    if moodle_login and not ilias_error:
        problem = None if moodle_signed_out else "Your Moodle sign-in has expired. Please sign in again in Ordo."
    else:
        problem = "Couldn't check for new files. Open Ordo for details."
    return f"{files}. {problem}" if files and problem else files or problem


def _moodle_on() -> bool:
    from .sources import moodle_switch  # nur Standardbibliothek

    return moodle_switch(load_config(), os.environ)


def _moodle_sheet_copies(moodle: list[Any], sheets: Any) -> set[int]:
    """Blatt-Fristen aus Dateien einer Moodle-Aufgabe (dieselbe Regel wie getDeadlines, appapi/deadlines.py); ein
    Fehler dabei lässt die Morgen-Mitteilung nie ausfallen."""
    try:
        from .appapi.deadlines import moodle_assignment_sheets

        usable = [d for d in sheets if isinstance(d, dict) and isinstance(d.get("date"), str) and isinstance(d.get("title"), str)] \
            if isinstance(sheets, list) else []
        good = [d for d in moodle if isinstance(d.get("date"), str) and isinstance(d.get("title"), str)]
        return moodle_assignment_sheets(load_config(), good, usable)[0]
    except Exception as e:  # noqa: BLE001
        log_detail("digest-moodle", e)
        return set()


def deadline_digest(now: Optional[datetime] = None) -> Optional[str]:
    """Morgens bei geschlossener App: offene Abgaben von heute und morgen als ein Satz.
    Läuft die App, erinnert sie selbst (desktop/lib/reminders.js). Schon Gemeldetes steht in
    reminders-sent.json (dieselbe Datei wie in der App), damit es bei kurzen Intervallen nicht wiederkommt."""
    now = now or datetime.now()
    if not 6 <= now.hour < 21:
        return None
    today = now.date()
    days = {today.isoformat(): "today", (today + timedelta(days=1)).isoformat(): "tomorrow"}
    done = set((_read(DATA_DIR / "deadlines-done.json", {}).get("done") or {}).keys())
    hidden = set(_read(DATA_DIR / "custom-events.json", {}).get("hidden") or [])
    sent_file = DATA_DIR / "reminders-sent.json"
    sent = _read(sent_file, [])
    sent = sent if isinstance(sent, list) else []
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    lists = {name: _read(DATA_DIR / name, {}).get("deadlines") or [] for name in ("deadlines.json", "sheet-deadlines.json")}
    order = ["deadlines.json", "sheet-deadlines.json"]  # ILIAS zuerst, Übungsblätter nur ohne Abgabe am selben Tag
    skip: set[int] = set()
    moodle_on = _moodle_on()
    if moodle_on:  # Moodle-Fristen zwischen ILIAS und Blättern (Schalter an); Blatt-Kopien ihrer Aufgaben fallen weg
        raw = _read(DATA_DIR / "moodle-deadlines.json", {})
        raw = raw.get("deadlines") if isinstance(raw, dict) else None
        # nur Einträge mit Titel als Text, wie getDeadlines (`_usable`); sonst „Due tomorrow: None“ (Test der Tests R36)
        lists["moodle-deadlines.json"] = [d for d in raw if isinstance(d, dict) and isinstance(d.get("title"), str)] \
            if isinstance(raw, list) else []
        order.insert(1, "moodle-deadlines.json")
        skip = _moodle_sheet_copies(lists["moodle-deadlines.json"], lists["sheet-deadlines.json"])
    for name in order:
        for d in lists[name] if isinstance(lists[name], list) else []:
            if (not isinstance(d, dict) or d.get("kind") != "abgabe" or not isinstance(d.get("date"), str)
                    or d["date"] not in days or id(d) in skip):
                continue  # Datum nur als Text (ein Eintrag mit Liste o. ä. ließ sonst die ganze Mitteilung ausfallen)
            if not moodle_on and str(d.get("courseId", "")).startswith("mdl-"):
                continue  # Schalter aus: auch ältere Blatt-Fristen an Moodle-Kursen nicht (wie getDeadlines)
            did = str(d.get("id", ""))
            if not did:
                continue
            key = (did.split("|")[0], str(d.get("date")))
            if name == "sheet-deadlines.json" and key in seen:
                continue
            seen.add(key)  # auch erledigte/schon gemeldete, sonst rutscht die Übungsblatt-Kopie nach
            if did in done or did in hidden or f"{did}|morning|{today}" in sent or d.get("submitted") is True:
                continue  # „submitted“ nur bei Moodle: in Moodle abgegeben
            items.append(d)
    if not items:
        return None
    sent_file.write_text(json.dumps((sent + [f"{d['id']}|morning|{today}" for d in items])[-500:]), encoding="utf-8")
    items.sort(key=lambda d: (d["date"], str(d.get("time", ""))))
    if len(items) == 1:
        d = items[0]
        when = f", {d['time']}" if str(d.get("time", "")).startswith("by ") else ""
        return f"Due {days[d['date']]}: {d.get('title', 'a deadline')}{when}"
    names = ", ".join(str(d.get("title", "")) for d in items[:3]) + (" …" if len(items) > 3 else "")
    span = "today" if all(days[d["date"]] == "today" for d in items) else "today and tomorrow" if any(days[d["date"]] == "today" for d in items) else "tomorrow"
    return f"{len(items)} deadlines {span}: {names}"


class Run:
    def __init__(self, trigger: str, courses: list[dict[str, Any]], control: Optional[SyncControl] = None):
        self.trigger = trigger
        self.control = control  # gesetzt = alles im selben Prozess (iOS)
        self.started = time.time()
        self.history = course_history()
        self.initial: set[str] = set()  # Kurse, die zum ersten Mal geladen werden
        self.course_started: dict[str, float] = {}
        self.order = [c["id"] for c in courses]
        self.courses: dict[str, dict[str, Any]] = {
            c["id"]: {"title": c.get("title") or c["id"], "status": "waiting", "added": 0, "changed": 0, "problems": []}
            for c in courses
        }
        self.current: Optional[str] = None
        self.added: list[dict[str, str]] = []
        self.changed: list[dict[str, str]] = []
        self.deleted: list[dict[str, str]] = []
        self.problems: list[dict[str, Any]] = []
        self.versions: dict[tuple[str, str], str] = {}  # (Kurs, Pfad) → gesicherte alte Fassung
        self.learnmods: list[dict[str, str]] = []  # von PFERD gemeldete Lernmodule (learnmods.py)
        # Während des Laufs gemeldete Dateien. Fallback, falls PFERD vor dem Bericht beendet wird.
        self.live: dict[str, dict[str, list[str]]] = {}
        self.proc: Optional[subprocess.Popen[str]] = None
        self.cancelled = False
        self.moodle_ids: set[str] = set()  # Moodle-Kurse im selben Lauf: _after_pferd lässt sie in Ruhe
        self.moodle_phase = False  # Mac: SIGTERM setzt dann nur run.cancelled (Abbruch per Flag, moodle/files.py)
        self.abort_hooks: list[Callable[[], None]] = []  # Moodle-Sitzungen: laufende Anfragen beenden (R37)

    def add_moodle_abort(self, hook: Callable[[], None]) -> None:
        """Bei Stop laufende Moodle-Anfragen beenden: Mac über den SIGTERM-Handler (`abort_moodle`), im selben Prozess
        über SyncControl (dessen Haken laufen im Thread, der abbricht; nach dem Abbruch angemeldet: sofort)."""
        self.abort_hooks.append(hook)
        if self.control is not None:
            self.control.add_hook(hook)

    def abort_moodle(self) -> None:
        for hook in tuple(self.abort_hooks):
            try:
                hook()
            except Exception:  # noqa: BLE001 – ein Haken darf den Abbruch nie verhindern (läuft im Signal-Handler)
                pass

    def sleep(self, seconds: float) -> None:
        """Warten, das ein Abbruch beendet (Mac: SIGTERM-Handler wirft Cancelled, selber Prozess: SyncControl)."""
        if self.control is not None:
            self.control.sleep(seconds)
        else:
            time.sleep(seconds)

    def stopped(self) -> bool:
        """Im selben Prozess abgebrochen? Dann die restlichen Schritte nach dem Abruf auslassen."""
        return self.control is not None and self.control.cancelled

    def eta(self) -> Optional[int]:
        """Geschätzte Restzeit in Sekunden; None, solange es keine Grundlage gibt (erster Kurs beim ersten Import)."""
        now = time.time()
        finished = [c["duration"] for c in self.courses.values() if c.get("duration") and c["status"] == "done"]
        avg_this = sum(finished) / len(finished) if finished else None
        total, known = 0.0, True
        for cid in self.order:
            c = self.courses[cid]
            if c["status"] in ("done", "error", "cancelled"):
                continue
            expected = None if cid in self.initial else self.history.get(cid)
            if expected is None:
                expected = avg_this
            if expected is None:
                known = False
                continue
            if c["status"] == "running":
                elapsed = now - self.course_started.get(cid, now)
                total += max(expected - elapsed, expected * 0.15, 5) if elapsed < expected else max(expected * 0.15, 8)
            else:
                total += expected
        return round(total) if known else None

    def state(self, **extra: Any) -> None:
        write_json(STATE, {
            "running": True, "pid": os.getpid(), "trigger": self.trigger, "startedAt": self.started,
            "currentCourse": self.current, "order": self.order, "courses": self.courses,
            "initialCourses": sorted(self.initial), "etaSeconds": self.eta(), "etaAt": time.time(), **extra,
        })

    def finish_course(self, cid: Optional[str]) -> None:
        if cid and cid in self.courses and cid in self.course_started and not self.courses[cid].get("duration"):
            self.courses[cid]["duration"] = round(time.time() - self.course_started[cid], 1)

    def start_course(self, cid: str) -> None:
        if self.current and self.courses.get(self.current, {}).get("status") == "running":
            self.courses[self.current]["status"] = "done"
        self.finish_course(self.current)
        self.current = cid
        if cid in self.courses:
            self.courses[cid]["status"] = "running"
            self.course_started[cid] = time.time()
        self.state()


def run_pferd(run: Run, log: Any) -> int:
    if run.control is not None:
        return _run_pferd_inprocess(run, log)
    env = {k: v for k, v in os.environ.items()
           if k not in ("FORCE_COLOR", "CLICOLOR_FORCE", "TTY_COMPATIBLE", "TTY_INTERACTIVE", "COLORTERM")}
    env.update(COLUMNS="1000", TERM="dumb", NO_COLOR="1", PYTHONUNBUFFERED="1")
    proc = subprocess.Popen([*self_command(), "pferd-run", "--config", str(PFERD_CFG)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, env=env, bufsize=1)
    run.proc = proc
    assert proc.stdout is not None
    final = _read_pferd_output(run, proc.stdout, log)
    proc.wait()
    run.proc = None
    _after_pferd(run, final)
    return proc.returncode


def _run_pferd_inprocess(run: Run, log: Any) -> int:
    """PFERD im selben Prozess (iOS): eigener Thread mit eigener Schleife, Zeilen über eine Warteschlange.
    Abbrechen beendet den PFERD-Task; danach kommt noch der Bericht der fertigen Dateien."""
    from .pferd_run import InProcessRun

    assert run.control is not None
    lines: "queue.Queue[Optional[str]]" = queue.Queue()
    job = InProcessRun(str(PFERD_CFG), lines.put)
    remove = run.control.add_hook(job.cancel)
    job.start()

    def drain() -> Iterator[str]:
        while (line := lines.get()) is not None:
            yield line + "\n"

    try:
        final = _read_pferd_output(run, drain(), log)
    except BaseException:
        job.cancel()
        raise
    finally:
        job.join()
        remove()
    _after_pferd(run, final)
    return job.exit_code if job.exit_code is not None else 1


def _read_pferd_output(run: Run, stream: Iterable[str], log: Any) -> dict[str, dict[str, list[str]]]:
    """PFERD-Ausgabe zeilenweise auswerten (Kurs-Start, neue/geänderte Dateien, Fehler, Bericht)."""
    in_report = False
    report_crawler: Optional[str] = None
    final: dict[str, dict[str, list[str]]] = {}
    last_state = 0.0

    for raw in stream:
        if "\x1b[2K" in raw or "\r" in raw.rstrip("\n"):
            continue
        line = ANSI.sub("", raw).rstrip("\n")
        log(line)
        if m := re.match(r"^STUDI-VERSION\t(.+)\t(.+)$", line):
            if run.current:
                run.versions[(run.current, m.group(1))] = m.group(2)
        elif m := re.match(r"^STUDI-LM\t(.+)\t(.+)$", line):
            if run.current:
                run.learnmods.append({"course": run.current, "path": m.group(1), "url": m.group(2)})
        elif m := re.match(r"^Running crawl:(\S+)", line):
            run.start_course(m.group(1))
        elif m := re.match(r"^Report for crawl:(\S+)", line):
            in_report, report_crawler = True, m.group(1)
            final.setdefault(report_crawler, {"Added": [], "Changed": [], "Deleted": []})
        elif m := STATUS_LINE.match(line):
            try:
                path = str(ast.literal_eval(m.group(2)))
            except (ValueError, SyntaxError):
                path = m.group(2).strip("'\"")
            if in_report and report_crawler:
                final[report_crawler][m.group(1)].append(path)
            elif run.current in run.courses and m.group(1) in ("Added", "Changed"):
                run.courses[run.current][m.group(1).lower()] += 1
                run.live.setdefault(run.current, {"Added": [], "Changed": [], "Deleted": []})[m.group(1)].append(path)
                if time.time() - last_state > 0.5:
                    run.state()
                    last_state = time.time()
        elif "parallel requests" in line or "instance's greatest bottleneck" in line:
            pass  # pauschaler PFERD-Hinweis bei tasks > 1 (für das ILIAS in Karlsruhe), kein Fehler
        elif re.match(r"^\s*(Error|Warning)\b", line) or any(e in line for e in AUTH_ERRORS):
            cid = report_crawler if in_report else run.current
            problem = {"course": cid, "message": line.strip()}
            if problem not in run.problems:  # PFERD wiederholt Fehler im Bericht
                run.problems.append(problem)
                if cid in run.courses:
                    run.courses[cid]["problems"].append(line.strip())
    return final


def _after_pferd(run: Run, final: dict[str, dict[str, list[str]]]) -> None:
    """Ergebnis des PFERD-Laufs in run übernehmen (Listen, Zähler, Status je Kurs)."""
    run.finish_course(run.current)

    for cid, lists in run.live.items():
        final.setdefault(cid, lists)  # kein Bericht (abgebrochen): live gemeldete Dateien nehmen
    for cid, lists in final.items():
        for kind, target in (("Added", run.added), ("Changed", run.changed), ("Deleted", run.deleted)):
            target.extend({"course": cid, "path": p} for p in lists[kind])
        for entry in run.changed:
            if (prev := run.versions.get((entry["course"], entry["path"]))) is not None:
                entry["previous"] = prev
        if cid in run.courses:
            run.courses[cid]["added"] = len(lists["Added"])
            run.courses[cid]["changed"] = len(lists["Changed"])
    for cid, c in run.courses.items():
        if cid in run.moodle_ids:  # Moodle-Kurse laufen erst nach PFERD (eigene Phase)
            continue
        if run.cancelled and c["status"] in ("running", "waiting"):
            c["status"] = "cancelled"
        elif c["status"] in ("running", "waiting"):
            c["status"] = "error" if c["problems"] or c["status"] == "waiting" else "done"
        elif c["problems"]:
            c["status"] = "error"


def sync(auto: bool, control: Optional[SyncControl] = None) -> dict[str, Any]:
    """Ein Abruf. control gesetzt (oder iOS/ORDO_INPROCESS) = alles im selben Prozess, abbrechbar über control."""
    cfg = load_config()
    from .sources import MOODLE, courses_of, ilias_pferd_courses  # nur Standardbibliothek

    ilias = ilias_pferd_courses(cfg)  # Moodle-Einträge gehen nie an PFERD
    moodle = courses_of(cfg, MOODLE, os.environ)  # nur mit Schalter an (ORDO_MOODLE oder moodle.enabled)
    if not cfg.get("username") and (ilias or not moodle):  # nur Moodle gewählt: kein ILIAS-Konto nötig
        raise AppError("not_logged_in", "You are not signed in. Please sign in again.")
    if not cfg.get("targetDir"):
        raise AppError("not_configured", "Choose a folder for your files first.")
    if not ilias and not moodle:
        raise AppError("not_configured", "Pick at least one course first.")
    courses = ilias + moodle

    if control is None and inprocess():
        control = SyncControl()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    with _exclusive(control is not None):
        return _sync(cfg, courses, auto, control)


def _sync(cfg: dict[str, Any], courses: list[dict[str, Any]], auto: bool, control: Optional[SyncControl]) -> dict[str, Any]:
    trigger = "auto" if auto else "manual"
    run = Run(trigger, courses, control)

    if control is None:
        # Abbrechen (Knopf in der App schickt SIGTERM): PFERD beenden, Lauf sauber als "cancelled" abschließen.
        def on_term(_signum: int, _frame: Any) -> None:
            run.cancelled = True
            if run.proc is not None and run.proc.poll() is None:
                run.proc.terminate()
            elif not run.moodle_phase:  # Moodle-Phase: nur das Flag (keine Ausnahme mitten in Downloads, R13)
                raise Cancelled()
            else:  # und laufende Moodle-Anfragen beenden, auch vor der Antwort des Servers (R37)
                run.abort_moodle()

        signal.signal(signal.SIGTERM, on_term)
    else:
        control.add_hook(lambda: setattr(run, "cancelled", True))
        if threading.current_thread() is threading.main_thread():
            # Kommandozeile mit ORDO_INPROCESS=1: SIGTERM bricht ab wie auf dem Mac (Electron cancelSync)
            signal.signal(signal.SIGTERM, lambda _signum, _frame: control.cancel())

    delay_min = int(cfg.get("randomDelayMin", 15))
    # Zufallsverzögerung nur beim täglichen Lauf (verteilt die 7-Uhr-Abrufe). Bei „alle 30 min / 1 h / 3 h“
    # verteilt launchd die Starts ohnehin, und 15 min Wartezeit wären dort die halbe Taktung.
    if (cfg.get("schedule") or {}).get("every", "daily") != "daily":
        delay_min = 0
    if control is not None:
        delay_min = 0  # im selben Prozess (iOS) bestimmt die App den Zeitpunkt, z. B. ein Hintergrund-Abruf
    if auto and delay_min > 0:
        delay = random.randint(0, delay_min * 60)
        run.state(waitingUntil=time.time() + delay)
        try:
            time.sleep(delay)
        except Cancelled:
            write_json(STATE, {"running": False, "lastEnd": time.time(), "lastStatus": "cancelled"})
            return {"status": "cancelled", "added": [], "changed": [], "problems": [], "courses": run.courses}
        run.started = time.time()

    daily = open(LOGS / f"{datetime.now():%Y-%m-%d}.log", "a", encoding="utf-8")
    current = open(LOGS / "current.log", "w", encoding="utf-8")

    def log(line: str) -> None:
        for f in (daily, current):
            f.write(line + "\n")
            f.flush()

    try:
        return _sync_logged(cfg, courses, auto, run, log)
    finally:
        daily.close()  # im selben Prozess sonst offene Dateien je Lauf
        current.close()


def _sync_logged(cfg: dict[str, Any], courses: list[dict[str, Any]], auto: bool, run: Run,
                 log: Callable[[str], None]) -> dict[str, Any]:
    trigger = run.trigger
    control = run.control
    log(f"=== {datetime.now():%Y-%m-%d %H:%M:%S} ({'automatisch' if auto else 'manuell'}"
        f"{', im selben Prozess' if control is not None else ''})")
    from .sources import MOODLE, course_source

    moodle = [c for c in courses if course_source(c) == MOODLE]  # sync() gibt sie nur mit Schalter an mit
    ilias = [c for c in courses if c not in moodle]
    run.moodle_ids = {c["id"] for c in moodle}
    os.makedirs(os.path.expanduser(cfg["targetDir"]), exist_ok=True)
    target = Path(os.path.expanduser(cfg["targetDir"]))
    for c in courses:
        folder = target / (c.get("folder") or folder_name(str(c.get("title") or c["id"])))
        if not folder.is_dir() or not any(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")):
            run.initial.add(c["id"])
    run.state()  # erst nach run.initial: sonst zeigt der erste Import kurz die Restzeit früherer Läufe
    if ilias:
        write_pferd_config(cfg, ilias)

    # Erster Import: Fristen aus dem ILIAS-Kalender schon vorab holen, damit die Wochenansicht nicht
    # minutenlang leer bleibt (die Dateien brauchen beim ersten Mal deutlich länger).
    if run.initial - run.moodle_ids:
        try:
            import keyring

            from .deadlines import refresh as refresh_deadlines
            from .ilias import login

            password = keyring.get_password(KEYCHAIN_SERVICE, cfg["username"]) or ""
            session = login(cfg["username"], password)
            with DATA_LOCK:
                n = len(refresh_deadlines(session)["deadlines"])
            log(f"Fristen vorab (erster Import): {n}")
        except Exception as e:  # noqa: BLE001
            log(f"Fristen vorab nicht möglich: {type(e).__name__}: {e}")

    # Im selben Prozess (iOS): ein Versuch, kurz auf das Netz warten. Hintergrundzeit ist knapp, und die App
    # versucht es beim nächsten Öffnen oder Hintergrund-Abruf ohnehin wieder.
    attempts = 3 if auto and control is None else 1
    net_wait = 300 if auto and control is None else 20
    exit_code = 1 if ilias else 0  # nur Moodle: kein PFERD, kein Exit-Code
    offline = False
    attempt = 1
    for attempt in range(1, attempts + 1):
        if run.cancelled or not ilias:  # abgebrochen (z. B. während der Fristen vorab) oder nur Moodle: kein PFERD
            break
        try:
            if not wait_for_network(net_wait, log, sleep=run.sleep):
                offline = True
                run.problems = [{"course": None, "message": "Can't reach ILIAS"}]
            else:
                exit_code = run_pferd(run, log)
                offline = bool(run.problems) and all(
                    any(e in p["message"] for e in NET_ERRORS) for p in run.problems)
            if run.cancelled or not offline or attempt == attempts:
                break
            log(f"Verbindungsproblem, neuer Versuch in 10 min ({attempt + 1}/{attempts})")
            run.state(retryAt=time.time() + 600)
            run.sleep(600)
        except Cancelled:
            break

    # Nur Moodle: vorher wie bei ILIAS auf das Netz warten (automatischer Lauf bis zu 300 s, sonst 20 s); ist die Seite
    # dann nicht erreichbar, meldet die Moodle-Phase „offline“. Mit ILIAS-Kursen hat der ILIAS-Teil schon gewartet.
    if moodle and not ilias and not run.cancelled:
        try:  # auch _moodle_host im try: der erste Import von requests dauert ~50 ms, ein SIGTERM darin (Skeptiker R36)
            host = _moodle_host(cfg)
            if host and not wait_for_host(host[0], host[1], net_wait, log, sleep=run.sleep, label="Moodle"):
                log("Moodle nach dem Warten nicht erreichbar")
        except Cancelled:
            pass

    # Moodle-Phase (Weiche Teil 2a): nach PFERD im selben Run, Abbruch nur per Flag
    moodle_out: dict[str, Any] = {"login": False, "offline": False}
    if moodle and not run.cancelled:
        run.moodle_phase = True
        try:
            from .moodle.run import sync_in_run

            moodle_out = sync_in_run(run, cfg, moodle, target, log)
        except Exception as e:  # noqa: BLE001 – nie ohne Eintrag enden (z. B. Import-Fehler in der fertigen App)
            log(f"Moodle-Abruf fehlgeschlagen: {type(e).__name__}")
            for c in moodle:
                if run.courses[c["id"]]["status"] in ("running", "waiting"):
                    run.courses[c["id"]]["status"] = "error"
                    run.courses[c["id"]]["problems"].append("Moodle: couldn't update this course")
            run.problems.append({"course": None, "message": "Moodle: couldn't update your courses"})
        finally:
            run.moodle_phase = False

    ilias_down = False
    ilias_problems = [p for p in run.problems if p.get("course") not in run.moodle_ids]
    login_problem = any(any(e in p["message"] for e in AUTH_ERRORS) for p in ilias_problems)
    # offline nur, wenn jede beteiligte Quelle nicht erreichbar war (eine Quelle offline, die andere geht: error)
    all_offline = (offline or not ilias) and (moodle_out["offline"] or not moodle)
    if run.cancelled:
        status = "cancelled"
        for c in run.courses.values():
            if c["status"] in ("running", "waiting"):
                c["status"] = "cancelled"
    elif all_offline:
        status = "offline"
        # Internet geht, nur ILIAS nicht (Wartung, Überlast): Oberfläche sagt dann nicht „check your internet“
        ilias_down = internet_ok() if ilias else False
    elif offline:  # ILIAS nicht erreichbar, Moodle schon: ILIAS-Kurse als Fehler mit Text (sonst zeigt die App nichts)
        status = "error"
        for c in ilias:
            entry = run.courses[c["id"]]
            if entry["status"] in ("running", "waiting"):
                entry["status"] = "error"
                entry["problems"].append("Can't reach ILIAS")
    elif login_problem:  # nur ILIAS: „login“ führt die App zur ILIAS-Anmeldung und sperrt den Abruf
        status = "login"
    elif run.problems or exit_code != 0 or any(run.courses[c["id"]]["status"] != "done" for c in moodle):
        status = "error"
    else:
        status = "ok"

    # Eine ILIAS-Sitzung für Kalender und Lernmodule (erst bei Bedarf anmelden)
    sessions: list[Any] = []

    def ilias_session() -> Any:
        if not sessions:
            import keyring

            from .ilias import login

            sessions.append(login(cfg["username"], keyring.get_password(KEYCHAIN_SERVICE, cfg["username"]) or ""))
        return sessions[0]

    # Fristen aus dem ILIAS-Kalender mit aktualisieren. Fehler hier lassen den Sync nicht scheitern.
    # Im selben Prozess abgebrochen (run.stopped): die restlichen Schritte auslassen, der Stand bleibt.
    if status in ("ok", "error"):
        with DATA_LOCK:
            if not run.stopped() and ilias:
                try:
                    from .deadlines import refresh

                    n = len(refresh(ilias_session())["deadlines"])
                    log(f"Fristen aus dem ILIAS-Kalender: {n}")
                except Exception as e:  # noqa: BLE001
                    log(f"Fristen konnten nicht aktualisiert werden: {type(e).__name__}: {e}")
            if not run.stopped():
                try:
                    from .sheets import refresh as refresh_sheets

                    log(f"Fristen aus Übungsblättern (Regeln): {len(refresh_sheets()['deadlines'])}")
                except Exception as e:  # noqa: BLE001
                    log(f"Übungsblätter konnten nicht ausgewertet werden: {type(e).__name__}: {e}")
            if not run.stopped():
                try:
                    from .calendars import refresh as refresh_calendars

                    log(f"Termine aus weiteren Kalendern: {len(refresh_calendars()['events'])}")
                except Exception as e:  # noqa: BLE001
                    log(f"Weitere Kalender konnten nicht geladen werden: {type(e).__name__}: {e}")
            if not run.stopped():
                try:
                    from .orga import refresh as refresh_orga

                    orga = refresh_orga()
                    log(f"Stundenplan aus Orga-Folien: {sum(len(c['slots']) for c in orga['courses'].values())} Wochentermine")
                except Exception as e:  # noqa: BLE001
                    log(f"Orga-Folien konnten nicht ausgewertet werden: {type(e).__name__}: {e}")
    # Lernmodule (Selbstlerneinheiten) als Druckansicht holen; PDFs druckt danach die App (auf iOS aus, s. learnmods_enabled)
    if status in ("ok", "error") and learnmods_enabled() and not run.stopped() and ilias:
        try:
            from .learnmods import refresh as refresh_learnmods

            synced = [cid for cid, c in run.courses.items() if c["status"] == "done" and cid not in run.moodle_ids]
            lm = refresh_learnmods(ilias_session, run.learnmods, cfg, synced, run.initial, log,
                                   progress=lambda left: run.state(etaSeconds=round(left), phase="learnmods"))
            run.added += lm["added"]
            run.changed += lm["changed"]
            for item in lm["added"]:
                if item["course"] in run.courses:
                    run.courses[item["course"]]["added"] += 1
            log(f"Lernmodule: {lm['count']} gefunden, {lm['checked']} geprüft, {lm['fetched']} neu geholt")
        except Exception as e:  # noqa: BLE001
            log(f"Lernmodule konnten nicht geholt werden: {type(e).__name__}: {e}")
    # Seitenformat neuer PDFs (Querformat = Folien, für die Dokument-Art). Auf dem Mac stößt das Electron nach dem
    # Abruf an (pdf-shapes); im selben Prozess hier, vor dem Ende, damit die Oberfläche nur einmal neu lädt.
    if status in ("ok", "error") and control is not None and not run.stopped():
        try:
            from .pdfshape import refresh as refresh_shapes

            shapes = refresh_shapes()
            log(f"Seitenformat der PDFs: {shapes['read']} gelesen, {shapes['count']} insgesamt")
        except Exception as e:  # noqa: BLE001
            log(f"Seitenformat konnte nicht gelesen werden: {type(e).__name__}: {e}")

    ended = time.time()
    record = {
        "id": str(int(run.started)), "start": run.started, "end": ended,
        "duration": round(ended - run.started, 1), "trigger": trigger, "status": status,
        "attempts": attempt, "exit": exit_code, "iliasDown": ilias_down, "courses": run.courses, "initialCourses": sorted(run.initial),
        "added": run.added, "changed": run.changed, "deleted": run.deleted, "problems": run.problems,
    }
    if moodle:  # Moodle-Anmeldung nötig (Token fehlt/abgelaufen): eigenes Feld statt Status „login“ (der gilt ILIAS)
        record["moodleLogin"] = bool(moodle_out["login"])
    with open(RUNS, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    write_json(STATE, {"running": False, "lastEnd": ended, "lastStatus": status})
    log(f"Fertig: {status}, {len(run.added)} neu, {round(ended - run.started)} s")

    if control is None and auto and status != "cancelled" and cfg.get("notifications", True) and not app_running():
        from .sources import moodle_account  # nur Standardbibliothek

        text = run_notice(status, run.added, run.courses, bool(record.get("moodleLogin")), moodle_account(cfg) is None)
        if text:
            notify(text)
        try:
            digest = deadline_digest()
            if digest:
                notify(digest)
        except Exception as e:  # noqa: BLE001 – Erinnerung darf den Lauf nie stören
            log(f"Fristen-Erinnerung fehlgeschlagen: {type(e).__name__}: {e}")

    for old in LOGS.glob("20*.log"):
        if time.time() - old.stat().st_mtime > 30 * 86400:
            old.unlink()
    return record
