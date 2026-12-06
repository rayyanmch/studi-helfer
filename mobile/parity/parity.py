"""Paritätstest Node ↔ Python für die iPad-Fassung (studi_sync.appapi). Aufruf über run.sh.

Arbeitet nur auf Kopien in einem Temp-Ordner: Datenordner per rsync, ~/Uni als APFS-Klon (cp -c, kostet keinen Platz).
Das echte ~/Uni wird nur gelesen (Lesetests), geschrieben wird nur in Klonen.

Prüft:
  lesen      getFiles, getDeadlines, getCustomEvents, getDoneDeadlines, getCalendars, currentModules
             auf drei Datenständen: echt (Kopie), reich (künstliche KI-Fristen, Kalender, Erledigt …), leer
  rein       modules.js, schedule.js, uni-dates.js, localeCompare mit echten und ausgedachten Eingaben
  einrichten listCourses (ohne ILIAS, Kursliste aus config.json), mit und ohne gespeicherte Auswahl
  schreiben  je Szenario zwei Klone: Node-Funktionen auf dem einen, Python-Funktionen auf dem anderen, danach
             Rückgaben, Dateien (config.json, custom-events.json …) und Ordnerbaum vergleichen
  live       nur mit PARITY_LIVE=1: listCourses einmal echt bei ILIAS (Passwort aus dem Schlüsselbund)

Zeitstempel (Date.now) werden zu <NOW_MS>/<NOW_S> normalisiert, Pfade der Klone zu <ROOT>; sonst muss alles exakt
gleich sein, auch Schlüsselreihenfolge und int/float.
"""

from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PY = sys.executable
PY_SIDE = os.environ.get("PARITY_PY") or PY  # Python für py_dump.py (z. B. 3.14 wie auf dem iPad)
NODE = os.environ.get("NODE", "node")
REAL_DATA = Path.home() / "Library" / "Application Support" / "Studi-Helfer"
SRC_DATA = Path(os.environ.get("PARITY_DATA") or REAL_DATA)
EXCLUDES = ["Electron", "google-token.bin", "unimail.json", "learnmods*", "logs", "versions", "mensa-thumbs", "study", "GPU*", "Graphite*", "*.tmp"]
VERBOSE = os.environ.get("PARITY_VERBOSE") == "1"

results: list[tuple[str, bool, str]] = []
T0 = int(time.time() * 1000)


# ------------------------------------------------------------------ Hilfen


def run(cmd: list[str], data_dir: Path, timeout: int = 600) -> Any:
    env = {**os.environ, "STUDI_DATA_DIR": str(data_dir), "PYTHONUNBUFFERED": "1"}
    env.pop("ORDO_PLATFORM", None)
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout, cwd=str(HERE))
    if p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} … fehlgeschlagen ({p.returncode}):\n{p.stderr[-3000:]}")
    if VERBOSE and p.stderr.strip():
        print(p.stderr[-2000:], file=sys.stderr)
    return json.loads(p.stdout)


def node(mode: str, data_dir: Path, arg: str | None = None) -> Any:
    return run([NODE, str(HERE / "node_dump.js"), mode, *([arg] if arg else [])], data_dir)


def py(mode: str, data_dir: Path, arg: str | None = None) -> Any:
    return run([PY_SIDE, str(HERE / "py_dump.py"), mode, *([arg] if arg else [])], data_dir)


def copy_data(dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    cmd = ["rsync", "-a"] + [f"--exclude={e}" for e in EXCLUDES] + [f"{SRC_DATA}/", f"{dst}/"]
    subprocess.run(cmd, check=True)


def clone_tree(src: Path, dst: Path) -> None:
    """APFS-Klon (sofort, kein Platz); sonst normale Kopie."""
    if subprocess.run(["cp", "-c", "-R", str(src), str(dst)], capture_output=True).returncode != 0:
        shutil.copytree(src, dst, symlinks=True)


def read_json(p: Path, fallback: Any = None) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def write_json(p: Path, data: Any) -> None:
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def set_target(data_dir: Path, target: Path) -> None:
    cfg = read_json(data_dir / "config.json", {})
    cfg["targetDir"] = str(target)
    write_json(data_dir / "config.json", cfg)


def b36(s: str) -> int | None:
    try:
        return int(s, 36)
    except ValueError:
        return None


def normalize(v: Any, roots: list[str], t1: int) -> Any:
    lo, hi = T0 - 600_000, t1 + 600_000
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, int) and lo <= v <= hi:
        return "<NOW_MS>"
    if isinstance(v, float) and lo / 1000 <= v <= hi / 1000:
        return "<NOW_S>"
    if isinstance(v, str):
        for r in roots:
            v = v.replace(r, "<ROOT>")

        def cal(m: re.Match[str]) -> str:
            n = b36(m.group(1))
            return "cal-<NOW>" if n is not None and lo <= n <= hi else m.group(0)

        return re.sub(r"cal-([0-9a-z]{6,10})\b", cal, v)
    if isinstance(v, list):
        return [normalize(x, roots, t1) for x in v]
    if isinstance(v, dict):
        return {normalize(k, roots, t1): normalize(x, roots, t1) for k, x in v.items()}
    return v


