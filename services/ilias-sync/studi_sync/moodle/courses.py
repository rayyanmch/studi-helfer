"""Kursliste aus Moodle in der Form von ilias.list_courses() (docs/moodle/README.md, „Kursliste“).

Je Kurs: {id: "mdl-<Moodle-Kurs-Id>", kind: "crs", refId, title, semester, parent: None, suggested, source: "moodle"}.

- Quelle: core_enrol_get_users_courses (eine Abfrage, alle eingeschriebenen Kurse mit Start- und Enddatum).
- Titel: `fullname` (Filter an, mehrsprachige Namen aufgelöst), einmal HTML-entschlüsselt (Moodle liefert „&amp;“).
- Semester nur nach Moodles Daten (Europe/Berlin), nie nach dem Titel (Titel wie „Waffen-SS 1939“ oder „Workshop WS 12“
  sähen sonst wie Semester aus, und ungültige Daten im Titel ließen die Liste abstürzen):
    1. Beginn mehr als 30 Tage in der Zukunft → „unknown“; Beginn in den nächsten 30 Tagen → „current“ (Erstis richten
       Ordo oft vor Vorlesungsbeginn ein);
    2. ohne Ende: Beginn im laufenden Semester → „current“, sonst Dauerkurs (Fachschaft, Studienberatung) → „unknown“;
    3. länger als 400 Tage (Sammlungen wie „Studiengang Informatik“) → „unknown“;
    4. Ende nicht vorbei → „current“, aber nicht, wenn der Kurs vor dem laufenden Semester begann und länger als
       ein Semester (200 Tage) dauert: Moodle setzt das Ende neuer Kurse standardmäßig auf Beginn + 1 Jahr
       (`courseduration`, außer im Wochenformat), ein Kurs aus dem Sommersemester liefe sonst bis ins nächste Frühjahr
       als „laufend“ → „unknown“ (ergänzt R12, Skeptiker);
    5. Ende vorbei, aber Wochenformat und Beginn im laufenden Semester → „current“ (das Wochenformat setzt das Ende
       oft zu früh selbst, `automaticenddate`); sonst „past“.
  „Laufendes Semester“ beginnt am 1. September bzw. 1. März (mit Vorlauf vor Vorlesungsbeginn).
- Vorschlag wie bei ILIAS (laufende Kurse; gibt es keinen, die unbekannten), aber nie Kurse, die der Student in
  Moodle selbst ausgeblendet hat (`hidden`).
"""

import html
from datetime import date, datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from ..common import AppError
from .client import MSG_MOODLE_ERROR, MoodleClient

BERLIN = ZoneInfo("Europe/Berlin")
_ORDER = {"current": 0, "unknown": 1, "past": 2}
SOON_DAYS = 30
LONG_DAYS = 400
SEMESTER_DAYS = 200  # länger dauert kein Semester samt Prüfungszeit; Moodles Standard-Kursdauer ist 1 Jahr
_MAX_TS = 4102444800  # 2100-01-01: größere Werte sind kaputt (z. B. Millisekunden statt Sekunden)


def today_berlin() -> date:
    return datetime.now(BERLIN).date()


def _day(ts: Any) -> Optional[date]:
    """Moodle-Zeitstempel (Sekunden) → Tag in Europe/Berlin; 0, kaputte oder unplausible Werte → None."""
    if isinstance(ts, bool):
        return None
    try:
        value = int(ts or 0)
        if value <= 0 or value > _MAX_TS:
            return None
        return datetime.fromtimestamp(value, BERLIN).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def semester_start(today: date) -> date:
    """Beginn des laufenden Semesters mit Vorlauf: 1. September (Wintersemester) bzw. 1. März (Sommersemester)."""
    if today.month >= 9:
        return date(today.year, 9, 1)
    if today.month >= 3:
        return date(today.year, 3, 1)
    return date(today.year - 1, 9, 1)


def title_of(course: dict[str, Any]) -> str:
    for key in ("fullname", "displayname", "shortname"):
        value = course.get(key)
        if isinstance(value, str) and value.strip():
            return html.unescape(value).strip()
    return f"Course {course.get('id')}"


def classify(course: dict[str, Any], today: date) -> str:
    """„current“, „past“ oder „unknown“ für einen Kurs aus core_enrol_get_users_courses (nur nach Daten)."""
    start, end = _day(course.get("startdate")), _day(course.get("enddate"))
    sem0 = semester_start(today)
    if start is not None and start > today:
        return "current" if (start - today).days <= SOON_DAYS else "unknown"
    if end is None:
        return "current" if start is not None and start >= sem0 else "unknown"
    if start is not None and (end - start).days > LONG_DAYS:
        return "unknown"
    if end >= today:
        if start is not None and start < sem0 and (end - start).days > SEMESTER_DAYS:
            return "unknown"  # Moodles Standard-Ende (Beginn + 1 Jahr) sagt nichts über das Semester
        return "current"
    if course.get("format") == "weeks" and start is not None and start >= sem0:
        return "current"  # Ende vorbei, aber Wochenformat und in diesem Semester begonnen (automaticenddate)
    return "past"


def to_courses(raw: Any, today: date) -> list[dict[str, Any]]:
    """Antwort von core_enrol_get_users_courses → Kursliste (unbrauchbare Einträge fallen weg)."""
    if not isinstance(raw, list):
        raise AppError("moodle_error", MSG_MOODLE_ERROR)
    courses: list[dict[str, Any]] = []
    hidden: dict[str, bool] = {}
    for c in raw:
        if not isinstance(c, dict) or isinstance(c.get("id"), bool) or not isinstance(c.get("id"), int) or c["id"] <= 0:
            continue
        cid = f"mdl-{c['id']}"
        hidden[cid] = bool(c.get("hidden"))
        courses.append({
            "id": cid, "kind": "crs", "refId": str(c["id"]), "title": title_of(c),
            "semester": classify(c, today), "parent": None, "source": "moodle",
        })
    any_current = any(c["semester"] == "current" for c in courses)
    for c in courses:
        fits = c["semester"] == "current" or (not any_current and c["semester"] == "unknown")
        c["suggested"] = fits and not hidden[c["id"]]
    courses.sort(key=lambda c: (_ORDER[c["semester"]], c["title"].lower(), int(c["refId"])))
    return courses


def list_courses(client: MoodleClient, today: Optional[date] = None) -> list[dict[str, Any]]:
    info = client.site_info()
    raw = client.call("core_enrol_get_users_courses", userid=int(info["userid"]), returnusercount=0)
    return to_courses(raw, today or today_berlin())
