"""Port von desktop/lib/modules.js (Quelle der Wahrheit): ILIAS-Kurse, die zusammengehören, zu einem Modul
zusammenfassen – ohne KI, nur mit Regeln.

  „[WS26/27] Mathematik für Studierende der Informatik I“        ┐
  „[WS26/27] Mathematik für Studierende der Informatik I - Übung“├─ Modul „Mathe I“
  „Gruppe 05 WiSe 2026“ (Elternkurs laut ILIAS: die Übung)       ┘   Teile: Lecture, Exercises, Tutorial group 05

Dazu: Kurznamen („Grundlagen der Betriebswirtschaftslehre“ → „BWL“), Art jeder Datei (Lecture slides, Exercises,
Solutions …) und Termine aus fremden Kalendern einem Modul zuordnen.

Die Muster sind wörtlich aus der JS-Datei übernommen und laufen über jscompat.jsre (JS-Bedeutung von \\s, \\b, $ …).
"""

from __future__ import annotations

import unicodedata
from typing import Any

from .jscompat import UNDEF, collation_key, js_get, js_or, js_str, js_trim, js_trim_end, js_truthy, jsre, u16len, u16slice

__all__ = [
    "split_title",
    "group_label",
    "short_name",
    "build_modules",
    "category_of",
    "unit_number",
    "match_module",
    "norm_semester",
    "CATEGORY_ORDER",
    "CATEGORY_LABEL",
    "PHRASES",
    "STOP",
]

# ------------------------------------------------------------------ Titel zerlegen

SEMESTER_TAG = jsre(r"^\s*\[([^\]]{1,20})\]\s*")
SEASON = (
    r"WiSe|WS|SoSe|SS|Wintersemester|Sommersemester|Winter(?:\s+(?:term|semester))?"
    r"|Summer(?:\s+(?:term|semester))?|Fall|Spring|Autumn"
)
SEMESTER_WORDS = jsre(r"\s*[(,]?\s*\b(" + SEASON + r")\s*'?\d{2,4}(\s*[/_-]\s*\d{2,4})?\)?\s*$", "i")
# Semester vorn ohne Klammern (Moodle u. a.): „WS 26/27 Datenbanksysteme“, „SoSe 2027: Statistik II“, „Wintersemester 2026/27 – …“
SEMESTER_LEAD = jsre(r"^\s*(?:" + SEASON + r")\s*'?\d{2,4}(?:\s*[/_-]\s*\d{2,4})?\s*[-–:|]?\s*", "i")

_DIGITS = jsre(r"\d{2,4}")
_WORD_AE = jsre(r"[a-zäöü]+")
_WINTER = jsre(r"^(wise|ws|winter|fall|autumn)")
_SUMMER = jsre(r"^(sose|ss|sommer|summer|spring)")


def norm_semester(s: Any) -> str | None:
    """Semester vergleichbar machen: „[WS26/27]“, „WiSe 2026/27“, „Winter 2026“, „Fall 2026“ → „w26“; „SoSe26“ → „s26“."""
    if not js_truthy(s):
        return None
    t = js_str(s).lower()
    year = _DIGITS.search(t)
    word_m = _WORD_AE.search(t)
    word = word_m.group(0) if word_m else ""
    if not year or not word:
        return None
    season = "w" if _WINTER.search(word) else "s" if _SUMMER.search(word) else "?"
    return season + u16slice(year.group(0), -2)