def diff(a: Any, b: Any, path: str = "$", out: list[str] | None = None, limit: int = 12) -> list[str]:
    """Unterschiede inkl. Schlüsselreihenfolge und int/float (a = Node, b = Python)."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float)) and type(a) is type(b)):
        out.append(f"{path}: Node {short(a)} ≠ Python {short(b)}")
        return out
    if isinstance(a, dict):
        if list(a.keys()) != list(b.keys()):
            if set(a.keys()) == set(b.keys()):
                out.append(f"{path}: Schlüsselreihenfolge Node {list(a.keys())} ≠ Python {list(b.keys())}")
            else:
                out.append(f"{path}: Schlüssel nur Node {sorted(set(a) - set(b))}, nur Python {sorted(set(b) - set(a))}")
        for k in a:
            if k in b:
                diff(a[k], b[k], f"{path}.{k}", out, limit)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append(f"{path}: Länge Node {len(a)} ≠ Python {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, f"{path}[{i}]", out, limit)
    elif a != b:
        out.append(f"{path}: Node {short(a)} ≠ Python {short(b)}")
    return out


def short(v: Any) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) < 160 else s[:157] + "…"


def check(name: str, a: Any, b: Any, detail: str = "") -> bool:
    d = diff(a, b)
    ok = not d
    results.append((name, ok, detail))
    print(f"{'OK  ' if ok else 'FAIL'} {name}{f'  ({detail})' if detail else ''}")
    for line in d:
        print(f"       {line}")
    return ok


def tree(root: Path) -> list[list[Any]]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        rel = os.path.relpath(dirpath, root)
        out.append([rel, "dir", None])
        for f in sorted(filenames):
            st = os.lstat(os.path.join(dirpath, f))
            out.append([os.path.join(rel, f), "file", st.st_size])
    return out


STATE_FILES = ["config.json", "custom-events.json", "deadlines-done.json", "seen.json", "calendar-events.json", "object-parents.json"]


def snapshot(data_dir: Path, uni: Path) -> dict[str, Any]:
    snap: dict[str, Any] = {}
    for f in STATE_FILES:
        p = data_dir / f
        snap[f] = read_json(p, "<fehlt>") if p.exists() else "<fehlt>"
    snap["schedule-set"] = (data_dir / "schedule-set").exists()
    snap["tree"] = tree(uni) if uni.exists() else "<fehlt>"
    return snap


# ------------------------------------------------------------------ Eingaben für die reinen Funktionen

SYNTH_TITLES = [
    "WS 26/27 Datenbanksysteme", "WS 26/27 Datenbanksysteme Übung", "SoSe 2027: Statistik II", "SoSe 2027: Statistik II - Übung",
    "Data Structures (Fall 2026)", "Data Structures (Fall 2026) - Exercises", "Wintersemester 2026/27 – Einführung in die Informatik",
    "Übung: Einführung in die Informatik (Wintersemester 2026/27)", "Übungen zur Linearen Algebra I", "Lineare Algebra I",
    "Tutorium zur Theoretischen Informatik", "Exercises for Software Engineering", "Introduction to Programming (Winter 2026)",
    "Introduction to Programming – Tutorials", "[SS27] Algorithmen und Datenstrukturen", "Algorithmen und Datenstrukturen Übungen",
    "Gruppe 7: Do 12 Uhr", "Übungsgruppe 3 SoSe 2027", "Group 12", "Tutorial 04: Mon 10:00", "Altklausuren Mathe",
    "Old exams collection", "Mathematics for Computer Science Students I", "Grundzüge der Volkswirtschaftslehre",
    "Einführung in das wissenschaftliche Arbeiten für Wirtschaftswissenschaftler", "Fundamentals of Business Administration and Management Accounting",
    "Mathematik für Studierende der Wirtschaftsinformatik II", "Wahrscheinlichkeitstheorie und Statistik", "  ", "",
    "[ ] Leer", "Praktikum: Rechnernetze", "Rechnernetze - Lab", "Vorlesung - Compilerbau", "Compilerbau Tutorial",
    "Höhere Mathematik für Ingenieure 1", "Introduction to the Theory of Computation and Formal Languages for Beginners", "Æsthetik œuvre Ørsted",
    "Kurs\twith\ttabs", "Sehr langer Kursname ohne Kürzel der einfach immer weiter geht", "x" * 60,
]
SYNTH_FILES = [
    "Lösungsverfahren lineare Gleichungen.pdf", "Musterlösung Blatt 5.pdf", "Answers-Sheet4.pdf", "HW2_answer_key.pdf", "VL_03.pdf",
    "v12_folien.pdf", "V3 Einleitung.pdf", "Übung 4 – Folien.pdf", "hw2.pdf", "Fall_Studie.pdf", "Fallstudie Lufthansa.pdf",
    "lecture-recording.mp4", "Probeklausur WS25.pdf", "Selbstlerneinheit 3.pdf", "Self-Study Unit 2.pdf", "Reader Kapitel 2.pdf",
    "Paper_Smith2020.pdf", "Organisatorisches.pdf", "Syllabus.pdf", "01_Introduction.pdf", "0101_Beweise.pdf", "uebung_1_rayyan.pdf",
    "Blatt07.pdf", "Sheet 10.pdf", "KW 43 Notizen.pdf", "Woche 3 - Zusammenfassung.pdf", "chapter-11.pdf", "ü3.pdf", "U3.pdf",
    "lab 2.pdf", "Lab_report.pdf", "label.pdf", "README", "archive.tar.gz", ".hidden.pdf", "a.", "Data.XLSX", "1.5 Übersicht.pdf",
]
SYNTH_STRINGS = [
    "a", "A", "ä", "Ä", "a\N{COMBINING DIAERESIS}", "ab", "aB", "Ab", "AB", "à", "á", "â", "ã", "å", "æ", "Æ", "ß", "ss", "SS", "ẞ", "st", "ø", "o", "ö", "oe", "œ",
    "ł", "l", "đ", "ı", "i", "ŋ", "þ", "z", "μ", "Ω", "ж", "中", "😀", "a b", "a\xa0b", "a\tb", "a  b", "a-b", "a–b", "a—b", "a_b", "a.b",
    "a,b", "a;b", "a:b", "a!b", "a?b", "a'b", "a\"b", "a(b", "a)b", "a[b", "a{b", "a@b", "a*b", "a/b", "a\\b", "a&b", "a#b", "a%b", "a`b",
    "a^b", "a+b", "a<b", "a=b", ">", "a|b", "a~b", "a$b", "a€b", "a§b", "a°b", "a©b", "a1", "a01", "a001", "a2", "a10", "a1.5", "a1,5", "a²",
    "½", "1", "01", "10", "9", "x9y", "x10y", "x09y", "file 2", "file1", "file1a", "file2", "file02", "File2", "file10", "", " ", "-", "_",
    "Übung 1", "Uebung 1", "Ubung 1", "übung 10", "Übung 2", "2026-11-16T10:00:00+01:00", "2026-11-16T10:00:00", "2026-11-16T09:30:00",
    "2026-11-16", "null", "undefined", "a\xadb", "a\N{ZERO WIDTH SPACE}b", "ab\N{COMBINING ACUTE ACCENT}", "a\N{COMBINING ACUTE ACCENT}b", "Ⅻ", "ﬁle", "file", "Ａ",
]


def walk_files(root: Path) -> list[tuple[str, str]]:
    out = []
    if not root.exists():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        rel = os.path.relpath(dirpath, root)
        for f in sorted(filenames):
            if not f.startswith("."):
                out.append((f, "" if rel == "." else rel))
    return out


def with_parents(courses: list[dict[str, Any]], parents: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for c in courses:
        if c.get("kind") != "grp" or c.get("parent"):
            out.append(c)
            continue
        chain = [x for x in parents.get(f"grp/{c.get('refId')}", []) if x.startswith("crs-")]
        out.append({**c, "parent": chain[-1] if chain else None})
    return out


def build_cases(data_dir: Path, work: Path) -> Path:
    sys.path.insert(0, str(REPO / "services" / "ilias-sync"))
    os.environ["STUDI_DATA_DIR"] = str(data_dir)
    from studi_sync.appapi import modules as pm  # noqa: PLC0415 – nur für Eingaben (Module zum Zuordnen)

    cfg = read_json(data_dir / "config.json", {})
    parents = read_json(data_dir / "object-parents.json", {})
    target = Path(cfg.get("targetDir") or Path.home() / "Uni")
    courses = cfg.get("courses", [])
    eval_cases = []
    for f in sorted((REPO / "eval" / "cases").glob("*/*.json")):
        data = read_json(f, [])
        eval_cases.extend(data if isinstance(data, list) else [data])

    titles = [c["title"] for c in courses] + [c["title"] for e in eval_cases if e.get("algo") == "modules" for c in e["courses"]] + SYNTH_TITLES
    names_by_course: dict[str, list[str]] = {}
    files: list[list[Any]] = []
    for c in courses:
        if not c.get("folder"):
            continue
        found = walk_files(target / c["folder"])
        names_by_course[c["id"]] = [n for n, _ in found]
        for n, d in found:
            for part in ("Lecture", "Exercises", "Tutorial group 05", "Course", None):
                files.append([n, d, part])
    for e in eval_cases:
        if e.get("algo") == "doctype":
            for p in e["files"]:
                folder, _, name = p.rpartition("/")
                files.append([name, folder, e.get("part")])
    for n in SYNTH_FILES:
        for part in ("Exercises", "Lecture", None):
            files.append([n, "", part])
            files.append([n, "Selbststudium/Woche 2", part])
    files.append(["Über interne Informationen berichten.pdf", "Selbststudium", None])
    files.append(["Allgemeine Informationen.pdf", "Vorlesung", None])

    all_courses = with_parents(courses, parents)
    selected = [c for c in all_courses if c.get("selected")]
    sem_courses = [{**c, "semester": "current" if "[WS26/27]" in c["title"] or "2026" in c["title"] else "past"} for c in all_courses]
    module_sets = [
        {"courses": all_courses, "custom": cfg.get("modules") or {}, "fileNames": names_by_course},
        {"courses": selected, "custom": {}, "fileNames": {}},
        {"courses": sem_courses, "custom": {}, "fileNames": names_by_course},
        {"courses": selected, "custom": {f"mod-{selected[0]['id']}": {"name": "Eigen", "color": "teal"}, f"mod-{selected[-1]['id']}": {"color": ""}} if selected else {}, "fileNames": {}},
        {"courses": [{"id": "a", "kind": "crs", "title": "[WS26/27] Mathematik I", "semester": "current"},
                     {"id": "b", "kind": "crs", "title": "[WS26/27] Mathematik II", "semester": "current"},
                     {"id": "c", "kind": "crs", "title": "Mathematik für Informatiker I", "semester": "current"},
                     {"id": "d", "kind": "grp", "title": "Gruppe 3", "parent": "zz"},
                     {"id": "e", "kind": "grp", "title": "Gruppe 4", "parent": "a"},
                     {"id": "f", "kind": "grp", "title": "", "parent": "a"},
                     {"id": "g", "kind": "crs", "title": "Information Systems Management Extended Edition", "semester": "past"}],
         "custom": {}, "fileNames": {"g": ["ISM_VL01.pdf", "ISM_VL02.pdf", "ISM-Uebung.pdf", "Notes.pdf"]}},
    ]
    module_sets += [{"courses": e["courses"], "custom": {}, "fileNames": {}} for e in eval_cases if e.get("algo") == "modules"]

    short_with_files = [[pm.split_title(c["title"])["base"], names_by_course.get(c["id"], [])] for c in courses]
    short_with_files += [["Information Systems Management Extended", ["ISM_WS26_VL01.pdf", "ISM_WS26_VL02.pdf", "ISM_WS26_VL03.pdf", "x.pdf"]],
                         ["Advanced Topics in Very Long Course Names", ["AT_1.pdf", "AT_2.pdf", "BX_1.pdf", "BX_2.pdf", "AT3.pdf", "BX3.pdf"]]]

    match_modules = pm.build_modules(selected, cfg.get("modules") or {}, names_by_course)["modules"]
    match_titles = [
        "Mathematik I Vorlesung", "Mathe I Übung", "BWL Klausur", "Softwaretechnik", "Grundlagen der BWL", "Information Systems",
        "Visualisierung Übung", "ISM", "Party", "Mathematik für Studierende der Informatik I", "SE Meeting", "", "Betriebswirtschaftslehre Tutorium",
        "Information Systems Management – Vorlesung", "VISUALISIERUNG", "mathematik studierende", "Softwaretechnik Abgabe Blatt 5",
    ] + titles

    orga = read_json(data_dir / "orga-events.json", None)
    synth_orga = {
        "courses": {
            selected[0]["id"]: {
                "slots": [
                    {"type": "lecture", "weekday": 0, "start": "08:00", "end": "09:30", "room": "Aula", "group": None, "alternative": False, "key": "lecture|0|08:00|", "source": "x.pdf"},
                    {"type": "exercise", "weekday": 3, "start": "12:00", "end": "13:30", "group": 2, "alternative": True, "key": "exercise|3|12:00|2", "source": "ILIAS group"},
                    {"type": "exercise", "weekday": 3, "start": "14:00", "end": "15:30", "group": 5, "alternative": True, "key": "exercise|3|14:00|5"},
                    {"type": "tutorial", "weekday": 4, "start": "10:00", "end": "11:30", "mine": True, "key": "tutorial|4|10:00|"},
                    {"type": "seminar", "weekday": 2, "start": "16:00", "end": "17:30", "key": "seminar|2|16:00|"},
                    {"type": "weird", "weekday": 1, "start": "11:00", "end": "12:30", "key": "weird|1|11:00|"},
                    {"type": "lecture", "weekday": 0, "start": "08:00", "end": "09:30", "key": "lecture|0|08:00|"},
                ],
                "starts": {"lecture": "2026-10-20", "all": "2027-03-01"},
                "weekOffsets": {"tutorial": 3, "seminar": 2},
                "cancellations": [{"date": "2026-11-02", "type": "lecture"}, {"date": "2026-11-26", "start": "12:00"}, {"date": "2026-12-04"}],
                "extras": [{"date": "2026-12-01", "start": "18:00", "end": "20:00", "title": "Probeklausur", "room": None, "source": "y.pdf"},
                           {"date": "2025-01-01", "start": "10:00", "end": "11:00", "title": "Zu alt", "source": "y.pdf"},
                           {"date": "kaputt", "start": "10:00", "end": "11:00", "title": "Ohne Datum", "source": "y.pdf"}],
            },
            "unbekannt": {"slots": [{"type": "lecture", "weekday": 1, "start": "10:00", "end": "11:00", "key": "k"}]},
        },
        "myGroups": {selected[0]["id"]: 5},
    }
    schedule_cases = []
    for today in ("2026-11-30", "2026-10-01", "2027-01-15", "2027-02-20", "2027-05-10", "2026-08-15", "2028-02-10", "2027-07-20"):
        schedule_cases.append({"orga": orga, "cfg": cfg, "courses": selected, "custom": cfg.get("modules") or {}, "today": today})
        schedule_cases.append({"orga": synth_orga, "cfg": {"slotChoices": {f"mod-{selected[0]['id']}": ["exercise|3|12:00|2"]}}, "courses": selected, "custom": {}, "today": today})
    schedule_cases.append({"orga": None, "cfg": {}, "courses": selected, "custom": {}, "today": "2026-11-30"})

    overlaps = [
        [[{"start": "2026-11-16T10:00:00"}], {"start": "2026-11-16T10:30:00"}],
        [[{"start": "2026-11-16T10:00:00"}], {"start": "2026-11-16T10:46:00"}],
        [[{"start": "2026-11-16T10:00:00+01:00"}, {"start": None}], {"start": "2026-11-16T09:15:00"}],
        [[{"start": "2026-11-16"}, {}], {"start": "2026-11-16T09:15:00"}],
        [[{"start": "2026-11-16Tab:cd:00"}], {"start": "2026-11-16T09:15:00"}],
    ]

    paths = []
    names = []
    for c in courses:
        if c.get("folder"):
            for n, d in walk_files(target / c["folder"]):
                names.append(n)
                paths.append(str(target / c["folder"] / d / n))
    period_days = []
    d = date(2025, 1, 1)
    while d <= date(2028, 12, 31):
        period_days.append(d.isoformat())
        d += timedelta(days=5)
    cases = {
        "titles": titles,
        "shortWithFiles": short_with_files,
        "moduleSets": module_sets,
        "files": files,
        "matchTitles": match_titles,
        "matchModules": match_modules,
        "periodDays": period_days,
        "closedYears": list(range(2024, 2032)),
        "schedule": schedule_cases,
        "overlaps": overlaps,
        "collation": [
            {"strings": names, "numeric": True},
            {"strings": names, "numeric": False},
            {"strings": paths, "numeric": False},
            {"strings": SYNTH_STRINGS, "numeric": True},
            {"strings": SYNTH_STRINGS, "numeric": False},
        ],
    }
    out = work / "cases.json"
    out.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    return out


# ------------------------------------------------------------------ Datenstände


def prep_rich(data_dir: Path) -> None:
    """Künstliche Daten für Wege, die die echten Daten nicht abdecken (KI-Fristen, Kalender, Erledigt, Credits …)."""
    cfg = read_json(data_dir / "config.json", {})
    sel = [c["id"] for c in cfg.get("courses", []) if c.get("selected")]
    today = date.today()

    def day(n: int) -> str:
        return (today + timedelta(days=n)).isoformat()

    write_json(data_dir / "ai-deadlines.json", {"files": {
        "h1": {"courseId": sel[0], "path": "/x/Blatt 3.pdf", "fileName": "Blatt 3.pdf", "analyzedAt": 1, "deadlines": [
            {"titel": "  Abgabe   Blatt 3 ", "datum": day(3), "uhrzeit": "9:00", "art": "abgabe", "beleg": "Abgabe bis …"},
            {"titel": "Klausur", "datum": day(40), "uhrzeit": None, "art": "klausur"},
            {"titel": "Alt", "datum": day(-30), "art": "abgabe"},
            {"titel": "Kaputt", "datum": "2026-1-1", "art": "abgabe"},
            {"titel": "Termin X", "datum": day(5), "uhrzeit": "14:15", "art": "termin", "beleg": None},
            {"titel": "Seltsam", "datum": day(6), "uhrzeit": "25:99x", "art": "foo"}]},
        "h2": {"courseId": "crs-999", "path": "/x/y.pdf", "fileName": "y.pdf", "deadlines": [{"titel": "Fremd", "datum": day(2), "art": "abgabe"}]},
        "h3": {"courseId": f"mod-{sel[1]}", "fileName": "z.pdf", "deadlines": [{"titel": "Modul-Frist", "datum": day(4), "uhrzeit": "23:59", "art": "abgabe"}]},
        "h4": {"courseId": sel[2], "fileName": "e.pdf", "error": "no_key", "deadlines": []},
    }})
    write_json(data_dir / "deadlines-done.json", {"done": {"uni|2027S-fee": 1, f"{sel[0]}|abgabe blatt 3|{day(3)}": 2, "gibt-es-nicht": 3}})
    write_json(data_dir / "calendar-events.json", {"updatedAt": 1796050074.25, "calendars": [
        {"id": "cal-a", "name": "KLIPS", "ok": True, "error": None, "count": 4},
        {"id": "cal-b", "name": "Kaputt", "ok": False, "error": "The address returned an error (404). Check the link.", "count": 0}],
        "events": [
            {"uid": "u1@1", "title": "Mathematik für Studierende der Informatik I", "date": day(1), "time": "12:00", "end": "13:30", "kind": "termin", "start": f"{day(1)}T12:00:00+01:00", "location": "Hörsaal II"},
            {"uid": "u2@1", "title": "BWL Klausur", "date": day(20), "time": "all day", "end": None, "kind": "klausur", "start": f"{day(20)}T00:00:00+01:00", "location": None},
            {"uid": "u3@1", "title": "Abgabe Softwaretechnik HW 4", "date": day(2), "time": "10:00", "end": None, "kind": "abgabe", "start": f"{day(2)}T10:00:00+01:00"},
            {"uid": "u4@1", "title": "Geburtstag", "date": day(3), "time": "all day", "end": None, "kind": "termin", "start": f"{day(3)}T00:00:00+01:00", "location": None},
            {"uid": "u5@1", "title": "Visualisierung Übung", "date": day(0), "time": "16:00", "end": "17:30", "kind": "termin", "start": f"{day(0)}T16:00:00+01:00", "location": "Raum 1"},
            {"uid": "u6@1", "title": "ohne Datum", "time": "10:00", "kind": "termin"},
            None, "kaputt"]})
    cfg["calendars"] = [{"id": "cal-a", "url": "https://example.org/a.ics", "name": "KLIPS"}, {"id": "cal-c", "url": "https://example.org/c.ics", "name": "Neu"}, {"url": "x", "name": "ohne Id"}]
    cfg["modules"] = {f"mod-{sel[0]}": {"name": "Betriebswirtschaft", "color": "rose"}, f"mod-{sel[1]}": {"color": "teal"}}
    write_json(data_dir / "config.json", cfg)
    ce = read_json(data_dir / "custom-events.json", {"events": [], "hidden": []})
    ce["events"].append({"id": "ev-weekdays2", "title": "Zahl", "weekdays": [1.0, 2], "date": day(1), "start": "10:00", "end": "11:00", "repeat": "weekly"})
    write_json(data_dir / "custom-events.json", ce)
    # ILIAS-Sitzung ohne Ende + doppelte Blatt-Frist (Datei-Verweis, gleiche Nummer)
    dl = read_json(data_dir / "deadlines.json", {"updatedAt": None, "deadlines": []})
    dl["deadlines"] += [
        {"id": "sess-x", "courseId": sel[0], "title": "Vorlesung", "date": day(7), "time": "9:30", "kind": "termin", "category": "session", "start": f"{day(7)}T09:30:00+01:00", "url": None, "location": "Aula"},
        {"id": "dup-1", "courseId": sel[0], "title": "Homework 7", "date": day(8), "time": "by 10:00", "kind": "abgabe", "category": "exercise", "start": f"{day(8)}T10:00:00+01:00", "url": None, "location": None},
        {"id": "kaputt-1", "courseId": sel[0], "title": 5, "date": day(8)},
        {"id": "kaputt-2", "courseId": sel[0], "title": "ohne Datum"},
    ]
    write_json(data_dir / "deadlines.json", dl)
    sh = read_json(data_dir / "sheet-deadlines.json", {"deadlines": []})
    sh["deadlines"] += [
        {"id": "dup-2", "courseId": sel[0], "title": "Submit Homework 7", "date": day(8), "time": "by 10:00", "kind": "abgabe", "category": "sheet", "start": f"{day(8)}T10:00:00", "url": None, "location": None, "file": "/x/Homework 7.pdf"},
        {"id": "dup-3", "courseId": sel[0], "title": "vorlesung", "date": day(7), "time": "9:30", "kind": "termin", "category": "sheet", "start": f"{day(7)}T09:30:00"},
    ]
    write_json(data_dir / "sheet-deadlines.json", sh)


# ------------------------------------------------------------------ Szenarien zum Schreiben


def scenarios(cfg: dict[str, Any], files_payload: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    sel = [c for c in cfg["courses"] if c.get("selected")]
    ids = [f["id"] for m in files_payload for folder in m["folders"] for f in folder["files"]][:6]
    mods = [m["id"] for m in files_payload]
    multi = next((m["id"] for m in files_payload if len(m["parts"]) > 1), mods[0])
    single = next((m["id"] for m in files_payload if len(m["parts"]) == 1), mods[0])
    other = next(m["id"] for m in files_payload if m["id"] not in (multi, single))
    other_name = next(m["name"] for m in files_payload if m["id"] not in (multi, single, other))
    slot_mod = next((m["id"] for m in files_payload if m["slots"]), mods[0])
    slot_keys = [s["key"] for m in files_payload if m["id"] == slot_mod for s in m["slots"]]
    today = date.today()
    setup_courses = []
    for i, c in enumerate(cfg["courses"]):
        c2 = {k: c.get(k) for k in ("id", "kind", "refId", "title", "selected", "videos")}
        c2["semester"] = ["current", "past", "unknown", "bogus", None][i % 5]
        c2["parent"] = ["crs-6999276", "grp-1", None, 5][i % 4]
        if c["id"] == "grp-7100284":
            c2["selected"] = True
        if c["id"] == "crs-6996789":
            c2["selected"] = False
        setup_courses.append(c2)
    setup_courses += [
        {"id": "crs-123", "kind": "crs", "refId": 123, "title": "[WS26/27] Neuer Kurs: Teil 1/2", "selected": 1, "videos": "ja"},
        {"id": "crs-124", "kind": "weird", "refId": "124", "title": "[WS26/27] Neuer Kurs: Teil 1/2", "selected": True},
        {"id": "crs-125", "kind": "crs", "refId": "999", "title": "Falsche refId", "selected": True},
        {"id": "xyz-1", "kind": "crs", "refId": "1", "title": "Falsche Id", "selected": True},
        {"id": "grp-126", "kind": "grp", "refId": "126", "title": " ..Punkte am Rand.. ", "selected": False},
    ]
    long_key = "k" * 301

    def ns(dt: datetime, extra_ns: int = 0) -> int:
        return int(dt.timestamp()) * 1_000_000_000 + extra_ns

    now = datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    files_prep = {
        "uni:BWL/Test/alt 2025.pdf": {"size": 2560, "mtime_ns": ns(datetime(2025, 3, 4, 10, 0).astimezone())},
        "uni:BWL/Test/gestern.pdf": {"size": 2_359_296, "mtime_ns": ns(midnight - timedelta(minutes=1))},
        "uni:BWL/Test/heute frueh.DOCX": {"size": 1023, "mtime_ns": ns(midnight + timedelta(minutes=1))},
        "uni:BWL/Test/morgen.zip": {"size": 3 * 1024**3 + 1, "mtime_ns": ns(midnight + timedelta(days=1, hours=13))},
        "uni:BWL/Test/rundung.7z": {"size": 1536, "mtime_ns": ns(datetime(2026, 6, 1, 12, 0).astimezone(), 999_600_000)},
        "uni:BWL/Test/rundung2.pdf": {"size": 512, "mtime_ns": ns(datetime(2026, 6, 1, 12, 0).astimezone(), 499_999_999)},
        "uni:BWL/Test/U\N{COMBINING DIAERESIS}bung_Lo\N{COMBINING DIAERESIS}sung 3.pdf": {"size": 10},
        "uni:BWL/Test/Übung 10.pdf": {"size": 11},
        "uni:BWL/Test/übung 2.pdf": {"size": 12},
        "uni:BWL/Test/.versteckt.pdf": {"size": 13},
        "uni:BWL/Test/link.pdf": {"link": "Übung 10.pdf"},
        "uni:BWL/Test/ordnerlink": {"link": "."},
        "uni:BWL/.versteckter Ordner/a.pdf": {"size": 1},
        "uni:Mathe I/Exercises/Doppelt/Blatt 9.pdf": {"size": 777},
        "uni:Mathe I/Tutorial group 05/Doppelt/blatt 9.pdf": {"size": 777},
        "uni:Mathe I/Tutorial group 05/Doppelt/Blatt 9b.pdf": {"size": 778},
    }
    return {
        "dateien": {
            "prep": files_prep,
            "steps": [["getFiles", []], ["markSeen", [["crs-6999750:Test/gestern.pdf"]]], ["getFiles", []]],
        },
        "gesehen": {
            "prep": {"seen.json": {"seen": {"alt:eintrag": 1000, "null:eintrag": None, "neu:eintrag": T0 - 1000}}},
            "steps": [["markSeen", [ids[:3] + [5, None]]], ["markSeen", ["kein Array"]], ["markSeen", []], ["getFiles", []]],
        },
        "erledigt": {
            "steps": [["setDeadlineDone", ["uni|2027S-fee", True]], ["setDeadlineDone", ["uni|2027S-lectures-start", 1]],
                      ["setDeadlineDone", ["uni|2027S-fee", False]], ["setDeadlineDone", ["", True]], ["setDeadlineDone", ["x" * 301, True]],
                      ["setDeadlineDone", ["abc", "ja"]], ["setDeadlineDone", [42, True]], ["setDeadlineDone", ["leer"]],
                      ["getDoneDeadlines", []], ["getDeadlines", []]],
        },
        # Fristen aus Moodle (moodle-deadlines.json, ergänzt im Moodle-Loop R19): Reihenfolge vor den Übungsblättern,
        # erledigt = abgehakt oder abgegeben, Doppel per Id und Modul|Tag|Art, kaputte Einträge, jüngerer Stand
        "moodle-fristen": {
            "prep": {
                "config+": MOODLE_ON,  # seit R32 liest getDeadlines moodle-deadlines.json nur mit Schalter an
                "moodle-deadlines.json": {"updatedAt": T0 / 1000 + 5, "deadlines": [
                    moodle_entry(today, 3, "Blatt 1", "abgabe", "exercise", "by 10:00", submitted=True),
                    moodle_entry(today, 5, "Klausur ADS", "klausur", "session", "10:00–12:00", location="Hörsaal A1"),
                    moodle_entry(today, 5, "Zwischentest Kapitel 1", "klausur", "exercise", "08:00–09:00"),
                    moodle_entry(today, 3, "Blatt 1", "abgabe", "exercise", "by 10:00"),  # gleiche Id: erster bleibt
                    moodle_entry(today, 7, "Blatt 2", "abgabe", "exercise", "by midnight", submitted="ja"),
                    moodle_entry(today, 9, "Lerngruppe", "termin", "session", "14:00"),
                    "kein Objekt", {"title": "ohne Datum"}, {"date": "2026-12-01", "title": 7},
                ]},
                "sheet-deadlines.json": {"deadlines": [
                    {"id": "sheet|mdl-86|blatt1", "courseId": "mdl-86", "title": "Submission Blatt 1",
                     "date": (today + timedelta(days=3)).isoformat(), "time": "by 10:00", "kind": "abgabe",
                     "category": "sheet", "source": "Übungsblatt: Blatt01.pdf", "file": "Woche 3/Blatt01.pdf",
                     "start": (today + timedelta(days=3)).isoformat() + "T10:00:00"},
                ]},
            },
            "steps": [["getDeadlines", []],
                      ["setDeadlineDone", [moodle_id(today, 3, "Blatt 1"), False]],
                      ["setDeadlineDone", [moodle_id(today, 9, "Lerngruppe"), True]],
                      ["getDoneDeadlines", []], ["getDeadlines", []]],
        },
        # zwei Moodle-Kurse ohne Modul: gleiche Titel am selben Tag, Klausuren, Abgabe am Tag des Semesterbeitrags
        # (Uni-Termin) dürfen sich nicht verdrängen; sehr große Zahl als Stand (Prüfer R19)
        "moodle-zwei-kurse": {
            "prep": {"config+": MOODLE_ON, "moodle-deadlines.json": {"updatedAt": 9007199254740993, "deadlines": [
                moodle_entry(today, 4, "Übungsblatt 5", "abgabe", "exercise", "by 10:00"),
                {**moodle_entry(today, 4, "Übungsblatt 5", "abgabe", "exercise", "by 10:00"),
                 "id": f"mdl-90|übungsblatt 5|{(today + timedelta(days=4)).isoformat()}", "courseId": "mdl-90"},
                moodle_entry(today, 6, "Klausur Analysis", "klausur", "session", "09:00–11:00"),
                {**moodle_entry(today, 6, "Klausur Statistik", "klausur", "session", "12:00–14:00"),
                 "id": f"mdl-90|klausur statistik|{(today + timedelta(days=6)).isoformat()}", "courseId": "mdl-90"},
                {**moodle_entry(today, 0, "Hausarbeit", "abgabe", "exercise", "by 12:00"),
                 "id": "mdl-86|hausarbeit|2027-02-15", "date": "2027-02-15", "start": "2027-02-15T12:00:00+01:00"},
            ]}},
            "steps": [["getDeadlines", []]],
        },
        "moodle-kaputt": {
            "prep": {"config+": MOODLE_ON, "moodle-deadlines.json": [{"date": "2026-12-01", "title": "in einer Liste"}]},
            "steps": [["getDeadlines", []]],
        },
        "moodle-kaputt-2": {
            "prep": {"config+": MOODLE_ON, "moodle-deadlines.json": {"updatedAt": "gestern", "deadlines": "keine Liste"}},
            "steps": [["getDeadlines", []]],
        },
        "moodle-schalter-aus": {
            # R32: ohne Schalter liest getDeadlines moodle-deadlines.json nicht
            "prep": {"moodle-deadlines.json": {"updatedAt": T0 / 1000 + 5, "deadlines": [
                moodle_entry(today, 3, "Blatt 1", "abgabe", "exercise", "by 10:00")]}},
            "steps": [["getDeadlines", []]],
        },
        "wahltermine": {
            "steps": [["setSlotChoice", [slot_mod, slot_keys[-1], True]], ["setSlotChoice", [slot_mod, slot_keys[0], False]],
                      ["setSlotChoice", ["crs-1", "x", True]], ["setSlotChoice", [slot_mod, "k" * 81, True]],
                      ["setSlotChoice", [slot_mod, slot_keys[1], 0]], ["setSlotChoice", [slot_mod, slot_keys[1], "1"]],
                      ["setSlotChoice", ["mod-neu", "a", True]], ["setSlotChoice", ["mod-neu", "a", False]],
                      ["getFiles", []], ["getDeadlines", []]],
        },
        "termine": {
            "steps": [
                ["saveCustomEvent", [{"id": "ev-neu1234", "title": "  Lerngruppe\tMathe\n ", "moduleId": mods[0], "color": "rose", "kind": "abgabe",
                                      "date": (today + timedelta(days=2)).isoformat(), "start": "14:00", "end": "13:00", "location": "Bib", "notes": "x" * 1200,
                                      "repeat": "biweekly", "weekdays": [1, 1, 2.0, 7, "3", -1, 6], "until": "2027-02-01", "skipHolidays": False,
                                      "exceptions": ["2026-12-01", "kaputt", 5]}]],
                ["saveCustomEvent", [{"id": "ev-mwpruwftloim", "title": "", "date": "2026-11-26", "start": "10:00", "end": "11:30", "color": "pink",
                                      "kind": "party", "repeat": "yearly", "moduleId": "m" * 61, "extra": "weg"}]],
                ["saveCustomEvent", [{"id": "EV-GROSS", "date": "2026-11-26"}]],
                ["saveCustomEvent", [{"id": "ev-kaputt1", "date": "26.11.2026"}]],
                ["saveCustomEvent", [None]],
                ["deleteCustomEvent", ["ev-mwprvcladgpa"]], ["deleteCustomEvent", [12345]],
                ["setEventHidden", ["orga|test|serie", True]], ["setEventHidden", ["x", 1]], ["setEventHidden", ["x", False]],
                ["setEventHidden", [long_key, True]], ["setEventHidden", [7, True]],
                ["getCustomEvents", []], ["getDeadlines", []],
                ["setEventHidden", ["*", True]], ["getCustomEvents", []],
            ],
        },
        "farbe": {
            "steps": [["setModuleColor", [mods[0], "teal"]], ["setModuleColor", [mods[1], "pink"]], ["setModuleColor", [mods[1], "plum"]],
                      ["setModuleColor", [mods[1]]], ["setModuleColor", ["x", "blue"]], ["getFiles", []]],
        },
        "umbenennen": {
            "steps": [["renameModule", [multi, "  Mathe   Eins  "]], ["getFiles", []], ["renameModule", [single, 5]],
                      ["renameModule", [single, "Betriebs/wirt:schaft\tTeil 1 und noch ein sehr langer Name dahinter"]],
                      ["renameModule", [other, other_name]], ["renameModule", [multi, ""]], ["renameModule", ["bad", "x"]],
                      ["getFiles", []], ["getDeadlines", []]],
        },
        "umbenennen-waehrend-abruf": {
            "prep": {"state.json": {"running": True, "pid": 1, "startedAt": 1}},
            "steps": [["renameModule", [multi, "Mathe Eins"]], ["getFiles", []]],
        },
        "einrichten": {
            "steps": [["saveSetup", [{"courses": setup_courses}]], ["getFiles", []], ["getDeadlines", []],
                      ["saveSetup", [None]], ["saveSetup", [{"courses": "x"}]], ["saveSetup", [{"targetDir": "relativ/Uni", "courses": []}]]],
        },
        "einrichten-moodle": {
            # Weiche Teil 2c (R28): ILIAS speichern lässt Moodle stehen, Moodle speichern lässt ILIAS stehen
            "prep": {"config+": {"moodle": MOODLE_ACCOUNT, "courses": cfg["courses"] + MOODLE_SAVED}},
            "steps": [["saveSetup", [{"courses": setup_courses}]], ["getFiles", []],
                      ["saveSetup", [{"source": "moodle", "courses": moodle_setup(cfg)}]], ["getFiles", []],
                      ["saveSetup", [{"source": "Moodle", "courses": []}]], ["saveSetup", [{"source": "moodle", "courses": "x"}]]],
        },
        "moodle-konto": {
            # R29: Konto anmelden (gleich / anders), abmelden, Kursliste für die Einrichtung
            "prep": {"config+": {"moodle": MOODLE_ACCOUNT, "courses": cfg["courses"] + MOODLE_SAVED}},
            "steps": [["moodleCoursesPayload", [MOODLE_RAW]],
                      ["moodleLoginApply", [{"url": MOODLE_ACCOUNT["url"], "username": "student1", "login": "password"}]],
                      ["moodleLogoutApply", []], ["moodleCoursesPayload", [MOODLE_RAW]],
                      ["moodleLoginApply", [{"url": MOODLE_ACCOUNT["url"], "username": "student2", "login": "password"}]],
                      ["moodleCoursesPayload", [MOODLE_RAW]], ["getFiles", []]],
        },
        "einrichten-moodle-aus": {
            "prep": {"config+": {"courses": cfg["courses"] + MOODLE_SAVED}},
            "steps": [["saveSetup", [{"source": "moodle", "courses": moodle_setup(cfg)}]], ["saveSetup", [{"courses": setup_courses[:4]}]],
                      ["getFiles", []]],
        },
        "einrichten-moodle-ohne-konto": {
            "prep": {"config+": {"moodle": {"enabled": True}}},
            "steps": [["saveSetup", [{"source": "moodle", "courses": moodle_setup(cfg)}]]],
        },
        "einrichten-erstmals": {
            "prep": {"-schedule-set": True},
            "steps": [["saveSetup", [{"targetDir": "<ROOT>/Uni2", "courses": setup_courses[:6]}]], ["getFiles", []]],
        },
        "kalender": {
            "steps": [["addCalendar", ["<ICS>", "  KLIPS Stundenplan mit sehr langem Namen über vierzig Zeichen  "]],
                      ["addCalendar", ["ftp://example.org/x.ics", "x"]], ["addCalendar", ["<ICS404>", "x"]], ["addCalendar", [123, "x"]],
                      ["addCalendar", ["<NOTICS>", ""]],
                      ["getCalendars", []], ["getDeadlines", []], ["removeFirstCalendar", []], ["getCalendars", []], ["removeCalendar", ["gibt-es-nicht"]]],
        },
    }


MOODLE_ACCOUNT = {"enabled": True, "url": "https://moodle.example.org", "username": "student1", "login": "password"}
MOODLE_ON = {"moodle": {"enabled": True}}  # Schalter an (config.json), für die Fälle „moodle-…“
MOODLE_SAVED = [
    {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "Analysis", "folder": "Analysis",
     "semester": "current", "parent": None, "selected": True},
    {"id": "mdl-90", "source": "moodle", "kind": "crs", "refId": "90", "title": "Statistik", "folder": "Statistik",
     "parent": None, "selected": False},
]

MOODLE_RAW = [  # Kursliste wie moodle-courses (studi_sync/moodle/courses.py)
    {"id": "mdl-86", "kind": "crs", "refId": "86", "title": "Analysis", "semester": "current", "parent": None,
     "suggested": True, "source": "moodle"},
    {"id": "mdl-90", "kind": "crs", "refId": "90", "title": "Statistik", "semester": "past", "parent": None,
     "suggested": False, "source": "moodle"},
    {"id": "mdl-95", "kind": "crs", "refId": "95", "title": "Analysis - Übung", "semester": "current", "parent": None,
     "suggested": True, "source": "moodle"},
]


def moodle_setup(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Moodle-Kursliste für saveSetup: gleichnamig zu ILIAS-Ordnern (Zusatz), gültig, ungültig, fremde Quelle."""
    first = next(c for c in cfg["courses"] if c.get("folder"))
    return [
        {"id": "mdl-86", "refId": "86", "title": "Analysis neu", "selected": False, "semester": "past"},
        {"id": "mdl-91", "refId": 91, "title": first["folder"], "selected": True, "semester": "current"},
        {"id": "mdl-92", "refId": "92", "title": first["folder"].split("/")[0].upper(), "selected": 1},
        {"id": "mdl-007", "refId": "007", "title": "Null vorn", "selected": True},
        {"id": "mdl-93", "refId": "94", "title": "Falsche refId", "selected": True},
        {"id": "crs-123", "refId": "123", "title": "ILIAS-Id", "selected": True},
    ]


