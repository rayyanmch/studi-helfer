"""Fristen aus Moodle in der Form von deadlines.py (docs/moodle/README.md, „Fristen“; Entscheidungen R17).

Quellen (eine Abfrage je Quelle für alle Kurse, dazu je Aufgabe der Abgabestand und je Kurs-Termin der Ort):
- Aufgaben: `mod_assign_get_assignments` (`duedate`, Überschreibungen eingerechnet) und je Aufgabe
  `mod_assign_get_submission_status` (persönliche Verlängerung `extensionduedate`; abgegeben = eigene oder
  Gruppenabgabe „submitted“). Achtung: Der erste Abruf des Abgabestands legt in Moodle einen leeren Eintrag an (wie die
  offizielle App).
- Tests: `mod_quiz_get_quizzes_by_courses` (`timeclose`, Überschreibungen eingerechnet).
- Kurs-Termine: `core_calendar_get_calendar_events` ohne Nutzer- und Seiten-Termine, nur `eventtype == "course"`;
  den Ort liefert nur `core_calendar_get_calendar_event_by_id`.

Form je Eintrag (wie deadlines.py, dazu `submitted`):
- `id` = `deadline_id("mdl-<Kurs>", title, date)`, `courseId` = „mdl-<Kurs>“, `title` (Moodle-Name einmal
  HTML-entschlüsselt, ohne Steuer- und unsichtbare Zeichen, Leerzeichen zusammengefasst: so rechnen `deadline_id` in
  Python und `deadlineId()` in JS gleich), `date`, `time`, `kind`, `category`, `source` = „Moodle“, `start` (ISO mit
  Zeitzone), `url` (Seite der Aktivität bzw. des Kurses), `location` (nur Kurs-Termine), `submitted`.
- Aufgaben: `category` „exercise“, `kind` „abgabe“, Zeit „by HH:MM“, 00:00 → „by midnight“ am Vortag.
- Tests: `category` „exercise“ (so überleben Test und Aufgabe am selben Tag die Doppel-Regel in `getDeadlines()`),
  Zeit wie Aufgaben (Schluss). Mit Prüfungswort (`EXAM` aus deadlines.py) und Öffnungszeit am selben Tag ist es eine
  Klausur: `kind` „klausur“, Zeit „HH:MM–HH:MM“ von Öffnen bis Schluss, `start` = Öffnen (wie bei ILIAS zählt der
  Beginn; ergänzt R17 nach Prüfung); mehrtägig offen oder ohne Öffnungszeit → „abgabe“ (ein Test, der Tage offen ist,
  ist keine Klausur zu einer Uhrzeit).
- Kurs-Termine: `category` „session“, `kind` „klausur“ bei Prüfungswort, sonst „termin“; Zeit „HH:MM–HH:MM“ bei
  Dauer am selben Tag, nur „HH:MM“ ohne Dauer oder über Mitternacht/mehrere Tage, „all day“ für Termine von 00:00 bis
  00:00 (auch an Tagen der Zeitumstellung).
- Reihenfolge in der Datei: je Tag Kurs-Termine vor Aufgaben/Tests, damit die Doppel-Regel in `getDeadlines()`
  (gleiches Modul, Tag und Art: nur „exercise“ überlebt) einen Klausurtermin nicht hinter einem Klausur-Test verliert.
- Gleiche Id (gleicher Kurs, Titel, Tag): der erste Eintrag bleibt (Aufgabe vor Test vor Termin), `submitted` per ODER.
- Ohne Datum keine Frist; älter als `PAST_DAYS` (14 Tage, wie ILIAS, gemessen am angezeigten Tag) fällt weg.
- Kosten: Verbietet die Uni eine Funktion, wird sie in diesem Lauf nicht noch einmal gefragt; der Ort eines Termins
  wird je Serie (`repeatid`) nur einmal geholt; Termine nur im Zeitraum [heute − 14 Tage, heute + 400 Tage].
- `submitted` ersetzt nie Handgesetztes: `deadlines-done.json` bleibt unberührt, die Einbindung (M2, dritter Punkt) zeigt eine Frist
  als erledigt, wenn sie abgehakt **oder** in Moodle abgegeben ist.
"""

import html
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from ..common import DATA_DIR, AppError, log_detail, write_json
from ..deadlines import EXAM, PAST_DAYS, deadline_id
from .client import MSG_MOODLE_ERROR, MoodleClient

