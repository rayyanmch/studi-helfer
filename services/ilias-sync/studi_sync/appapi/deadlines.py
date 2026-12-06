"""Fristen und Termine der iPad-Fassung: Port von desktop/lib/backend.js (getDeadlines, eigene Termine, Ausblenden,
Wahltermine, Kalender-Abos, Erledigt) und den Handlern in desktop/main.js (addCalendar, removeCalendar, Boolean()/
String() bei den Argumenten). Die Node-Fassung ist die Quelle der Wahrheit; mobile/parity vergleicht beide.

KI-Fristen (desktop/lib/ai-deadlines.js) werden auf dem iPad nicht erzeugt; gespeicherte Ergebnisse in
ai-deadlines.json liest get_deadlines() aber genauso ein wie Node (z. B. aus einer Datenkopie vom Mac).

addCalendar/removeCalendar rufen calendars.fetch/parse/refresh im selben Prozess auf statt der Helfer-Befehle
`calendar-test`/`calendars`. Auf dem Mac schickt main.js danach „deadlinesChanged“ an die Fenster; auf dem iPad lädt
die Oberfläche die Fristen nach dem Aufruf selbst neu (oder die native Schicht meldet es).
"""

from __future__ import annotations

import math
import unicodedata
from datetime import datetime, timezone
from typing import Any

from ..common import AppError, log_detail
from .files import current_modules, module_of_fn, schedule_for
from .jscompat import (
    UNDEF,
    collation_key,
    drop_undef,
    is_integer,
    js_eq,
    js_get,
    js_number,
    js_or,
    js_str,
    js_trim,
    js_truthy,
    js_weekday_of_iso,
    js_json,
    jsre,
    now_ms,
    nullish,
    set_key,
    u16len,
    u16slice,
)
from .modules import match_module
from .schedule import overlaps
from .store import DATA_DIR, load_config, read_json, save_config, write_json
from .unidates import uni_dates

DONE_DEADLINES = DATA_DIR / "deadlines-done.json"
DEADLINES = DATA_DIR / "deadlines.json"
SHEET_DEADLINES = DATA_DIR / "sheet-deadlines.json"
MOODLE_DEADLINES = DATA_DIR / "moodle-deadlines.json"  # wie backend.js: Fristen aus Moodle, fehlt sie, ändert sich nichts
CALENDAR_EVENTS = DATA_DIR / "calendar-events.json"
CUSTOM_EVENTS = DATA_DIR / "custom-events.json"
AI_CACHE = DATA_DIR / "ai-deadlines.json"
EVENT_COLORS = ["blue", "orange", "green", "plum", "ochre", "teal", "rose", "indigo"]
EN_DASH = "–"


def _write_json(path: Any, data: Any) -> None:
    """Wie writeJson() in Node: Zahlen so, wie JSON.stringify sie schreibt."""
    write_json(path, js_json(data))


def _save_config(cfg: dict[str, Any]) -> None:
    save_config(js_json(cfg))

# ------------------------------------------------------------------ Erledigt


def get_done_deadlines() -> list[str]:
    """Ids der abgehakten Fristen (bleiben über Neustarts und Syncs erhalten)."""
    data = read_json(DONE_DEADLINES, {"done": {}})
    done = nullish(js_get(data, "done"), {})
    if isinstance(done, dict):
        return list(done.keys())
    if isinstance(done, list):
        return [str(i) for i in range(len(done))]  # Object.keys eines Arrays
    return []


def set_deadline_done(did: Any = UNDEF, done: Any = UNDEF) -> dict[str, Any]:
    """setDeadlineDone() (main.js übergibt Boolean(done))."""
    if not isinstance(did, str) or len(did) == 0 or u16len(did) > 300:
        return {"ok": False, "code": "invalid", "message": "Invalid deadline id."}
    data = read_json(DONE_DEADLINES, {"done": {}})
    if not isinstance(data, dict):
        data = {"done": {}}
    data["done"] = nullish(data.get("done"), {})
    if js_truthy(done):
        data["done"][did] = now_ms()
    else:
        data["done"].pop(did, None)
    _write_json(DONE_DEADLINES, data)
    return {"ok": True}