PART_SUFFIX = jsre(
    r"\s*[-–:|]\s*(Übungen|Übung|Uebungen|Uebung|Exercises?|Tutorien|Tutorium|Tutorials?|Vorlesung|Lecture|Hausaufgaben|Homework|Praktikum|Lab)\s*$",
    "i",
)
PART_TRAILING_WORD = jsre(r"\s+(Übungen|Übung|Uebungen|Uebung|Exercises?|Tutorium|Tutorial)\s*$", "i")
PART_PREFIX = jsre(r"^(Tutorium|Tutorial|Übung|Uebung|Exercise|Vorlesung|Lecture|Praktikum)\s*[:\-–]\s*", "i")
# „Übungen zur Linearen Algebra I“, „Übung zu Analysis II“, „Tutorium zur …“, „Exercises for Software Engineering“
PART_PREFIX_TO = jsre(
    r"^(Übungen|Übung|Uebungen|Uebung|Tutorien|Tutorium|Tutorials?|Exercises?|Exercise class(?:es)?)\s+(?:zu[rm]?|for|to)\s+(?:(?:der|die|das|den|dem|des|the)\s+)?",
    "i",
)
_TAG_TAIL = jsre(r"[\s\-–:|]+$")
_EDGE = jsre(r"^[\s(,]+|[\s)]+$")
_P_LECTURE = jsre(r"^(vorlesung|lecture)")
_P_TUTORIAL = jsre(r"^(tutori)")
_P_LAB = jsre(r"^(praktikum|lab)")


def _part_label_from_word(word: str) -> str:
    w = word.lower()
    if _P_LECTURE.search(w):
        return "Lecture"
    if _P_TUTORIAL.search(w):
        return "Tutorial"
    if _P_LAB.search(w):
        return "Lab"
    return "Exercises"


def split_title(title: Any) -> dict[str, Any]:
    """„[WS26/27] Mathematik … I - Übung“ → {semester: "WS26/27", base: "Mathematik … I", part: "Exercises"}"""
    rest = js_trim(js_str(js_or(title, "")))
    semester: Any = None
    tag = SEMESTER_TAG.search(rest) or SEMESTER_LEAD.search(rest)
    if tag:
        g1 = tag.group(1) if tag.re.groups >= 1 else None
        semester = js_trim(_TAG_TAIL.sub("", g1 if js_truthy(g1) else tag.group(0), count=1))
        rest = u16slice(rest, u16len(tag.group(0)))
    part: Any = None
    pre = PART_PREFIX.search(rest) or PART_PREFIX_TO.search(rest)
    if pre:
        part = _part_label_from_word(pre.group(1))
        rest = u16slice(rest, u16len(pre.group(0)))

    # Semester hinten, auch vor dem Teil („Data Structures (Fall 2026) - Exercises“)
    def drop_semester() -> None:
        nonlocal rest, semester
        m = SEMESTER_WORDS.search(rest)
        if not m:
            return
        semester = semester if js_truthy(semester) else _EDGE.sub("", m.group(0))
        rest = js_trim(rest[: m.start()])

    drop_semester()
    suf = PART_SUFFIX.search(rest) or PART_TRAILING_WORD.search(rest)
    if suf and not js_truthy(part):
        part = _part_label_from_word(suf.group(1))
        rest = js_trim(rest[: suf.start()])
        drop_semester()
    return {"semester": semester, "base": rest or js_trim(js_str(title)), "part": part}


_COMBINING = jsre("[" + chr(0x300) + "-" + chr(0x36F) + "]")
_NON_ALNUM = jsre(r"[^a-z0-9]+")
_INFLECTED = jsre(r"e[nmrs]$")


def _key_of(semester: Any, base: str) -> str:
    """Gebeugte Endungen zählen beim Vergleich nicht („Übungen zur Linearen Algebra I“ ↔ „Lineare Algebra I“)."""
    t = _COMBINING.sub("", unicodedata.normalize("NFKD", base.lower()))
    words = js_trim(_NON_ALNUM.sub(" ", t)).split(" ")
    words = [w[:-1] if u16len(w) >= 5 and _INFLECTED.search(w) else w for w in words]
    return f"{js_str(js_or(semester, '')).lower()}|{' '.join(words)}"


_OLD_EXAMS = jsre(r"alt\s*klausur|old exams?", "i")
_GROUP = jsre(r"^(?:Übungs)?(?:gruppe|group|tutorium|tutorial)\s*0*(\d{1,3})\s*[:\-–]?\s*(.*)$", "i")