MOODLE_DEADLINES = DATA_DIR / "moodle-deadlines.json"
BERLIN = ZoneInfo("Europe/Berlin")
STATUS_HORIZON = 60  # Tage: ältere Aufgaben bekommen keine Abfrage des Abgabestands mehr (Verlängerung so weit unwahrscheinlich)
MAX_TS = 4102444800  # 2100-01-01


def clean_title(raw: Any) -> str:
    """Moodle-Name → Titel: einmal HTML-entschlüsselt, ohne Cc/Cf/Cs, alle Leerzeichen-Arten als ein Leerzeichen."""
    s = html.unescape(raw) if isinstance(raw, str) else ""
    s = unicodedata.normalize("NFC", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cc", "Cf", "Cs") or ch in "\t\n\r")
    s = "".join(" " if ch in "\t\n\r" or unicodedata.category(ch).startswith("Z") else ch for ch in s)
    return re.sub(r" +", " ", s).strip() or "Untitled"


def _ts(value: Any) -> int:
    """Zeitstempel (Sekunden) prüfen: fehlend, 0, kaputt oder unplausibel → 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    v = int(value)
    return v if 0 < v <= MAX_TS else 0


def due_fields(ts: int) -> tuple[str, str]:
    """Abgabezeitpunkt → (date, time) wie deadlines.classify: 00:00 heißt „bis Mitternacht“ am Vortag."""
    dt = datetime.fromtimestamp(ts, BERLIN)
    if (dt.hour, dt.minute) == (0, 0):
        return (dt - timedelta(minutes=1)).date().isoformat(), "by midnight"
    return dt.date().isoformat(), f"by {dt:%H:%M}"


def event_fields(ts: int, duration: int) -> tuple[str, str]:
    """Kurs-Termin → (date, time): „all day“ (00:00 bis 00:00, auch über mehrere Tage und bei Zeitumstellung),
    „HH:MM–HH:MM“ (Ende am selben Tag), sonst nur der Beginn „HH:MM“ (ohne Dauer, über Mitternacht, mehrtägig)."""
    dt = datetime.fromtimestamp(ts, BERLIN)
    end = datetime.fromtimestamp(ts + max(0, duration), BERLIN)
    if (dt.hour, dt.minute) == (0, 0) and (duration <= 0 or (end.hour, end.minute) == (0, 0)):
        return dt.date().isoformat(), "all day"
    if duration > 0 and end.date() == dt.date():
        return dt.date().isoformat(), f"{dt:%H:%M}–{end:%H:%M}"
    return dt.date().isoformat(), f"{dt:%H:%M}"


def submission_done(lastattempt: Any) -> bool:
    if not isinstance(lastattempt, dict):
        return False
    return any(isinstance(lastattempt.get(k), dict) and lastattempt[k].get("status") == "submitted"
               for k in ("submission", "teamsubmission"))


def _entry(cid: int, title: str, day: str, time: str, kind: str, category: str, ts: int, url: str,
           location: Optional[str] = None, submitted: bool = False) -> dict[str, Any]:
    course = f"mdl-{cid}"
    return {"id": deadline_id(course, title, day), "courseId": course, "title": title, "date": day, "time": time,
            "kind": kind, "category": category, "source": "Moodle",
            "start": datetime.fromtimestamp(ts, BERLIN).isoformat(), "url": url, "location": location,
            "submitted": submitted}


def quiz_fields(timeopen: int, timeclose: int, title: str) -> tuple[str, str, str, int]:
    """Test → (date, time, kind, start): Klausur nur mit Prüfungswort und Öffnungszeit am selben Tag (dann zählt der
    Beginn), sonst eine Abgabe bis zum Schluss."""
    if EXAM.search(title) and timeopen and timeopen < timeclose:
        start, close = datetime.fromtimestamp(timeopen, BERLIN), datetime.fromtimestamp(timeclose, BERLIN)
        if start.date() == close.date():
            return start.date().isoformat(), f"{start:%H:%M}–{close:%H:%M}", "klausur", timeopen
    day, time = due_fields(timeclose)
    return day, time, "abgabe", timeclose


class DeadlinesStopped(Exception):
    """Abbruch während der Fristen-Abfrage (Flag des Laufs); die alte moodle-deadlines.json bleibt stehen."""


def _optional(problems: list[str], what: str, call: Callable[[], Any], denied: Optional[set[str]] = None) -> Any:
    """Eine Quelle abfragen; verbietet die Uni sie (`access_denied`), fehlt nur diese Quelle (mit Problem). Mit
    `denied` wird eine einmal verbotene Quelle in diesem Lauf nicht noch einmal gefragt."""
    if denied is not None and what in denied:
        return None
    try:
        return call()
    except AppError as e:
        if e.code != "access_denied":
            raise
        problems.append(f"Moodle: couldn't read {what} (not allowed by your university's Moodle)")
        if denied is not None:
            denied.add(what)
        return None


def course_number(value: Any) -> int:
    """Moodle-Kurs-Id als Zahl aus 86, "86" oder "mdl-86" (wie in config.json); sonst ValueError mit klarem Text."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    m = re.fullmatch(r"(?:mdl-)?([0-9]{1,18})", value) if isinstance(value, str) else None
    if not m or int(m.group(1)) <= 0:
        raise ValueError(f"keine Moodle-Kurs-Id: {value!r} (erwartet 86 oder \"mdl-86\")")
    return int(m.group(1))


def collect(client: MoodleClient, course_ids: list[Any], today: Optional[date] = None,
            stop: Optional[Callable[[], bool]] = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Fristen aller angegebenen Moodle-Kurse (Ids als 86 oder „mdl-86“); gibt (Einträge, Probleme) zurück.
    Anmelde- und Netzfehler → AppError, ungültige Kurs-Id → ValueError (bevor Moodle gefragt wird). `stop()` wird vor
    jeder Abfrage gefragt (Abbruch des Laufs) → DeadlinesStopped; eine laufende Abfrage endet spätestens am Zeitlimit."""

    real = client

    class _Asking:  # client.call mit Abbruch-Prüfung davor (url wie beim Client)
        url = real.url

        @staticmethod
        def call(function: str, **params: Any) -> Any:
            if stop is not None and stop():
                raise DeadlinesStopped()
            return real.call(function, **params)

    client = _Asking()  # type: ignore[assignment]
    today = today or datetime.now(BERLIN).date()
    oldest = today - timedelta(days=PAST_DAYS)
    wanted = {course_number(c) for c in course_ids}
    base = client.url
    entries: list[dict[str, Any]] = []
    problems: list[str] = []
    denied: set[str] = set()
    if not wanted:
        return entries, problems
    ids = sorted(wanted)

    def day_ok(day: str) -> bool:  # am angezeigten Tag gemessen („by midnight“ zählt zum Vortag), wie ILIAS
        return date.fromisoformat(day) >= oldest

    # Aufgaben
    data = _optional(problems, "the assignments", lambda: client.call("mod_assign_get_assignments", courseids=ids))
    for course in (data.get("courses") if isinstance(data, dict) else None) or []:
        cid = course.get("id") if isinstance(course, dict) else None
        if not isinstance(cid, int) or isinstance(cid, bool) or cid not in wanted:
            continue
        for a in course.get("assignments") or []:
            if not isinstance(a, dict) or not isinstance(a.get("id"), int):
                continue
            due = _ts(a.get("duedate"))
            if not due or datetime.fromtimestamp(due, BERLIN).date() < oldest - timedelta(days=STATUS_HORIZON):
                continue
            status = _optional(problems, "your submission status",
                               lambda: client.call("mod_assign_get_submission_status", assignid=a["id"]), denied)
            last = status.get("lastattempt") if isinstance(status, dict) else None
            # Verlängerung zählt nur, wenn sie später ist (Überschreibung ist in duedate schon eingerechnet; Moodle
            # nimmt selbst das spätere Datum)
            effective = max(_ts((last or {}).get("extensionduedate")), due)
            day, time = due_fields(effective)
            if not day_ok(day):
                continue
            title = clean_title(a.get("name"))
            url = f"{base}/mod/assign/view.php?id={a['cmid']}" if isinstance(a.get("cmid"), int) else f"{base}/course/view.php?id={cid}"
            entries.append(_entry(cid, title, day, time, "abgabe", "exercise", effective, url,
                                  submitted=submission_done(last)))

    # Tests
    data = _optional(problems, "the quizzes", lambda: client.call("mod_quiz_get_quizzes_by_courses", courseids=ids))
    for q in (data.get("quizzes") if isinstance(data, dict) else None) or []:
        course = q.get("course") if isinstance(q, dict) else None
        if not isinstance(course, int) or isinstance(course, bool) or course not in wanted:
            continue
        close = _ts(q.get("timeclose"))
        if not close:
            continue
        title = clean_title(q.get("name"))
        day, time, kind, start_ts = quiz_fields(_ts(q.get("timeopen")), close, title)
        if not day_ok(day):
            continue
        cm = q.get("coursemodule")
        url = f"{base}/mod/quiz/view.php?id={cm}" if isinstance(cm, int) else f"{base}/course/view.php?id={course}"
        entries.append(_entry(course, title, day, time, kind, "exercise", start_ts, url))

    # Kurs-Termine im Zeitraum [heute − PAST_DAYS, heute + 400 Tage] (Moodle liefert sonst alles ab timestart 0)
    start = int(datetime(oldest.year, oldest.month, oldest.day, tzinfo=BERLIN).timestamp())
    end = int(datetime(today.year, today.month, today.day, tzinfo=BERLIN).timestamp()) + 400 * 86400
    data = _optional(problems, "the course calendar", lambda: client.call(
        "core_calendar_get_calendar_events", events={"courseids": ids},
        options={"userevents": 0, "siteevents": 0, "timestart": start, "timeend": end}))
    places: dict[int, Optional[str]] = {}  # Ort je Serie (repeatid) bzw. Termin: nur einmal fragen
    for ev in (data.get("events") if isinstance(data, dict) else None) or []:
        course = ev.get("courseid") if isinstance(ev, dict) else None
        if not isinstance(course, int) or isinstance(course, bool) or ev.get("eventtype") != "course" \
                or course not in wanted:
            continue
        ts = _ts(ev.get("timestart"))
        if not ts:
            continue
        duration = ev.get("timeduration") if isinstance(ev.get("timeduration"), int) else 0
        day, time = event_fields(ts, max(0, duration))
        if not day_ok(day):
            continue
        location = None
        if isinstance(ev.get("id"), int):
            series = ev["repeatid"] if isinstance(ev.get("repeatid"), int) and ev["repeatid"] > 0 else ev["id"]
            if series not in places:
                detail = _optional(problems, "event details",
                                   lambda: client.call("core_calendar_get_calendar_event_by_id", eventid=ev["id"]),
                                   denied)
                loc = ((detail or {}).get("event") or {}).get("location") if isinstance(detail, dict) else None
                places[series] = clean_title(loc) if isinstance(loc, str) and loc.strip() else None
            location = places[series]
        title = clean_title(ev.get("name"))
        entries.append(_entry(course, title, day, time, "klausur" if EXAM.search(title) else "termin",
                              "session", ts, f"{base}/course/view.php?id={course}", location))

    # gleiche Id: der erste bleibt (Aufgabe vor Test vor Termin), abgegeben zählt, wenn einer abgegeben ist
    unique: dict[str, dict[str, Any]] = {}
    for e in entries:
        if e["id"] in unique:
            unique[e["id"]]["submitted"] = unique[e["id"]]["submitted"] or e["submitted"]
        else:
            unique[e["id"]] = e
    # je Tag Kurs-Termine zuerst (Doppel-Regel in getDeadlines verschont nur „exercise“), dann nach Beginn
    result = sorted(unique.values(), key=lambda e: (e["date"], e["category"] != "session", e["start"], e["title"]))
    return result, list(dict.fromkeys(problems))


def refresh(client: MoodleClient, course_ids: list[Any], today: Optional[date] = None,
            stop: Optional[Callable[[], bool]] = None) -> dict[str, Any]:
    """Fristen holen und nach `moodle-deadlines.json` schreiben (Form wie `deadlines.json`, dazu `problems`).
    Abbruch über `stop` → DeadlinesStopped, die Datei bleibt dann unverändert."""
    course_ids = [course_number(c) for c in course_ids]  # Aufruffehler sofort und mit klarem Text (nicht als Moodle-Fehler)
    try:
        deadlines, problems = collect(client, course_ids, today, stop)
    except (AppError, DeadlinesStopped):
        raise
    except Exception as e:  # noqa: BLE001 – unerwartete Antwortform: alte Datei bleibt stehen
        log_detail("moodle-deadlines", RuntimeError(type(e).__name__))
        raise AppError("moodle_error", MSG_MOODLE_ERROR) from None
    result = {"updatedAt": datetime.now(BERLIN).timestamp(), "deadlines": deadlines, "problems": problems}
    write_json(MOODLE_DEADLINES, result)
    return result