# ------------------------------------------------------------------ Eigene Termine, ausgeblendete Termine

_ISO_DAY = jsre(r"^\d{4}-\d{2}-\d{2}$")
_HHMM = jsre(r"^([01]\d|2[0-3]):[0-5]\d$")
_EVENT_ID = jsre(r"^ev-[a-z0-9]{4,24}$")
_CONTROL = jsre("[\\x00-\\x1f]")


def _test(rx: Any, v: Any) -> bool:
    """regex.test(v): wandelt v wie JS in einen String."""
    return bool(rx.search(js_str(v)))


def get_custom_events() -> dict[str, Any]:
    """Eigene Termine und ausgeblendete erkannte Termine (Ids oder Serien). Die Oberfläche löst Wiederholungen auf."""
    data = read_json(CUSTOM_EVENTS, {"events": [], "hidden": []})
    events = js_get(data, "events")
    hidden = js_get(data, "hidden")
    return js_json({"events": events if isinstance(events, list) else [], "hidden": hidden if isinstance(hidden, list) else []})


def _str(v: Any, mx: int) -> str:
    return u16slice(js_trim(_CONTROL.sub(" ", v)), 0, mx) if isinstance(v, str) else ""


def clean_event(ev: Any) -> dict[str, Any] | None:
    """Prüft und säubert einen Termin aus der Oberfläche; None = ungültig."""
    if not isinstance(ev, dict) or not isinstance(ev.get("id"), str) or not _EVENT_ID.search(ev["id"]):
        return None
    if not _test(_ISO_DAY, js_or(ev.get("date", UNDEF), "")):
        return None
    start = ev.get("start") if _test(_HHMM, js_or(ev.get("start", UNDEF), "")) else None
    end_raw = ev.get("end", UNDEF)
    end = end_raw if (js_truthy(start) and _test(_HHMM, js_or(end_raw, "")) and isinstance(end_raw, str) and isinstance(start, str) and end_raw > start) else None
    mid = ev.get("moduleId")
    weekdays_raw = ev.get("weekdays")
    weekdays: list[int] = []
    if isinstance(weekdays_raw, list):
        for d in weekdays_raw:
            if is_integer(d) and 0 <= d <= 6 and int(d) not in weekdays:
                weekdays.append(int(d))
    exceptions_raw = ev.get("exceptions")
    color = ev.get("color")
    kind = ev.get("kind")
    repeat = ev.get("repeat")
    return {
        "id": ev["id"],
        "title": _str(ev.get("title"), 80) or "Untitled",
        "moduleId": mid if isinstance(mid, str) and u16len(mid) < 60 else None,
        "color": color if isinstance(color, str) and color in EVENT_COLORS else None,
        "kind": kind if isinstance(kind, str) and kind in ("termin", "abgabe", "klausur") else "termin",
        "date": ev["date"],
        "start": start,
        "end": end,
        "location": _str(ev.get("location"), 120),
        "notes": _str(ev.get("notes"), 1000),
        "repeat": repeat if isinstance(repeat, str) and repeat in ("none", "daily", "weekly", "biweekly", "monthly") else "none",
        "weekdays": weekdays,
        "until": ev.get("until") if _test(_ISO_DAY, js_or(ev.get("until", UNDEF), "")) else None,
        "skipHolidays": ev.get("skipHolidays", UNDEF) is not False,
        "exceptions": [d for d in exceptions_raw if _test(_ISO_DAY, d)][:400] if isinstance(exceptions_raw, list) else [],
    }


def save_custom_event(ev: Any = UNDEF) -> dict[str, Any]:
    clean = clean_event(ev)
    if not clean:
        return {"ok": False, "code": "invalid", "message": "This event could not be saved. Check the date and times."}
    data = get_custom_events()
    i = next((k for k, e in enumerate(data["events"]) if isinstance(e, dict) and e.get("id") == clean["id"]), -1)
    if i >= 0:
        data["events"][i] = clean
    elif len(data["events"]) < 500:
        data["events"].append(clean)
    else:
        return {"ok": False, "code": "invalid", "message": "Too many events."}
    _write_json(CUSTOM_EVENTS, data)
    return js_json({"ok": True, "event": clean})