def group_label(title: Any) -> str:
    """Bezeichnung einer Übungsgruppe: „Gruppe 05 WiSe 2026“ → „Tutorial group 05“, „Gruppe 7: Do 12 Uhr“ → „Tutorial group 07 (Do 12 Uhr)“"""
    t = js_trim(SEMESTER_WORDS.sub("", js_str(js_or(title, "")), count=1))
    if _OLD_EXAMS.search(t):
        return "Old exams"
    m = _GROUP.search(t)
    if m:
        extra = js_trim(SEMESTER_WORDS.sub("", m.group(2), count=1))
        return f"Tutorial group {m.group(1).rjust(2, '0')}{f' ({extra})' if extra else ''}"
    return t


# ------------------------------------------------------------------ Kurznamen

PHRASES = [
    jsre(r"\s+(für|fuer)\s+(Studierende|Studenten)\s+(der|des|im)\s+\S+(\s+(?![IVX\d]+$)\S+)?(?=\s+[IVX\d]+$|$)", "i"),
    jsre(r"\s+(für|fuer)\s+(Informatiker|Wirtschaftsinformatiker|Wirtschaftswissenschaftler)(innen)?", "i"),
    jsre(r"\s+for\s+(students\s+of\s+)?(computer\s+science|economics|business)(\s+students)?", "i"),
    jsre(r"^(Grundlagen|Grundzüge)\s+(der|des|von)\s+", "i"),
    jsre(r"^Einführung\s+in\s+(die|das|den)\s+", "i"),
    jsre(r"^Einführung\s+in\s+", "i"),
    jsre(r"^Introduction\s+to\s+(the\s+)?", "i"),
    jsre(r"^Fundamentals\s+of\s+", "i"),
]
WORDS = [
    (jsre(r"Algorithmen und Datenstrukturen", "i"), "AlgoDat"),
    (jsre(r"Lineare Algebra", "i"), "LinA"),
    (jsre(r"Betriebswirtschaftslehre", "i"), "BWL"),
    (jsre(r"Volkswirtschaftslehre", "i"), "VWL"),
    (jsre(r"Wirtschaftsinformatik", "i"), "WI"),
    (jsre(r"Mathematik", "i"), "Mathe"),
    (jsre(r"Mathematics", "i"), "Math"),
    (jsre(r"Wahrscheinlichkeitstheorie", "i"), "Stochastik"),
]
STOP = {"und", "and", "der", "die", "das", "des", "of", "for", "the", "in", "für", "im", "zur", "zum", "mit", "with", "a", "an", "to", "von"}
ROMAN = jsre(r"^(I|II|III|IV|V|VI|\d+)$")
_WS_SPLIT = jsre(r"\s+")


def _acronym(name: str) -> str | None:
    words = [w for w in _WS_SPLIT.split(name) if w]
    tail = ""
    if ROMAN.search(words[-1] if words else ""):
        tail = f" {words.pop()}"
    letters = [w[0].upper() for w in words if w.lower() not in STOP and w[:1].isalpha()]
    return "".join(letters) + tail if len(letters) >= 3 else None  # erst ab 3 Wörtern verständlich


def _truncate_words(n: str, mx: int) -> str:
    if u16len(n) <= mx:
        return n
    cut = u16slice(n, 0, mx - 1)
    at = cut.rfind(" ")
    at_u16 = u16len(cut[:at]) if at >= 0 else -1
    return f"{js_trim_end(cut[:at] if at_u16 > mx * 0.5 else cut)}…"


_FILE_ACR = jsre(r"^([A-Za-z]{2,5})(?=[_\- ]|\d)")
_TWO_UPPER = jsre(r"[A-Z]{2}")


def _file_acronym(file_names: list[str]) -> str | None:
    """Häufigstes Kürzel vorne in Dateinamen („ISM_WS26_27_VL08…“ → „ISM“), wenn es eindeutig ist."""
    counts: dict[str, int] = {}
    for n in file_names:
        m = _FILE_ACR.search(n)
        if m and _TWO_UPPER.search(m.group(1)):
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    if not counts:
        return None
    best = sorted(counts.items(), key=lambda kv: -kv[1])[0]  # stabil: bei Gleichstand das erste
    return best[0].upper() if best[1] >= 3 and best[1] >= len(file_names) * 0.3 else None


