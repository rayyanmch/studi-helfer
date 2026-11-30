"""Port von desktop/lib/schedule.js (Quelle der Wahrheit): Stundenplan aus den Orga-Folien
(studi_sync/orga.py → orga-events.json) in Termine verwandeln.

- Wochentermine laufen von Vorlesungsbeginn bis Vorlesungsende (Uni Köln, Faustregel; „Beginn:“ aus den Folien
  und „Übungen ab Woche 3“ gehen vor), ohne Feiertage in NRW, Weihnachtspause, Rosenmontag und Ausfälle.
- Vorlesungen und die eigene Gruppe (ILIAS-Gruppe „Group 3“) kommen in den Kalender. Wahltermine („Übung Mo 12:00
  oder Mi 17:45“) erst, wenn man einen davon auswählt (cfg.slotChoices), sonst nur als Auswahl auf der Modulseite.
- Doppelte mit ILIAS-Sitzungen und Kalender-Abos entfernt get_deadlines() (gleiches Modul, gleicher Tag, ±45 min).

Daten sind Kalendertage (datetime.date) in Ortszeit Europe/Berlin, wie die lokalen Date-Objekte in Node.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Callable

from .jscompat import (
    UNDEF,
    collation_key,
    drop_undef,
    js_get,
    js_number,
    js_or,
    js_str,
    js_truthy,
    local_midnight_ms,
    local_now,
    make_date,
    nullish,
)

LABEL = {"lecture": "Lecture", "exercise": "Exercise", "tutorial": "Tutorial", "seminar": "Seminar"}
DAY = 86_400_000
EN_DASH = "–"


def _iso(d: date) -> str:
    return f"{d.year}-{d.month:02d}-{d.day:02d}"


def _parse(s: Any) -> date | None:
    """Wie parse() in schedule.js: "YYYY-MM-DD" → new Date(y, m - 1, d); None = Invalid Date."""
    parts = js_str(s).split("-")
    y = js_number(parts[0])
    m = js_number(parts[1]) if len(parts) > 1 else math.nan
    d = js_number(parts[2]) if len(parts) > 2 else math.nan
    return make_date(y, m - 1, d)


def _add_days(d: date, n: int) -> date:
    return d + timedelta(days=n)


def _monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _minutes(hhmm: Any) -> float:
    s = js_str(hhmm)
    return js_number(s[0:2]) * 60 + js_number(s[3:5])


def _nth_weekday(year: int, month0: int, weekday: int, n: int) -> date:
    """weekday: 0 = Montag; month0 wie in JS 0-basiert."""
    first = date(year, month0 + 1, 1)
    offset = (weekday - first.weekday() + 7) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def lecture_period(today: date) -> dict[str, Any]:
    """Vorlesungszeit an der Uni Köln (Faustregel): WiSe 2. Montag im Oktober bis 1. Freitag im Februar,
    SoSe 2. Montag im April bis 4. Freitag im Juli."""
    y = today.year
    m = today.month - 1
    if m >= 7 or m <= 1:
        ys = y if m >= 7 else y - 1
        return {"start": _nth_weekday(ys, 9, 0, 2), "end": _nth_weekday(ys + 1, 1, 4, 1), "winter": True, "year": ys}
    return {"start": _nth_weekday(y, 3, 0, 2), "end": _nth_weekday(y, 6, 4, 4), "winter": False, "year": y}


def _easter(year: int) -> date:
    # Gaußsche Osterformel (anonymer gregorianischer Algorithmus)
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741 – Name wie in der Formel
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def closed_days(years: list[int]) -> dict[str, set[str]]:
    """Tage ohne Lehre in Köln: Feiertage NRW, Weihnachtspause, Rosenmontag; Weiberfastnacht ab 12 Uhr."""
    full: set[str] = set()
    afternoon: set[str] = set()
    for y in years:
        e = _easter(y)
        for d in (
            date(y, 1, 1),
            _add_days(e, -2),  # Karfreitag
            _add_days(e, 1),  # Ostermontag
            date(y, 5, 1),
            _add_days(e, 39),  # Christi Himmelfahrt
            _add_days(e, 50),  # Pfingstmontag
            _add_days(e, 60),  # Fronleichnam
            date(y, 10, 3),
            date(y, 11, 1),
            _add_days(e, -48),  # Rosenmontag
        ):
            full.add(_iso(d))
        # Weihnachtsruhe der Uni Köln: 23.12.–06.01. (studierende.uni-koeln.de, Termine WS 26/27)
        d = date(y, 12, 23)
        while d <= date(y + 1, 1, 6):
            full.add(_iso(d))
            d = _add_days(d, 1)
        afternoon.add(_iso(_add_days(e, -52)))  # Weiberfastnacht
    return {"full": full, "afternoon": afternoon}


def build_schedule(
    orga: Any,
    cfg: dict[str, Any],
    module_of: Callable[[Any], Any],
    modules: list[dict[str, Any]],
    today: date | None = None,
) -> dict[str, Any]:
    """Alle Termine aus orga-events.json → {"events": [...], "slotsByModule": {modulId: [...]}} (wie die Map in Node)."""
    events: list[dict[str, Any]] = []
    slots_by_module: dict[str, list[dict[str, Any]]] = {}
    if not js_truthy(orga) or not js_truthy(js_get(orga, "courses")):
        return {"events": events, "slotsByModule": slots_by_module}
    if today is None:
        today = local_now().date()

    period = lecture_period(today)
    closed = closed_days([period["year"], period["year"] + 1])
    lo = _add_days(today, -14)
    hi = _add_days(today, 200)
    choices = js_or(cfg.get("slotChoices"), {})
    my_group_of: dict[Any, Any] = {}
    for course_id, n in (js_or(js_get(orga, "myGroups"), {}) or {}).items():
        mod = module_of(course_id)
        if js_truthy(mod):
            my_group_of[mod] = n
    module_by_id = {m["id"]: m for m in modules}

    for course_id, b in orga["courses"].items():
        module_id = module_of(course_id)
        if not js_truthy(module_id) or module_id not in module_by_id:
            continue
        mod = module_by_id[module_id]
        mine = my_group_of.get(module_id, UNDEF)
        chosen = set(js_or(choices.get(module_id) if isinstance(choices, dict) else None, []))
        lst = slots_by_module.get(module_id) or []

        for s in js_or(js_get(b, "slots"), []):
            s_group = js_get(s, "group")
            s_type = js_get(s, "type")
            s_key = js_get(s, "key")
            own_group = s_group is not None and s_group is not UNDEF and mine is not None and mine is not UNDEF and s_group == mine
            state = (
                "chosen"
                if s_key in chosen
                else "mine"
                if js_truthy(js_get(s, "mine")) or own_group
                else "option"
                if js_truthy(js_get(s, "alternative"))
                else "fixed"
            )
            has_group = s_group is not None and s_group is not UNDEF
            label = f"{js_or(LABEL.get(s_type) if isinstance(s_type, str) else None, 'Class')}{f' · Group {js_str(s_group)}' if has_group else ''}"
            src = js_get(s, "source")
            source = "Your ILIAS group" if src == "ILIAS group" else f"Course info: {js_str(src)}" if js_truthy(src) else "Course info"
            if not any(x.get("key", UNDEF) == s_key for x in lst):
                lst.append(drop_undef({
                    "key": s_key,
                    "type": s_type,
                    "label": label,
                    "weekday": js_get(s, "weekday"),
                    "start": js_get(s, "start"),
                    "end": js_get(s, "end"),
                    "room": js_or(js_get(s, "room"), None),
                    "group": nullish(s_group, None),
                    "state": state,
                    "source": source,
                    "file": js_or(js_get(s, "file"), None),
                    "evidence": js_or(js_get(s, "evidence"), None),
                }))
            if state == "option":
                continue

            # Erster Termin: „Beginn:“ aus den Folien, „Übungen ab Woche 3“, sonst Vorlesungsbeginn
            first = period["start"]
            starts = js_or(js_get(b, "starts"), {})
            explicit = js_or(starts.get(js_str(s_type)), starts.get("all"))  # „Beginn: Donnerstag, 15.10.“ → Mittwochs-Übung ab 21.10.
            if js_truthy(explicit):
                pd = _parse(explicit)
                if pd is not None and abs(local_midnight_ms(pd) - local_midnight_ms(period["start"])) < 60 * DAY:
                    first = pd
            offset = js_or(js_get(b, "weekOffsets"), {}).get(js_str(s_type))
            if js_truthy(offset):
                from_week = _add_days(_monday_of(period["start"]), int((offset - 1) * 7))
                if from_week > first:
                    first = from_week

            # Ausfälle je Art; mit `start` nur der Termin zu dieser Uhrzeit (Zusatztermin im Übungsslot, orga.py)
            cancelled = {
                c.get("date")
                for c in js_or(js_get(b, "cancellations"), [])
                if (not js_truthy(c.get("type")) or c.get("type") == s_type) and (not js_truthy(c.get("start")) or c.get("start") == js_get(s, "start"))
            }
            d = _add_days(_monday_of(first), int(s["weekday"]))
            if d < first:
                d = _add_days(d, 7)
            while d <= period["end"] and d <= hi:
                if d < lo:
                    d = _add_days(d, 7)
                    continue
                day = _iso(d)
                skip = day in closed["full"] or day in cancelled or (day in closed["afternoon"] and _minutes(s.get("end")) > 12 * 60)
                if not skip:
                    events.append({
                        "id": f"orga|{js_str(module_id)}|{js_str(s_key)}|{day}",
                        "courseId": mod["mainCourseId"],
                        "moduleId": module_id,
                        "title": label,
                        "date": day,
                        "time": f"{js_str(js_get(s, 'start'))}{EN_DASH}{js_str(js_get(s, 'end'))}",
                        "kind": "termin",
                        "category": "schedule",
                        "source": source,
                        "start": f"{day}T{js_str(js_get(s, 'start'))}:00",
                        "url": None,
                        "location": js_or(js_get(s, "room"), None),
                        "file": js_or(js_get(s, "file"), None),
                        "evidence": js_or(js_get(s, "evidence"), None),
                    })
                d = _add_days(d, 7)

        for x in js_or(js_get(b, "extras"), []):
            d = _parse(js_get(x, "date"))
            if d is not None and (d < lo or d > hi):
                continue  # Invalid Date fällt in Node durch beide Vergleiche und bleibt drin
            events.append(drop_undef({
                "id": f"orga-x|{js_str(module_id)}|{js_str(js_get(x, 'date'))}|{js_str(js_get(x, 'start'))}",
                "courseId": mod["mainCourseId"],
                "moduleId": module_id,
                "title": js_get(x, "title"),
                "date": js_get(x, "date"),
                "time": f"{js_str(js_get(x, 'start'))}{EN_DASH}{js_str(js_get(x, 'end'))}",
                "kind": "termin",
                "category": "schedule",
                "source": f"Course info: {js_str(js_get(x, 'source'))}",
                "start": f"{js_str(js_get(x, 'date'))}T{js_str(js_get(x, 'start'))}:00",
                "url": None,
                "location": js_or(js_get(x, "room"), None),
                "file": js_or(js_get(x, "file"), None),
                "evidence": js_or(js_get(x, "evidence"), None),
            }))
        lst.sort(key=lambda a: (a["weekday"], collation_key(a["start"])))
        slots_by_module[module_id] = lst
    return {"events": events, "slotsByModule": slots_by_module}


def overlaps(existing: list[dict[str, Any]], ev: dict[str, Any]) -> bool:
    """Gibt es am selben Tag im selben Modul schon einen Termin um diese Zeit (±45 min)?"""
    t = _minutes(js_str(ev.get("start"))[11:16])
    for x in existing:
        s = js_str(js_or(x.get("start", UNDEF), ""))
        if len(s) < 16:
            continue
        diff = _minutes(s[11:16]) - t
        if not math.isnan(diff) and abs(diff) <= 45:
            return True
    return False