def delete_custom_event(eid: Any = UNDEF) -> dict[str, Any]:
    """deleteCustomEvent() (main.js übergibt String(id))."""
    eid = js_str(eid)
    data = get_custom_events()
    data["events"] = [e for e in data["events"] if not (isinstance(e, dict) and e.get("id", UNDEF) == eid)]
    _write_json(CUSTOM_EVENTS, data)
    return {"ok": True}


def set_event_hidden(key: Any = UNDEF, hidden: Any = UNDEF) -> dict[str, Any]:
    """Erkannten Termin (Id) oder ganze Serie ausblenden bzw. wieder zeigen; key = "*" zeigt alle wieder."""
    if not isinstance(key, str) or u16len(key) > 300:
        return {"ok": False, "code": "invalid", "message": "Unknown event."}
    data = get_custom_events()
    items: dict[Any, Any] = {}
    for h in data["hidden"]:
        items.setdefault(set_key(h), h)
    if key == "*":
        items.clear()
    elif js_truthy(hidden):
        items.setdefault(set_key(key), key)
    else:
        items.pop(set_key(key), None)
    data["hidden"] = list(items.values())[-2000:]
    _write_json(CUSTOM_EVENTS, data)
    return {"ok": True}


def set_slot_choice(module_id: Any = UNDEF, key: Any = UNDEF, on: Any = UNDEF) -> dict[str, Any]:
    """Wahltermin („Übung Mo 12:00 oder Mi 17:45“) als eigenen markieren bzw. wieder abwählen (main.js: Boolean(on))."""
    if not isinstance(module_id, str) or not module_id.startswith("mod-") or not isinstance(key, str) or u16len(key) > 80:
        return {"ok": False, "code": "invalid", "message": "Unknown class."}
    cfg = load_config()
    cfg["slotChoices"] = js_or(cfg.get("slotChoices"), {})
    items: dict[Any, Any] = {}
    for k in js_or(cfg["slotChoices"].get(module_id), []):
        items.setdefault(set_key(k), k)
    if js_truthy(on):
        items.setdefault(set_key(key), key)
    else:
        items.pop(set_key(key), None)
    if items:
        cfg["slotChoices"][module_id] = list(items.values())
    else:
        cfg["slotChoices"].pop(module_id, None)
    _save_config(cfg)
    return {"ok": True}


# ------------------------------------------------------------------ Kalender-Abos


def get_calendars() -> list[dict[str, Any]]:
    cfg = load_config()
    status = nullish(js_get(read_json(CALENDAR_EVENTS, {"calendars": []}), "calendars"), [])
    out = []
    for c in js_or(cfg.get("calendars"), []):
        cid = js_get(c, "id")
        st = next((s for s in status if js_eq(js_get(s, "id"), cid)), None)
        out.append(drop_undef({
            "id": cid,
            "name": js_get(c, "name"),
            "url": js_get(c, "url"),
            "ok": st.get("ok", UNDEF) if st is not None else None,
            "error": nullish(js_get(st, "error"), None),
            "count": nullish(js_get(st, "count"), 0),
        }))
    return js_json(out)