def moodle_id(today: date, days: int, title: str) -> str:
    return f"mdl-86|{title.lower()}|{(today + timedelta(days=days)).isoformat()}"


def moodle_entry(today: date, days: int, title: str, kind: str, category: str, when: str, submitted: Any = False,
                 location: Any = None) -> dict[str, Any]:
    """Eintrag wie studi_sync/moodle/deadlines.py ihn schreibt (Kurs mdl-86, ohne Modul in der Konfiguration)."""
    day = (today + timedelta(days=days)).isoformat()
    return {"id": moodle_id(today, days, title), "courseId": "mdl-86", "title": title, "date": day, "time": when,
            "kind": kind, "category": category, "source": "Moodle", "start": f"{day}T10:00:00+01:00",
            "url": "https://moodle.example.org/course/view.php?id=86", "location": location, "submitted": submitted}


ICS_TEMPLATE = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Ordo Paritätstest//DE
BEGIN:VEVENT
UID:math-1
DTSTART;TZID=Europe/Berlin:{d0}T121500
DTEND;TZID=Europe/Berlin:{d0}T134500
RRULE:FREQ=WEEKLY;COUNT=6
SUMMARY:Mathematik für Studierende der Informatik I
LOCATION:Hörsaal II Physik
END:VEVENT
BEGIN:VEVENT
UID:bwl-exam
DTSTART;VALUE=DATE:{d20}
SUMMARY:BWL Klausur
END:VEVENT
BEGIN:VEVENT
UID:se-hw
DTSTART:{d2}T090000Z
SUMMARY:Softwaretechnik Abgabe Blatt 5
END:VEVENT
BEGIN:VEVENT
UID:vis
DTSTART;TZID=Europe/Berlin:{d1}T160000
DTEND;TZID=Europe/Berlin:{d1}T173000
SUMMARY:Visualisierung Übung
LOCATION:Raum 1\\, Gebäude 2
END:VEVENT
BEGIN:VEVENT
UID:party
DTSTART;TZID=Europe/Berlin:{d3}T200000
SUMMARY:Party
END:VEVENT
END:VCALENDAR
"""


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass


def start_server(directory: Path) -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = lambda *a, **k: _Quiet(*a, directory=str(directory), **k)  # noqa: E731
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def make_file(p: Path, spec: dict[str, Any]) -> None:
    """Testdatei im Uni-Klon: Größe (sparse), Änderungszeit in ns, oder symbolischer Link."""
    p.parent.mkdir(parents=True, exist_ok=True)
    if "link" in spec:
        p.symlink_to(spec["link"])
        return
    with open(p, "wb") as f:
        f.truncate(spec.get("size", 0))
    if "mtime_ns" in spec:
        os.utime(p, ns=(spec["mtime_ns"], spec["mtime_ns"]))


def subst(obj: Any, mapping: dict[str, str]) -> Any:
    if isinstance(obj, str):
        for k, v in mapping.items():
            obj = obj.replace(k, v)
        return obj
    if isinstance(obj, list):
        return [subst(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: subst(v, mapping) for k, v in obj.items()}
    return obj


def run_scenario(name: str, sc: dict[str, Any], base: Path, work: Path, urls: dict[str, str]) -> None:
    sides = {}
    for side in ("node", "py"):
        root = work / f"s-{name}-{side}"
        clone_tree(base, root)
        set_target(root / "data", root / "Uni")
        for f, content in (sc.get("prep") or {}).items():
            if f.startswith("uni:"):
                make_file(root / "Uni" / f[4:], content)
            elif f.startswith("-"):
                (root / "data" / f[1:]).unlink(missing_ok=True)
            elif f == "config+":  # Felder in config.json ergänzen (nach set_target, targetDir bleibt)
                merged = read_json(root / "data" / "config.json", {})
                merged.update(content)
                write_json(root / "data" / "config.json", merged)
            else:
                write_json(root / "data" / f, content)
        steps = subst(sc["steps"], {"<ROOT>": str(root), **urls})
        step_file = root / "steps.json"
        step_file.write_text(json.dumps(steps, ensure_ascii=False), encoding="utf-8")
        res = (node if side == "node" else py)("scenario", root / "data", str(step_file))
        sides[side] = (root, res)
    t1 = int(time.time() * 1000) + 1000
    roots = [str(sides["node"][0]), str(sides["py"][0])]
    ok = True
    for i, step in enumerate(sc["steps"]):
        a = normalize(sides["node"][1][i], roots, t1)
        b = normalize(sides["py"][1][i], roots, t1)
        s = short(a)
        ok &= check(f"schreiben/{name}/{i + 1} {step[0]}", a, b, s if len(s) <= 70 else "")
    sa = normalize(snapshot(sides["node"][0] / "data", sides["node"][0] / "Uni"), roots, t1)
    sb = normalize(snapshot(sides["py"][0] / "data", sides["py"][0] / "Uni"), roots, t1)
    for k in sa:
        detail = f"{len(sa[k])} Einträge" if k == "tree" and isinstance(sa[k], list) else ""
        ok &= check(f"schreiben/{name}/Datei {k}", sa[k], sb[k], detail)
    if sides["node"][0].exists() and ok and os.environ.get("PARITY_KEEP") != "1":
        for side in sides.values():
            shutil.rmtree(side[0], ignore_errors=True)


# ------------------------------------------------------------------ Ablauf


def count_files(files_payload: Any) -> str:
    if not isinstance(files_payload, list):
        return ""
    return f"{len(files_payload)} Module, {sum(len(f['files']) for m in files_payload for f in m['folders'])} Dateien"


def read_checks(label: str, data_dir: Path) -> Any:
    a = node("read", data_dir)
    b = py("read", data_dir)
    details = {
        "getFiles": count_files(a.get("getFiles")),
        "getDeadlines": f"{len((a.get('getDeadlines') or {}).get('deadlines') or [])} Einträge",
        "getCustomEvents": f"{len((a.get('getCustomEvents') or {}).get('events') or [])} Termine",
        "getDoneDeadlines": f"{len(a.get('getDoneDeadlines') or [])} erledigt",
        "getCalendars": f"{len(a.get('getCalendars') or [])} Kalender",
        "currentModules": f"{len(a['currentModules']['modules'])} Module",
    }
    for k in a:
        check(f"lesen/{label}/{k}", a[k], b[k], details.get(k, ""))
    return a


def main() -> int:
    if not (SRC_DATA / "config.json").exists():
        print(f"Kein Datenordner mit config.json: {SRC_DATA}")
        return 2
    work = Path(tempfile.mkdtemp(prefix="ordo-parity-", dir=os.environ.get("TMPDIR")))
    print(f"Arbeitsordner: {work}")
    started = time.time()
    try:
        base = work / "base"
        copy_data(base / "data")
        assert (base / "data").resolve() != REAL_DATA.resolve()
        cfg = read_json(base / "data" / "config.json", {})
        uni = Path(cfg.get("targetDir") or Path.home() / "Uni")

        # 1. Lesen: echte Daten (Kopie; Zielordner = echtes ~/Uni, nur lesen)
        real = read_checks("echt", base / "data")

        # 2. Reine Funktionen
        cases = build_cases(base / "data", work)
        a, b = node("pure", base / "data", str(cases)), py("pure", base / "data", str(cases))
        sizes = json.loads(cases.read_text(encoding="utf-8"))
        info = {"splitTitle": f"{len(sizes['titles'])} Titel", "categoryOf": f"{len(sizes['files'])} Dateien", "unitNumber": f"{len(sizes['files'])} Dateien",
                "buildModules": f"{len(sizes['moduleSets'])} Kurslisten", "buildSchedule": f"{len(sizes['schedule'])} Fälle",
                "matchModule": f"{len(sizes['matchTitles'])} Titel", "lecturePeriod": f"{len(sizes['periodDays'])} Tage",
                "collation": f"{sum(len(c['strings']) for c in sizes['collation'])} Strings"}
        for k in a:
            check(f"rein/{k}", a[k], b[k], info.get(k, ""))

        # 3. Datenstand „reich“ und „leer“
        rich = work / "rich"
        clone_tree(base, rich)
        prep_rich(rich / "data")
        read_checks("reich", rich / "data")
        empty = work / "empty" / "data"
        empty.mkdir(parents=True)
        read_checks("leer", empty)
        write_json(empty / "config.json", {"username": "x", "courses": [{"id": "crs-1", "kind": "crs", "refId": "1", "title": "Ohne Ordner", "selected": True}], "targetDir": str(work / "empty" / "nichts")})
        read_checks("leer-mit-kurs", empty)

        # 4. listCourses ohne ILIAS: Kursliste aus config.json wie vom Helfer
        raw = [{"id": c["id"], "kind": c["kind"], "refId": c["refId"], "title": c["title"],
                "semester": "current" if "WS26/27" in c["title"] or "2026" in c["title"] else "past" if "[" in c["title"] else "unknown",
                "parent": None, "suggested": c["kind"] == "crs" and "WS26/27" in c["title"]} for c in cfg["courses"]]
        parents = read_json(base / "data" / "object-parents.json", {})
        raw = with_parents(raw, parents)
        raw_file = work / "raw-courses.json"
        raw_file.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        check("einrichten/listCourses", node("payload", base / "data", str(raw_file)), py("payload", base / "data", str(raw_file)), f"{len(raw)} Kurse")
        first = work / "first" / "data"
        clone_tree(base / "data", first)
        c2 = read_json(first / "config.json")
        c2["courses"] = []
        write_json(first / "config.json", c2)
        check("einrichten/listCourses-erstmals", node("payload", first, str(raw_file)), py("payload", first, str(raw_file)))
        c2["courses"] = MOODLE_SAVED  # nur Moodle-Kurse gespeichert: für ILIAS trotzdem die erste Einrichtung
        write_json(first / "config.json", c2)
        check("einrichten/listCourses-nur-moodle", node("payload", first, str(raw_file)), py("payload", first, str(raw_file)))

        # 5. Schreiben: je Szenario zwei Klone (Daten + Uni)
        if uni.exists():
            clone_tree(uni, base / "Uni")
        else:
            (base / "Uni").mkdir()
        ics_dir = work / "www"
        ics_dir.mkdir()
        today = date.today()
        ics = ICS_TEMPLATE.format(**{f"d{n}": (today + timedelta(days=n)).strftime("%Y%m%d") for n in (0, 1, 2, 3, 20)})
        (ics_dir / "test.ics").write_text(ics.replace("\n", "\r\n"), encoding="utf-8")
        (ics_dir / "kein.ics").write_text("<html>kein Kalender</html>", encoding="utf-8")
        srv, port = start_server(ics_dir)
        urls = {"<ICS404>": f"http://127.0.0.1:{port}/fehlt.ics", "<ICS>": f" http://127.0.0.1:{port}/test.ics ", "<NOTICS>": f"http://127.0.0.1:{port}/kein.ics"}
        try:
            for name, sc in scenarios(cfg, real["getFiles"]).items():
                run_scenario(name, sc, base, work, urls)
        finally:
            srv.shutdown()

        # 6. Live (optional): listCourses einmal echt bei ILIAS
        if os.environ.get("PARITY_LIVE") == "1":
            live = work / "live" / "data"
            clone_tree(base / "data", live)
            raw_live = work / "raw-live.json"
            b = py("live", live, str(raw_live))
            a = node("payload", live, str(raw_live))
            check("live/listCourses", a, b, f"ok={b.get('ok')}, {len(b.get('courses') or [])} Kurse, {len(b.get('modules') or [])} Module")
    except Exception as e:  # noqa: BLE001
        results.append(("Ablauf", False, str(e)))
        print(f"FAIL Ablauf: {e}")
    failed = [r for r in results if not r[1]]
    print()
    print(f"Paritätstest: {len(results) - len(failed)}/{len(results)} gleich ({time.time() - started:.0f} s)")
    if failed:
        print("Abweichungen: " + ", ".join(r[0] for r in failed))
        print(f"Kopien bleiben zum Nachsehen liegen: {work}")
        return 1
    if os.environ.get("PARITY_KEEP") != "1":
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