_SPACED_DASH = jsre(r"\s+-\s+")
_DASH_SPACE = jsre(r"-\s+")
_MULTI_WS = jsre(r"\s{2,}")


def short_name(base: str, file_names: list[str] | None = None) -> str:
    """Kurzname fürs Menü/Wochenstreifen (≤ 22 Zeichen), nur mit Regeln."""
    file_names = file_names or []
    n = base
    for p in PHRASES:
        n = js_trim(p.sub("", n, count=1))
    for rx, short in WORDS:
        n = rx.sub(lambda _m, s=short: s, n, count=1)
    n = js_trim(_MULTI_WS.sub(" ", _DASH_SPACE.sub("-", _SPACED_DASH.sub(" ", n)))) or base
    if u16len(n) <= 22:
        return n
    fa = _file_acronym(file_names)
    if fa and u16len(fa) >= 2:
        return fa
    ac = _acronym(n)
    if ac and u16len(ac) <= 10:
        return ac
    return _truncate_words(n, 22)


# ------------------------------------------------------------------ Module bilden

_PART_ORDER = {"Lecture": 0, "Exercises": 1, "Tutorial": 2, "Lab": 3}


def build_modules(
    courses: list[dict[str, Any]],
    custom: dict[str, Any] | None = None,
    file_names_by_course: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """buildModules(): → {"modules": [...], "moduleOfCourse": {kursId: modulId}} (dict in Map-Reihenfolge).

    courses: [{id, kind: "crs"|"grp", refId, title, semester?, parent?}], custom: config.modules,
    file_names_by_course: Dateinamen je Kurs für Kürzel aus Dateinamen.
    """
    custom = custom if isinstance(custom, dict) else {}
    file_names_by_course = file_names_by_course or {}
    by_key: dict[str, dict[str, Any]] = {}
    module_of_course: dict[Any, str] = {}
    info: dict[Any, dict[str, Any]] = {}
    for c in courses:
        info[c.get("id")] = {**c, **split_title(c.get("title", UNDEF))}

    # 1. Kurse (crs) nach Grundname; verschiedene bekannte Semester trennen („[WS25/26] Mathe I“ ≠ „Mathe I (WiSe 2026/27)“),
    #    ein Kurs ohne Semester gehört zu dem einen bekannten („Introduction … (Winter 2026)“ + „Introduction … – Tutorials“)
    crs = [x for x in courses if x.get("kind") != "grp"]
    semes_of: dict[str, list[str]] = {}
    for c in crs:
        t = info[c.get("id")]
        base = _key_of("", t["base"])
        sem = norm_semester(t["semester"])
        lst = semes_of.setdefault(base, [])
        if sem and sem not in lst:
            lst.append(sem)
    for c in crs:
        t = info[c.get("id")]
        base = _key_of("", t["base"])
        known = semes_of[base]
        sem = norm_semester(t["semester"]) or (known[0] if len(known) == 1 else "?")
        key = f"{sem}{base}"
        if key not in by_key:
            by_key[key] = {"key": key, "base": t["base"], "semester": t["semester"], "parts": []}
        by_key[key]["parts"].append({"courseId": c.get("id"), "label": t["part"], "kind": "crs"})
        module_of_course[c.get("id")] = key
    # 2. Gruppen zum Modul ihres Elternkurses, sonst eigenes Modul
    for g in [x for x in courses if x.get("kind") == "grp"]:
        parent = g.get("parent")
        parent_key = module_of_course.get(parent) if js_truthy(parent) and isinstance(parent, str) else None
        if parent_key:
            by_key[parent_key]["parts"].append({"courseId": g.get("id"), "label": group_label(g.get("title", UNDEF)), "kind": "grp"})
            module_of_course[g.get("id")] = parent_key
        else:
            t = info[g.get("id")]
            key = f"grp|{js_str(g.get('id', UNDEF))}"
            by_key[key] = {"key": key, "base": t["base"], "semester": t["semester"], "parts": [{"courseId": g.get("id"), "label": None, "kind": "grp"}]}
            module_of_course[g.get("id")] = key

    modules: list[dict[str, Any]] = []
    for m in by_key.values():
        parts = m["parts"]
        # Hauptkurs: der ohne Zusatz („Lecture“), sonst der erste Kurs
        main = next((p for p in parts if p["kind"] == "crs" and not js_truthy(p["label"])), None) or next(
            (p for p in parts if p["kind"] == "crs"), None
        ) or parts[0]
        multi = len(parts) > 1
        for p in parts:
            if not js_truthy(p["label"]):
                p["label"] = "Lecture" if multi else "Course"
        parts.sort(key=lambda p: (_PART_ORDER.get(p["label"], 5), collation_key(p["label"])))
        mid = f"mod-{js_str(main['courseId'])}"
        files: list[str] = []
        for p in parts:
            files.extend(file_names_by_course.get(p["courseId"]) or [])
        auto = short_name(m["base"], files)
        sem = next((c.get("semester", UNDEF) for c in courses if c.get("id") == main["courseId"]), UNDEF)
        cm = js_get(custom, mid)
        cname = js_get(cm, "name")
        modules.append({
            "id": mid,
            "fullName": m["base"],
            "autoName": auto,
            "name": cname if js_truthy(cname) else auto,
            "renamed": js_truthy(cname),
            "color": js_or(js_get(cm, "color"), None),
            "semesterTag": m["semester"],
            "semester": "past" if sem == "past" else "current" if sem == "current" else "unknown",
            "mainCourseId": main["courseId"],
            "parts": parts,
        })
    # Gleiche Kurznamen im selben Semester unterscheiden (z. B. zwei „Mathe“): vollen Namen nehmen.
    for sem in ("current", "past", "unknown"):
        same: dict[str, list[dict[str, Any]]] = {}
        for m in modules:
            if m["semester"] == sem and not m["renamed"]:
                same.setdefault(m["autoName"], []).append(m)
        for lst in same.values():
            if len(lst) < 2:
                continue
            for m in lst:
                m["name"] = m["autoName"] = _truncate_words(m["fullName"], 26)
    moc: dict[Any, Any] = {}
    for c in module_of_course:
        moc[c] = next((m["id"] for m in modules if any(p["courseId"] == c for p in m["parts"])), None)
    return {"modules": modules, "moduleOfCourse": moc}


# ------------------------------------------------------------------ Art einer Datei

CATEGORIES = [
    ("solutions", "Solutions", jsre(r"(l(?:ö|oe|o)sung(?!s?(?:verfahren|menge|ans[aä]tz|strategie|raum|methode))|solution|musterlös|answers?(?![a-z]))", "i")),
    ("exams", "Exams", jsre(r"(alt\s*klausur|probeklausur|klausur|exam|prüfung|pruefung)", "i")),
    ("selfstudy", "Self-study", jsre(r"(selbststudium|selbstlern|self.?study)", "i")),
    ("readings", "Readings", jsre(r"(begleittext|literatur|reading|paper|artikel|reader)", "i")),
    ("exercises", "Exercises", jsre(r"(übung|uebung|ubung|exercise|blatt|sheet|homework|hausaufgabe|assignment|aufgabe|tutori|\bhw\s?\d|_ub\d|\bub\d|ü\s?\d|praktikum|\blab\b|fall)", "i")),
    ("lectures", "Lecture slides", jsre(r"(vorlesung|lecture|folien|slides|\bvl\s?\d|_vl\d|skript|script|mitschrift|kapitel|chapter|\bv\d{1,2}[_\s])", "i")),
    ("info", "Info", jsre(r"(orga|allgemein|general|syllabus|grundlegende|information|hinweis|überblick|overview|einführung)", "i")),
]
VIDEO = jsre(r"\.(mp4|mov|m4v|avi|mkv|webm)$", "i")
CATEGORY_ORDER = ["lectures", "exercises", "solutions", "readings", "selfstudy", "exams", "info", "recordings", "other"]
CATEGORY_LABEL = {**{cid: label for cid, label, _ in CATEGORIES}, "recordings": "Recordings", "other": "Other"}
_SELFSTUDY = next(rx for cid, _, rx in CATEGORIES if cid == "selfstudy")
_TUTORIAL_LABEL = jsre(r"^Tutorial")


def category_of(file_name: str, folder_path: str, part_label: Any = None) -> str:
    """Art einer Datei aus Dateiname (zuerst) und Ordnerpfad; part_label hilft bei Übungskursen."""
    if VIDEO.search(file_name):
        return "recordings"
    for cid, _, rx in CATEGORIES:
        if not rx.search(file_name):
            continue
        # „Über interne Informationen berichten“ im Ordner Selbststudium ist eine Lerneinheit, keine Kurs-Info
        if cid == "info" and _SELFSTUDY.search(folder_path):
            return "selfstudy"
        return cid
    for cid, _, rx in CATEGORIES:
        if rx.search(folder_path):
            return cid
    if part_label == "Exercises" or _TUTORIAL_LABEL.search(js_str(js_or(part_label, ""))):
        return "exercises"
    if part_label == "Lecture":
        return "lectures"
    return "other"


_UNIT_WEEK = jsre(r"(?:woche|week|kw)\s*0*(\d{1,2})", "i")
_UNIT_NAME = jsre(r"(?:vl|v|lecture|vorlesung|kapitel|chapter|exercise|übung|uebung|ub|blatt|sheet|homework|hw|ha|aufgabe)[\s_\-]*0*(\d{1,2})(?!\d)", "i")
_UNIT_LEAD = jsre(r"^0*(\d{1,3})(?=[_\s\-.])")


def unit_number(file_name: str, folder_path: str) -> int | None:
    """Nummer zum Sortieren („Woche 3“, „VL08“, „Exercise04“, „Blatt 7“) – sonst None."""
    s = f"{folder_path}/{file_name}"
    m = _UNIT_WEEK.search(s) or _UNIT_NAME.search(file_name) or _UNIT_LEAD.search(file_name)
    return int(m.group(1)) if m else None


# ------------------------------------------------------------------ Fremde Termine zuordnen


def _norm(s: Any) -> str:
    t = _COMBINING.sub("", unicodedata.normalize("NFKD", js_str(js_or(s, "")).lower()))
    return js_trim(_NON_ALNUM.sub(" ", t))


def match_module(title: Any, modules: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Modul für einen Termin aus einem fremden Kalender (z. B. KLIPS): Name, Kurzname oder Kürzel im Titel."""
    t = f" {_norm(title)} "
    best = None
    best_score: float = 0
    for m in modules:
        # Auch die Zwischenform ohne Floskeln, aber unabgekürzt („Mathematik I“)
        plain = m["fullName"]
        for p in PHRASES:
            plain = js_trim(p.sub("", plain, count=1))
        names = [_norm(x) for x in (m["fullName"], m["autoName"], m["name"], plain) if js_truthy(x)]
        score: float = 0
        for n in names:
            if u16len(n) >= 3 and f" {n} " in t:
                score = max(score, u16len(n) + 10)
        # Wortüberlappung mit dem vollen Namen (mind. 2 bedeutungstragende Wörter)
        words = [w for w in _norm(m["fullName"]).split(" ") if u16len(w) > 3 and w not in STOP]
        hits = sum(1 for w in words if f" {w} " in t)
        if words and hits >= min(2, len(words)):
            score = max(score, hits * 3 + (5 if hits == len(words) else 0))
        if m["semester"] == "current":
            score += 0.5
        if score > best_score:
            best_score = score
            best = m
    return best if best_score >= 3 else None