def _to_base36(n: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while True:
        n, r = divmod(n, 36)
        out = digits[r] + out
        if n == 0:
            return out


def save_calendar(url: str, name: Any) -> str:
    cfg = load_config()
    cfg["calendars"] = js_or(cfg.get("calendars"), [])
    cid = f"cal-{_to_base36(now_ms())}"
    cfg["calendars"].append({"id": cid, "url": url, "name": u16slice(js_trim(js_str(js_or(name, ""))), 0, 40) or "Calendar"})
    _save_config(cfg)
    return cid


def _refresh_calendars() -> None:
    """Helfer-Befehl `calendars` im selben Prozess (Fehler je Kalender stehen in calendar-events.json)."""
    try:
        from ..calendars import refresh
        from ..sync import DATA_LOCK

        with DATA_LOCK:  # iPad: Abruf-Nachlauf schreibt calendar-events.json im selben Prozess
            refresh()
    except Exception as e:  # noqa: BLE001 – wie runHelper in Node: Fehler ändern die Antwort nicht
        log_detail("calendars", e)


def add_calendar(url: Any = UNDEF, name: Any = UNDEF) -> dict[str, Any]:
    """Handler studi:addCalendar in main.js: Link prüfen (calendar-test), speichern, Kalender neu laden."""
    if not isinstance(url, str) or u16len(url) > 2000:
        return {"ok": False, "code": "invalid", "message": "Paste a calendar link."}
    from ..calendars import fetch, parse

    try:
        try:
            events = parse(fetch(js_trim(url)))
        except Exception as e:  # noqa: BLE001 – wie cmd_calendar_test
            raise AppError("invalid", str(e) or "This link did not work.") from None
    except AppError as e:
        return {"ok": False, "code": e.code, "message": e.message}
    save_calendar(js_trim(url), name)
    _refresh_calendars()
    return {"ok": True, "count": len(events)}


def remove_calendar(cid: Any = UNDEF) -> dict[str, Any]:
    cfg = load_config()
    cfg["calendars"] = [c for c in js_or(cfg.get("calendars"), []) if not js_eq(js_get(c, "id"), cid)]
    _save_config(cfg)
    _refresh_calendars()
    return {"ok": True}


# ------------------------------------------------------------------ KI-Fristen (nur einlesen)


def deadline_id(course_id: Any, title: str, day: str) -> str:
    """Gleiche Regel wie deadlineId() in web/src/lib/desktop.ts und ai-deadlines.js."""
    norm = jsre(r"\s+").sub(" ", js_trim(unicodedata.normalize("NFC", title)).lower())
    return f"{js_str(course_id)}|{norm}|{day}"


_AI_DAY = jsre(r"^\d{4}-\d{2}-\d{2}$")
_AI_TIME = jsre(r"^\d{1,2}:\d{2}$")


def ai_deadlines() -> list[dict[str, Any]]:
    """list() in ai-deadlines.js: KI-Fristen in der Form von DesktopDeadline (ohne done), ab 14 Tagen zurück."""
    cfg = load_config()
    selected = {c.get("id") for c in cfg["courses"] if js_truthy(c.get("selected"))}
    oldest = (datetime.fromtimestamp(now_ms() / 1000 - 14 * 86400, timezone.utc)).strftime("%Y-%m-%d")
    out = []
    files = js_get(read_json(AI_CACHE, {"files": {}}), "files")
    for entry in (files.values() if isinstance(files, dict) else []):
        course_id = js_get(entry, "courseId")
        if not js_str(course_id).startswith("mod-") and course_id not in selected:
            continue
        for d in nullish(js_get(entry, "deadlines"), []):
            datum = js_get(d, "datum")
            if not _test(_AI_DAY, datum) or js_str(datum) < oldest:
                continue
            uhrzeit = js_get(d, "uhrzeit")
            time = js_str(uhrzeit).rjust(5, "0") if js_truthy(uhrzeit) and _test(_AI_TIME, uhrzeit) else None
            art = js_get(d, "art")
            out.append(drop_undef({
                "id": deadline_id(course_id, d["titel"], datum),
                "courseId": course_id,
                "title": js_get(d, "titel"),
                "date": datum,
                "time": (f"by {time}" if art == "abgabe" else time) if time else "all day",
                "kind": art if art in ("termin", "klausur") else "abgabe",
                "category": "ai",
                "source": f"AI: {js_str(js_get(entry, 'fileName'))}",
                "start": f"{js_str(datum)}T{time if time is not None else '00:00'}:00",
                "url": None,
                "location": None,
                "file": js_get(entry, "path"),
                "evidence": js_get(d, "beleg"),
            }))
    return out


# ------------------------------------------------------------------ Alle Fristen

_NORM_TITLE = jsre(r"[^a-z0-9äöüß]+")
_NUMS = jsre(r"\d+")
_SLOT_TIME = jsre(r"^(\d{2}:\d{2})" + EN_DASH + r"(\d{2}:\d{2})$")
_SHORT_TIME = jsre(r"^\d{1,2}:\d{2}$")


def _norm_title(t: Any) -> str:
    return js_trim(_NORM_TITLE.sub(" ", js_str(js_or(t, "")).lower()))


def _same_number(a: Any, b: Any) -> bool:
    """Gleiche Nummern im Titel („Submission HW 4“ ↔ „Submit Homework 4 SystemModelling“); ohne Nummer nur, wenn beide keine haben."""
    na = [float(x) for x in _NUMS.findall(js_str(a))]
    nb = [float(x) for x in _NUMS.findall(js_str(b))]
    return all(n in nb for n in na) if na else len(nb) == 0


def _usable(lst: Any) -> list[dict[str, Any]]:
    """Kaputte oder halb geschriebene Dateien dürfen die Übersicht nicht leer lassen: nur brauchbare Einträge."""
    if not isinstance(lst, list):
        return []
    return [d for d in lst if isinstance(d, dict) and isinstance(d.get("date"), str) and isinstance(d.get("title"), str)]


def get_deadlines() -> dict[str, Any]:
    """Fristen/Termine aus allen Quellen, je mit Modul (moduleId) und abgehakt ja/nein:
      1. ILIAS-Kalender   2. Übungsblätter/Folien per Regeln   3. weitere Kalender (KLIPS …)   4. KI (gespeichert)
      5. Uni-Termine      6. Stundenplan aus Orga-Folien (nur, wenn zur selben Zeit nicht schon ein Termin da ist)
    Doppelte fallen weg: gleiche Id; dieselbe Abgabe/Klausur im selben Modul am selben Tag; gleicher Titel am selben Tag."""
    cfg = load_config()
    data = read_json(DEADLINES, {"updatedAt": None, "deadlines": []})
    done = set(get_done_deadlines())
    built = current_modules(cfg)
    modules, module_of_course = built["modules"], built["moduleOfCourse"]
    module_of = module_of_fn(module_of_course)

    external_raw = js_get(read_json(CALENDAR_EVENTS, {"events": []}), "events")
    external = [e for e in external_raw if isinstance(e, dict)] if isinstance(external_raw, list) else []
    from_calendars = []
    for e in external:
        m = match_module(e.get("title", UNDEF), modules)
        kind, time, end = e.get("kind", UNDEF), e.get("time", UNDEF), e.get("end", UNDEF)
        from_calendars.append(drop_undef({
            "id": f"cal|{js_str(e.get('uid', UNDEF))}",
            "courseId": m["mainCourseId"] if m else None,
            "moduleId": m["id"] if m else None,
            "title": e.get("title", UNDEF),
            "date": e.get("date", UNDEF),
            "time": f"by {js_str(time)}" if kind == "abgabe" and time != "all day" else f"{js_str(time)}{EN_DASH}{js_str(end)}" if js_truthy(end) else time,
            "kind": kind,
            "category": "calendar",
            "source": "Calendar",
            "start": e.get("start", UNDEF),
            "url": None,
            "location": e.get("location", UNDEF),
        }))

    ids: set[Any] = set()
    same_day: set[str] = set()
    kept_by_key: dict[str, dict[str, Any]] = {}  # Modul|Tag|Art → behaltene Frist
    all_: list[dict[str, Any]] = []
    terms_by_day: dict[str, list[dict[str, Any]]] = {}  # Modul|Tag → Termine (für den Abgleich mit dem Stundenplan)
    moodle = read_json(MOODLE_DEADLINES, {"updatedAt": None, "deadlines": []})
    moodle_ok = isinstance(moodle, dict)
    sources = [
        _usable(js_get(data, "deadlines")),
        _usable(moodle["deadlines"] if moodle_ok and "deadlines" in moodle else None),  # vor den Übungsblättern
        _usable(js_get(read_json(SHEET_DEADLINES, {"deadlines": []}), "deadlines")),
        _usable(from_calendars),
        _usable(ai_deadlines()),
        _usable(uni_dates()),
    ]
    for lst in sources:
        for d0 in lst:
            module_id = d0["moduleId"] if "moduleId" in d0 else nullish(module_of(d0.get("courseId", UNDEF)), None)
            d = {**d0, "moduleId": module_id}
            # wie backend.js: Moodle-Kurse ohne Modul je Kurs getrennt (nicht alle in „none“ mit den Uni-Terminen)
            course_str = js_str(d.get("courseId", UNDEF))
            scope = js_str(module_id) if module_id is not None and module_id is not UNDEF else (
                course_str if course_str.startswith("mdl-") else "none")
            kind = d.get("kind", UNDEF)
            kind_key = f"{scope}|{d['date']}|{js_str(kind)}" if kind != "termin" else None
            title_key = f"{scope}|{d['date']}|{_norm_title(d['title'])}"
            did = set_key(d.get("id", UNDEF))
            if did in ids or (kind_key and kind_key in same_day and d.get("category", UNDEF) != "exercise") or title_key in same_day:
                # Doppelte Frist aus dem Übungsblatt: Die ILIAS-Frist gewinnt, bekommt aber den Verweis auf das Blatt
                # („Open the sheet“, Abgabe neben dem Blatt in den Themenwochen), wenn die Nummer passt („Homework 3“).
                kept = kept_by_key.get(kind_key) if kind_key else None
                if js_truthy(d.get("file")) and kept and not js_truthy(kept.get("file")) and _same_number(kept.get("title", UNDEF), d["title"]):
                    kept["file"] = d["file"]
                continue
            ids.add(did)
            if kind_key:
                same_day.add(kind_key)
                kept_by_key[kind_key] = d
            same_day.add(title_key)
            all_.append(d)
            if kind != "abgabe":
                terms_by_day.setdefault(f"{scope}|{d['date']}", []).append(d)
    # Stundenplan zuletzt: ILIAS-Sitzungen und Kalender-Abos kennen Raum und Ausnahmen besser
    scheduled = schedule_for(cfg, modules, module_of_course)["events"]
    for ev in scheduled:
        if set_key(ev["id"]) in ids or overlaps(terms_by_day.get(f"{js_str(ev['moduleId'])}|{ev['date']}", []), ev):
            continue
        ids.add(set_key(ev["id"]))
        all_.append(ev)
    # ILIAS-Sitzungen haben oft nur einen Beginn („17:45“). Das Ende steht im Stundenplan (gleiches Modul, Wochentag, Beginn):
    # ohne das zeichnet der Kalender sie zu kurz.
    slot_end: dict[str, str] = {}
    for ev in scheduled:
        m = _SLOT_TIME.search(js_str(js_or(ev.get("time"), "")))
        if m:
            wd = js_weekday_of_iso(ev["date"])
            slot_end[f"{js_str(ev['moduleId'])}|{'NaN' if wd is None else wd}|{m.group(1)}"] = m.group(2)
    for d in all_:
        t = d.get("time", UNDEF)
        if d.get("kind", UNDEF) != "termin" or not _SHORT_TIME.search(js_str(js_or(t, ""))):
            continue
        start = js_str(t).rjust(5, "0")
        wd = js_weekday_of_iso(d["date"])
        end = slot_end.get(f"{js_str(d['moduleId'])}|{'NaN' if wd is None else wd}|{start}")
        if end:
            d["time"] = f"{start}{EN_DASH}{end}"
    all_.sort(key=lambda a: (collation_key(a["date"]), collation_key(js_str(a.get("start", UNDEF)))))
    updated = js_get(data, "updatedAt")
    ilias_updated = js_number(updated) * 1000 if js_truthy(updated) else None
    mu = moodle.get("updatedAt") if moodle_ok else None
    moodle_updated = (float(mu) * 1000 if isinstance(mu, (int, float)) and not isinstance(mu, bool)
                      and math.isfinite(float(mu)) and mu > 0 else None)  # wie Node: Zahl als double, nur endlich
    if moodle_updated is not None and moodle_updated.is_integer() and abs(moodle_updated) < 1e21:
        moodle_updated = int(moodle_updated)  # JSON.stringify schreibt ganze Zahlen bis 1e21 ohne Exponent
    return js_json({
        "updatedAt": moodle_updated if moodle_updated and (not js_truthy(ilias_updated) or moodle_updated > ilias_updated) else ilias_updated,
        # erledigt = von Hand abgehakt oder in Moodle abgegeben (deadlines-done.json bleibt unberührt)
        "deadlines": [{**d, "done": (isinstance(d.get("id"), str) and d["id"] in done) or d.get("submitted") is True}
                      for d in all_],
    })
