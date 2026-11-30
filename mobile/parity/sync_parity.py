"""Paritätstest Node ↔ Python für den Abgleich (window.studi.sync) und Study ohne KI (window.studi.study).

Node: desktop/lib/sync-files.js + study.js (sync_node.js). Python: studi_sync/appapi/syncfiles.py + study.py
(sync_py.py, über appapi.call wie die native Schicht). Läuft über run.sh nach parity.py, nur mit ausgedachten Daten in
einem Temp-Ordner (Datenordner + Uni-Ordner), nie mit echten Daten. Kalender holen ist im Test ersetzt (kein Netz),
Hoch-/Herunterladen geht an einen lokalen Webserver.

Je Szenario zwei Klone desselben Ausgangsstands: Node-Schritte auf dem einen, Python auf dem anderen, danach Rückgaben,
alle Abgleich-Dateien, study/hashes.json, Uni-Ordnerbaum, Zahl der Kalender-Abrufe und hochgeladene Dateien vergleichen.
Normalisiert werden nur: Marken (<T>:Größe, die Größe bleibt), Pfade der Klone (<ROOT>), Date.now() (<NOW_MS>),
Änderungszeiten in hashes.json. Zum Schluss ein paar Prüfungen nur für Python (Lernzettel öffnen auf dem iPad).
"""

from __future__ import annotations

import hashlib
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
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PY_SIDE = os.environ.get("PARITY_PY") or sys.executable
NODE = os.environ.get("NODE", "node")
VERBOSE = os.environ.get("PARITY_VERBOSE") == "1"
T0 = int(time.time() * 1000)

sys.path.insert(0, str(HERE))
from parity import diff, short  # noqa: E402 – gleiche Vergleichsregeln wie der Haupttest

results: list[tuple[str, bool]] = []


def check(name: str, a: Any, b: Any, detail: str = "") -> bool:
    d = diff(a, b)
    results.append((name, not d))
    print(f"{'OK  ' if not d else 'FAIL'} {name}{f'  ({detail})' if detail else ''}")
    for line in d:
        print(f"       {line}")
    return not d


def expect(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, cond))
    print(f"{'OK  ' if cond else 'FAIL'} {name}{f'  ({detail})' if detail else ''}")


def day(offset: int) -> str:
    t = time.localtime(time.time() + offset * 86400)
    return f"{t.tm_year}-{t.tm_mon:02d}-{t.tm_mday:02d}"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(p: Path, data: Any, pretty: bool = True) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2 if pretty else None), encoding="utf-8")


def read_json(p: Path) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "<fehlt>"


# ------------------------------------------------------------------ Ausgangsstand (ausgedacht)

PDF1 = b"%PDF-1.4\n% Vorlesung 1\n" + b"x" * 200
PDF2 = b"%PDF-1.4\n% Blatt 1 (gescannt)\n" + b"y" * 120
TXT = b"Notizen zur Woche 1\n"
SHEET_OLD = b"%PDF-1.4\n% Lernzettel alt\n" + b"z" * 300
FIXTURE = b"%PDF-1.4\n% Lernzettel vom anderen Geraet\n" + b"w" * 500
EVIL = b"%PDF-1.4\n% ausserhalb\n"
DEV = "k3j9x0p2m1qa"


def build_base(root: Path) -> dict[str, Any]:
    data, uni = root / "data", root / "Uni"
    courses = [
        {"id": "crs-101", "kind": "crs", "refId": "101", "title": "[WS26/27] Mathematik für Studierende der Informatik I", "selected": True, "videos": False, "folder": "Mathe I/Lecture"},
        {"id": "crs-102", "kind": "crs", "refId": "102", "title": "[WS26/27] Mathematik für Studierende der Informatik I - Übung", "selected": True, "videos": False, "folder": "Mathe I/Exercises"},
        {"id": "crs-201", "kind": "crs", "refId": "201", "title": "[WS26/27] Softwaretechnik", "selected": True, "videos": False, "folder": "Softwaretechnik"},
    ]
    write_json(data / "config.json", {
        "username": "testuser", "targetDir": str(uni), "courses": courses,
        "schedule": {"enabled": False, "time": "07:00", "every": "daily"}, "notifications": True, "randomDelayMin": 15,
        "calendars": [{"id": "cal-abc123", "url": "https://example.org/a.ics", "name": "KLIPS"}],
    })
    (data / "schedule-set").write_text("")
    vl1 = uni / "Mathe I/Lecture/Woche 1/VL01.pdf"
    sheet1 = uni / "Mathe I/Exercises/Blatt01.pdf"
    notes = uni / "Softwaretechnik/notes.txt"
    for p, b in ((vl1, PDF1), (sheet1, PDF2), (notes, TXT)):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
    one_pager = uni / "Study sheets/Mathe I – Woche 1 – One-pager.pdf"
    one_pager.parent.mkdir(parents=True, exist_ok=True)
    one_pager.write_bytes(SHEET_OLD)
    evil = root / "other/evil.pdf"
    evil.parent.mkdir(parents=True, exist_ok=True)
    evil.write_bytes(EVIL)
    (root / "other/outside.pdf").write_bytes(PDF1)

    # Module wie sie die App bildet (Python-Port, im Haupttest gegen Node geprüft)
    os.environ["STUDI_DATA_DIR"] = str(data)
    sys.path.insert(0, str(REPO / "services" / "ilias-sync"))
    from studi_sync.appapi import files as pf  # noqa: PLC0415

    mods = {m["name"]: m["id"] for m in pf.current_modules()["modules"]}
    math_id = next(v for k, v in mods.items() if k.startswith("Mathe"))
    se_id = next(v for v in mods.values() if v != math_id)

    h1, h2 = sha(PDF1), sha(PDF2)
    write_json(data / "deadlines-done.json", {"done": {"crs-101|homework 1|2026-11-02": 1700000000000}})
    event = {"id": "ev-abcd1234", "title": "Lerngruppe", "moduleId": math_id, "color": "blue", "kind": "termin", "date": day(2), "start": "10:00", "end": "11:30",
             "location": "Bibliothek", "notes": "", "repeat": "none", "weekdays": [], "until": None, "skipHolidays": True, "exceptions": []}
    write_json(data / "custom-events.json", {"events": [event], "hidden": ["sess|mod-x|vorlesung|1|10:00"]})
    write_json(data / "seen.json", {"seen": {"crs-101:Woche 1/VL01.pdf": 1700000000000}})
    study = data / "study"
    analysis = {"name": "VL01.pdf", "at": 1795000000000, "model": "sonnet", "pages": 12, "partial": None, "math": False, "kind": "summary",
                "summary": "Mengen und Abbildungen.", "keyPoints": [{"text": "Menge", "page": 2}], "topics": ["Mengen"],
                "terms": [{"term": "Menge", "definition": "Zusammenfassung von Objekten.", "page": 2}], "formulas": [],
                "cards": [{"q": "Was ist eine Menge?", "a": "Eine Zusammenfassung.", "page": 2, "type": "definition", "steps": []},
                          {"q": "Was ist eine Abbildung?", "a": "Eine Zuordnung.", "page": 4, "type": "definition", "steps": []},
                          {"q": "Injektiv?", "a": "Verschiedene Urbilder, verschiedene Bilder.", "page": 6, "type": "concept", "steps": []}]}
    write_json(study / "analyses.json", {h1: analysis}, pretty=False)
    write_json(study / "unreadable.json", {h2: {"name": "Blatt01.pdf", "at": 1795000000000}}, pretty=False)
    write_json(study / "cards.json", {f"{h1[:16]}:0": {"box": 2, "reviews": 3, "due": day(-1)}, f"{h1[:16]}:2": {"box": 4, "reviews": 6, "due": day(5)}}, pretty=False)
    write_json(study / "log.json", {"days": {day(-1): 5, day(-2): 3}, "newDays": {day(-1): 2},
                                     "remote": {"abcdefghijkl": {"days": {day(0): 4, day(-3): 2}, "newDays": {day(0): 1}}}}, pretty=False)
    sheets = [
        {"id": "sheet-aaaa", "moduleId": math_id, "moduleName": "Mathe I", "createdAt": 1795000000000, "title": "Woche 1", "length": "short", "kind": "week",
         "files": [{"path": str(vl1), "name": "VL01.pdf"}], "pdf": str(one_pager)},
        {"id": "sheet-bbbb", "moduleId": math_id, "moduleName": "Mathe I", "createdAt": 1794000000000, "title": "Woche 2", "length": "normal", "kind": "week", "files": []},
        {"id": "sheet-cccc", "moduleId": se_id, "moduleName": "SE", "createdAt": 1793000000000, "title": "Entwurfsmuster", "length": "study", "kind": "study", "files": [],
         "pdf": str(evil)},
    ]
    write_json(study / "sheets.json", {"sheets": sheets}, pretty=False)
    write_json(study / "glossary.json", {math_id: {"custom": [{"id": "g1", "kind": "term", "term": "Bijektion", "definition": "injektiv und surjektiv", "note": "", "at": 1795000000000}],
                                                   "edits": {"term:menge": {"hidden": True}}}}, pretty=False)
    hints = [["w1", ["Mengen", "Abbildungen"]]]
    sig = hashlib.sha1(json.dumps(hints, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    write_json(study / "week-titles.json", {math_id: {"sig": sig, "titles": {"w1": "Mengen und Abbildungen"}, "at": 1795000000000}}, pretty=False)
    return {"math": math_id, "se": se_id, "h1": h1, "h2": h2, "vl1": str(vl1), "sheet1": str(sheet1), "notes": str(notes),
            "outside": str(root / "other/outside.pdf"), "hints": hints}


# ------------------------------------------------------------------ Szenarien

SYNC_FILES = ["deadlines-done.json", "custom-events.json", "seen.json", "config.json", "study/cards.json", "study/log.json",
              "study/analyses.json", "study/sheets.json", "study/glossary.json", "study/week-titles.json"]


def P(file: str, *ops: dict[str, Any]) -> list[Any]:  # noqa: N802
    return ["sync.patch", [file, list(ops)]]


def scenarios(ctx: dict[str, Any]) -> dict[str, list[Any]]:
    m, se, h1 = ctx["math"], ctx["se"], ctx["h1"]
    card0, card1, card2 = f"{h1[:16]}:0", f"{h1[:16]}:1", f"{h1[:16]}:2"
    ev = {"id": "ev-new00001", "title": "  Tutor\u0007ium  ", "moduleId": se, "color": "purple", "kind": "abgabe", "date": day(3), "start": "14:00", "end": "13:00",
          "repeat": "weekly", "weekdays": [1, 1, 3, 9, 2.5], "exceptions": ["2026-12-24", "kaputt"], "skipHolidays": False, "notes": "x" * 1200}
    old_day = day(-450)
    return {
        "lesen": [["sync.stamps", []], *[["sync.read", [f]] for f in SYNC_FILES], ["sync.read", ["nope.json"]], ["sync.read", [5]],
                  ["sync.read", ["../config.json"]], ["sync.patch", ["nope.json", []]], ["sync.patch", ["seen.json", "kein-array"]]],
        "erledigt": [
            P("deadlines-done.json",
              {"op": "set", "path": ["done", "crs-201|submit 2|2026-12-03"], "value": 1796000000000},
              {"op": "set", "path": ["done", "a"], "value": "jetzt"}, {"op": "set", "path": ["done", "b"], "value": -1},
              {"op": "set", "path": ["done", "c"], "value": 1.5}, {"op": "set", "path": ["done", "d"], "value": True},
              {"op": "del", "path": ["done", "crs-101|homework 1|2026-11-02"]}, {"op": "del", "path": ["done", "gibt-es-nicht"]},
              {"op": "set", "path": ["x", "y"], "value": 1}, {"op": "set", "path": ["done", "a", "b"], "value": 1},
              {"op": "set", "path": ["done", "k" * 301], "value": 1}, {"op": "set", "path": ["done", "__proto__"], "value": 1},
              {"op": "inc", "path": ["done", "e"], "value": 1}, "kein-objekt", {"op": "set", "path": [], "value": 1},
              {"op": "set", "path": ["done", ""], "value": 1}, {"op": "set", "path": ["done", 5], "value": 1}),
            P("deadlines-done.json", {"op": "set", "path": ["done", "crs-201|submit 2|2026-12-03"], "value": 1796000000000}),  # nichts geändert
            ["sync.read", ["deadlines-done.json"]],
        ],
        "termine": [
            P("custom-events.json",
              {"op": "put", "path": ["events"], "id": "ev-new00001", "value": ev},
              {"op": "put", "path": ["events"], "id": "ev-other0001", "value": ev},
              {"op": "put", "path": ["events"], "id": "ev-bad00001", "value": {**ev, "id": "ev-bad00001", "date": "morgen"}},
              {"op": "put", "path": ["events"], "id": "ev-abcd1234", "value": {"id": "ev-abcd1234", "date": day(4), "title": "Neu"}},
              {"op": "put", "path": ["events"], "id": "EV-GROSS", "value": {"id": "EV-GROSS", "date": day(4)}},
              {"op": "pull", "path": ["events"], "id": "gibt-es-nicht"},
              {"op": "add", "path": ["hidden"], "value": "orga|mod-x|slot1"}, {"op": "add", "path": ["hidden"], "value": "orga|mod-x|slot1"},
              {"op": "add", "path": ["hidden"], "value": "*"}, {"op": "add", "path": ["hidden"], "value": "h" * 301}, {"op": "add", "path": ["hidden"], "value": 7},
              {"op": "rm", "path": ["hidden"], "value": "sess|mod-x|vorlesung|1|10:00"},
              {"op": "put", "path": ["events", "x"], "id": "ev-new00001", "value": ev}, {"op": "set", "path": ["events"], "value": []},
              {"op": "put", "path": ["events"], "value": ev}),
            P("custom-events.json", {"op": "pull", "path": ["events"], "id": "ev-new00001"}),
            ["sync.read", ["custom-events.json"]],
        ],
        "gesehen": [
            P("seen.json",
              {"op": "set", "path": ["seen", "crs-101:Woche 1/VL01.pdf"], "value": 1600000000000},
              {"op": "set", "path": ["seen", "crs-201:notes.txt"], "value": 1796000000000},
              {"op": "set", "path": ["seen", "toString"], "value": 5}, {"op": "set", "path": ["seen", "__proto__"], "value": 5},
              {"op": "set", "path": ["seen", "crs-201:x"], "value": True}),
            P("seen.json", {"op": "set", "path": ["seen", "crs-101:Woche 1/VL01.pdf"], "value": 1800000000000}, {"op": "del", "path": ["seen", "toString"]}),
            ["sync.read", ["seen.json"]],
        ],
        "einstellungen": [
            P("config.json",
              {"op": "add", "path": ["slotChoices", m], "value": "exercise|wed|17:45"}, {"op": "add", "path": ["slotChoices", m], "value": "exercise|wed|17:45"},
              {"op": "add", "path": ["slotChoices", m], "value": "tutorial|fri|12:00"}, {"op": "rm", "path": ["slotChoices", m], "value": "tutorial|fri|12:00"},
              {"op": "add", "path": ["slotChoices", "crs-101"], "value": "x"}, {"op": "add", "path": ["slotChoices", m], "value": "s" * 81},
              {"op": "set", "path": ["slotChoices", se], "value": ["a", "b", "a"]}, {"op": "set", "path": ["slotChoices", "mod-zzz"], "value": ["a", 5]},
              {"op": "add", "path": ["slotChoices", m, "x"], "value": "y"}),
            P("config.json", {"op": "set", "path": ["modules", m, "color"], "value": "teal"}, {"op": "set", "path": ["modules", m, "color"], "value": "purple"}),
            P("config.json", {"op": "set", "path": ["modules", m, "name"], "value": "  Lineare\n  Algebra   und Analysis mit sehr langem Namen  "},
              {"op": "set", "path": ["modules", se, "name"], "value": 42}, {"op": "set", "path": ["modules", se, "size"], "value": "x"},
              {"op": "set", "path": ["modules", se], "value": {"name": "x"}}),
            ["sync.read", ["config.json"]],
            P("config.json", {"op": "set", "path": ["modules", m, "name"], "value": "   "}, {"op": "del", "path": ["modules", m, "color"]},
              {"op": "del", "path": ["slotChoices", se]}),
            P("config.json",
              {"op": "put", "path": ["calendars"], "id": "cal-xyz789", "value": {"id": "cal-xyz789", "url": "  webcal://example.org/b.ics ", "name": "  Google Kalender mit einem sehr langen Namen über vierzig  "}},
              {"op": "put", "path": ["calendars"], "id": "cal-bad1", "value": {"id": "cal-bad1", "url": "ftp://example.org/x.ics", "name": "x"}},
              {"op": "put", "path": ["calendars"], "id": "kal-1", "value": {"id": "kal-1", "url": "https://example.org/x.ics"}},
              {"op": "put", "path": ["calendars"], "id": "cal-abc123", "value": {"id": "cal-abc124", "url": "https://example.org/x.ics"}},
              {"op": "put", "path": ["calendars"], "id": "cal-abc123", "value": {"id": "cal-abc123", "url": "https://example.org/neu.ics", "name": ""}},
              {"op": "set", "path": ["courses"], "value": []}, {"op": "set", "path": ["username"], "value": "x"}),
            P("config.json", {"op": "pull", "path": ["calendars"], "id": "cal-xyz789"}),
            ["sync.read", ["config.json"]],
        ],
        "lernen": [
            P("study/cards.json",
              {"op": "set", "path": [card1], "value": {"box": 3, "reviews": 4, "due": day(1), "extra": 1}},
              {"op": "set", "path": [card2], "value": {"box": 1, "reviews": 7, "suspended": True}},
              {"op": "set", "path": ["0123456789abcdef:9"], "value": {"box": 6, "reviews": 1}},
              {"op": "set", "path": ["0123456789abcdef:8"], "value": {"box": 1, "reviews": -1}},
              {"op": "set", "path": ["0123456789abcdef:7"], "value": {"box": 1, "reviews": 1, "due": "bald"}},
              {"op": "set", "path": ["XYZ:1"], "value": {"box": 1, "reviews": 1}}, {"op": "del", "path": [card0]}),
            P("study/analyses.json",
              {"op": "set", "path": ["f" * 64], "value": {"id": "ffffffffffffffff", "name": "Neu.pdf", "summary": "s", "cards": [{"q": "q", "a": "a"}]}},
              {"op": "set", "path": ["e" * 64], "value": {"name": "ohne Karten"}}, {"op": "set", "path": ["e" * 64], "value": {"cards": ["kein Objekt"]}},
              {"op": "set", "path": ["abc"], "value": {"cards": []}}, {"op": "del", "path": ["d" * 64]}),
            P("study/glossary.json",
              {"op": "put", "path": [m, "custom"], "id": "g2", "value": {"term": "T" * 400, "definition": "D", "kind": "formula", "at": 1795000000001}},
              {"op": "put", "path": [m, "custom"], "id": "g1", "value": {"term": "Bijektion", "definition": "neu", "note": None, "at": "1795000000002"}},
              {"op": "put", "path": [se, "custom"], "id": "g9", "value": {"term": "Singleton", "at": 0}},
              {"op": "set", "path": [m, "edits", "term:abbildung"], "value": {"term": "Abbildung", "hidden": 0, "definition": None}},
              {"op": "del", "path": [m, "edits", "term:menge"]}, {"op": "set", "path": [m, "edits"], "value": {}},
              {"op": "set", "path": ["__proto__", "edits", "x"], "value": {}}),
            P("study/glossary.json", {"op": "pull", "path": [se, "custom"], "id": "g9"}),
            P("study/week-titles.json",
              {"op": "set", "path": [se], "value": {"sig": "abc", "titles": {"w1": "Einführung", "w12": "x" * 80, "woche3": "nein", "w2": 5}}},
              {"op": "set", "path": [m], "value": {"sig": 5, "titles": {}}}, {"op": "del", "path": ["mod-gibt-es-nicht"]}),
            P("study/log.json",
              {"op": "set", "path": ["remote", DEV, "days", day(0)], "value": 6}, {"op": "set", "path": ["remote", DEV, "days", day(-1)], "value": 2},
              {"op": "set", "path": ["remote", DEV, "newDays", day(0)], "value": 3}, {"op": "set", "path": ["remote", DEV, "days", old_day], "value": 9},
              {"op": "set", "path": ["remote", "ZU-KURZ", "days", day(0)], "value": 1}, {"op": "set", "path": ["remote", DEV, "weeks", day(0)], "value": 1},
              {"op": "set", "path": ["remote", DEV, "days", "gestern"], "value": 1}, {"op": "set", "path": ["remote", DEV, "days", day(0)], "value": 1.5},
              {"op": "set", "path": ["days", day(0)], "value": 99}),
            ["study.get", [[ctx["vl1"]]]],
            P("study/log.json", {"op": "del", "path": ["remote", "abcdefghijkl", "days", day(0)]}, {"op": "del", "path": ["remote", "abcdefghijkl", "days", day(-3)]},
              {"op": "del", "path": ["remote", "abcdefghijkl", "newDays", day(0)]}),
            P("study/log.json", {"op": "del", "path": ["remote", DEV]}, {"op": "set", "path": ["remote", DEV], "value": {}}),
            *[["sync.read", [f]] for f in SYNC_FILES if f.startswith("study/")],
        ],
        "lernzettel-daten": [
            P("study/sheets.json",
              {"op": "put", "path": ["sheets"], "id": "sheet-dddd", "value": {"id": "sheet-dddd", "moduleId": m, "title": "Woche 3", "createdAt": 1794500000000, "pdf": "/etc/passwd",
                                                                               "pdfSha": "a" * 64, "pdfSize": 1234}},
              {"op": "put", "path": ["sheets"], "id": "sheet-eeee", "value": {"id": "sheet-eeee", "title": "ohne Datum"}},
              {"op": "put", "path": ["sheets"], "id": "sheet-aaaa", "value": {"id": "sheet-aaaa", "moduleId": m, "moduleName": "Mathe I", "createdAt": 1795000000000, "title": "Woche 1",
                                                                               "length": "short", "pdfSha": "b" * 64, "pdfSize": 300}},
              {"op": "put", "path": ["sheets"], "id": "sheet-ffff", "value": {"id": "sheet-ffff", "pdfSha": "kaputt"}},
              {"op": "put", "path": ["sheets"], "id": "sheet gross", "value": {"id": "sheet gross"}},
              {"op": "pull", "path": ["sheets"], "id": "sheet-bbbb"}),
            ["sync.read", ["study/sheets.json"]],
            P("study/sheets.json", {"op": "put", "path": ["sheets"], "id": "sheet-aaaa", "value": {"id": "sheet-aaaa", "moduleId": m, "moduleName": "Mathe I", "createdAt": 1795000000000,
                                                                                                  "title": "Woche 1", "length": "short", "pdfSha": "c" * 64, "pdfSize": 400}}),
            ["sync.read", ["study/sheets.json"]],
        ],
        "study": [
            ["study.get", [[ctx["vl1"], ctx["sheet1"], ctx["notes"], ctx["outside"], ctx["vl1"] + ".fehlt.pdf", 5, ctx["vl1"]]]],
            ["study.review", [card0, True]], ["study.review", [card1, False]], ["study.review", [card2, True, True]], ["study.review", [card2, False, True]],
            ["study.review", ["kaputt", True]], ["study.review", [card1, 1, 0]],
            ["study.suspend", [card0, True]], ["study.suspend", [card0, False]], ["study.suspend", ["0123456789abcdef:3", 1]], ["study.suspend", [5, True]],
            ["study.resetCards", [["0123456789abcdef:3", 5]]], ["study.resetCards", ["kein-array"]],
            ["study.get", [[ctx["vl1"]]]],
            ["study.sheets", [None]], ["study.sheets", [m]], ["study.sheets", ["mod-nein"]], ["study.sheets", [0]],
            ["study.glossary", [m]], ["study.glossary", [""]], ["study.glossary", [None]],
            ["study.saveGlossary", [se, {"custom": [{"id": "x1", "term": "Fabrik", "kind": "formula", "at": 1795000000005}, {"id": "x2", "term": "ü" * 400}],
                                         "edits": {"term:a": {"hidden": True}, "term:b": {"term": "B", "definition": 3}, "term:c": None}}]],
            ["study.saveGlossary", ["", {}]], ["study.glossary", [se]],
            ["study.weekTitles", [m, "Mathe I", [{"key": "w1", "title": "", "hints": ["Mengen", "Abbildungen"]}, {"key": "x9", "hints": ["nein"]}]]],
            ["study.weekTitles", [m, "Mathe I", []]], ["study.weekTitles", [m, "Mathe I", [{"key": "w2", "title": "", "hints": []}]]],
            ["study.sheetState", []],
            ["study.deleteSheet", ["sheet-aaaa"]], ["study.deleteSheet", ["gibt-es-nicht"]], ["study.sheets", [None]],
        ],
        "pdf": [
            ["sync.blobInfo", [{"kind": "sheet", "id": "sheet-aaaa"}]], ["sync.blobInfo", [{"kind": "sheet", "id": "sheet-bbbb"}]],
            ["sync.blobInfo", [{"kind": "sheet", "id": "sheet-cccc"}]], ["sync.blobInfo", [{"kind": "sheet", "id": "nein"}]], ["sync.blobInfo", [{"kind": "file", "id": "sheet-aaaa"}]],
            ["sync.blobUpload", [{"kind": "sheet", "id": "sheet-aaaa"}, "<SRV>/up/<SIDE>/a.pdf"]],
            ["sync.read", ["study/sheets.json"]],
            ["sync.blobUpload", [{"kind": "sheet", "id": "sheet-bbbb"}, "<SRV>/up/<SIDE>/b.pdf"]],
            ["sync.blobUpload", [{"kind": "sheet", "id": "sheet-aaaa"}, "http://example.org/x.pdf"]],
            ["sync.blobUpload", [{"kind": "sheet", "id": "sheet-aaaa"}, "<SRV>/status/500"]],
            ["sync.blobUpload", [{"kind": "sheet", "id": "sheet-aaaa"}, "http://127.0.0.1:1/x.pdf"]],
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-bbbb"}, "<SRV>/files/fixture.pdf", sha(FIXTURE)]],
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-bbbb"}, "<SRV>/status/404", sha(FIXTURE)]],  # liegt schon da: kein Abruf
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-aaaa"}, "<SRV>/files/fixture.pdf", "0" * 64]],
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-aaaa"}, "<SRV>/files/fixture.pdf", "abc"]],
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-aaaa"}, "<SRV>/status/404", sha(FIXTURE)]],
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-aaaa"}, "ftp://example.org/x.pdf", sha(FIXTURE)]],
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-aaaa"}, "<SRV>/files/fixture.pdf", sha(FIXTURE)]],
            ["sync.blobDownload", [{"kind": "sheet", "id": "sheet-cccc"}, "<SRV>/files/fixture.pdf", sha(FIXTURE)]],
            ["sync.blobInfo", [{"kind": "sheet", "id": "sheet-aaaa"}]],
            ["sync.read", ["study/sheets.json"]],
        ],
    }


# ------------------------------------------------------------------ Webserver für Hoch-/Herunterladen


class Store:
    uploads: dict[str, tuple[bytes, str]] = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass

    def _status(self) -> int | None:
        m = re.fullmatch(r"/status/(\d{3})", self.path)
        return int(m.group(1)) if m else None

    def do_GET(self) -> None:  # noqa: N802
        code = self._status()
        if self.path == "/files/fixture.pdf":
            self.send_response(200)
            self.send_header("content-type", "application/pdf")
            self.send_header("content-length", str(len(FIXTURE)))
            self.end_headers()
            self.wfile.write(FIXTURE)
            return
        self.send_response(code or 404)
        self.send_header("content-length", "0")
        self.end_headers()

    def do_PUT(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        code = self._status()
        if code is None and self.path.startswith("/up/"):
            Store.uploads[self.path] = (body, self.headers.get("content-type", ""))
            code = 200
        self.send_response(code or 404)
        self.send_header("content-length", "0")
        self.end_headers()


# ------------------------------------------------------------------ Ablauf


def run(side: str, data_dir: Path, steps_file: Path) -> Any:
    script = [NODE, str(HERE / "sync_node.js")] if side == "node" else [PY_SIDE, str(HERE / "sync_py.py")]
    env = {**os.environ, "STUDI_DATA_DIR": str(data_dir), "PYTHONUNBUFFERED": "1", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
    env.pop("ORDO_PLATFORM", None)
    p = subprocess.run([*script, str(steps_file)], capture_output=True, text=True, env=env, timeout=300, cwd=str(HERE))
    if p.returncode != 0:
        raise RuntimeError(f"{side} fehlgeschlagen ({p.returncode}):\n{p.stderr[-3000:]}")
    if VERBOSE and p.stderr.strip():
        print(p.stderr[-2000:], file=sys.stderr)
    return json.loads(p.stdout)


STAMP = re.compile(r"^\d+(?:\.\d+)?:(\d+)$")


def normalize(v: Any, roots: list[str], t1: int) -> Any:
    lo, hi = T0 - 600_000, t1 + 600_000
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, int) and lo <= v <= hi:
        return "<NOW_MS>"
    if isinstance(v, str):
        m = STAMP.match(v)
        if m:
            return f"<T>:{m.group(1)}"
        for r in roots:
            v = v.replace(r, "<ROOT>")
        return v
    if isinstance(v, list):
        return [normalize(x, roots, t1) for x in v]
    if isinstance(v, dict):
        return {normalize(k, roots, t1): normalize(x, roots, t1) for k, x in v.items()}
    return v


def tree(root: Path) -> list[Any]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        rel = os.path.relpath(dirpath, root)
        out.append([rel, "dir"])
        for f in sorted(filenames):
            p = Path(dirpath) / f
            out.append([os.path.join(rel, f), sha(p.read_bytes())[:12]])
    return out


def snapshot(root: Path) -> dict[str, Any]:
    snap: dict[str, Any] = {f: read_json(root / "data" / f) for f in SYNC_FILES}
    hashes = read_json(root / "data/study/hashes.json")
    if isinstance(hashes, dict):
        hashes = {k: {**v, "mtime": "<MTIME>"} for k, v in hashes.items()}
    snap["study/hashes.json"] = hashes
    snap["uni"] = tree(root / "Uni")
    snap["other"] = tree(root / "other")
    snap["tmp-files"] = sorted(str(p.relative_to(root)) for p in root.rglob("*.tmp"))
    return snap


def subst(obj: Any, mapping: dict[str, str]) -> Any:
    if isinstance(obj, str):
        for k, v in mapping.items():
            obj = obj.replace(k, v)
        return obj
    if isinstance(obj, list):
        return [subst(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: subst(x, mapping) for k, x in obj.items()}
    return obj


def clone(src: Path, dst: Path) -> None:
    if subprocess.run(["cp", "-c", "-R", str(src), str(dst)], capture_output=True).returncode != 0:
        shutil.copytree(src, dst, symlinks=True)


def rebase(root: Path, base: Path) -> None:
    """Absolute Pfade des Ausgangsstands (config.json, sheets.json) auf den Klon umschreiben."""
    for f in (root / "data").rglob("*.json"):
        text = f.read_text(encoding="utf-8")
        if str(base) in text:
            f.write_text(text.replace(str(base), str(root)), encoding="utf-8")


def run_scenario(name: str, steps: list[Any], base: Path, work: Path, srv: str) -> None:
    sides: dict[str, tuple[Path, Any]] = {}
    for side in ("node", "py"):
        root = work / f"{name}-{side[0]}"  # gleich lange Pfade, sonst unterscheiden sich die Marken in der Größe
        clone(base, root)
        rebase(root, base)
        st = subst(steps, {"<SRV>": srv, "<SIDE>": side, str(base): str(root)})
        f = root / "steps.json"
        f.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        sides[side] = (root, run(side, root / "data", f))
        if os.environ.get("PARITY_KEEP") == "1":
            (root / "out.json").write_text(json.dumps(sides[side][1], ensure_ascii=False, indent=1), encoding="utf-8")
    t1 = int(time.time() * 1000) + 1000
    roots = [str(sides["node"][0]), str(sides["py"][0])]
    a_out = normalize(sides["node"][1], roots, t1)
    b_out = normalize(sides["py"][1], roots, t1)
    ok = True
    for i, step in enumerate(steps):
        a, b = a_out["results"][i], b_out["results"][i]
        s = short(a)
        ok &= check(f"abgleich/{name}/{i + 1} {step[0]}", a, b, s if len(s) <= 70 else "")
    ok &= check(f"abgleich/{name}/Kalender holen", a_out["calendarRefreshes"], b_out["calendarRefreshes"], str(a_out["calendarRefreshes"]))
    ok &= check(f"abgleich/{name}/Folgen", a_out["notified"], b_out["notified"], short(a_out["notified"]) if a_out["notified"] else "")
    sa = normalize(snapshot(sides["node"][0]), roots, t1)
    sb = normalize(snapshot(sides["py"][0]), roots, t1)
    for k in sa:
        ok &= check(f"abgleich/{name}/Datei {k}", sa[k], sb[k])
    if ok and os.environ.get("PARITY_KEEP") != "1":
        for root, _ in sides.values():
            shutil.rmtree(root, ignore_errors=True)


def python_only(base: Path, work: Path) -> None:
    """Lernzettel öffnen auf dem iPad (Node druckt stattdessen neu, darum kein Vergleich) und Study-Grenzen."""
    root = work / "nur-python"
    clone(base, root)
    rebase(root, base)
    steps = [
        ["study.openSheet", ["sheet-aaaa"]], ["study.openSheet", ["sheet-bbbb", True]], ["study.openSheet", ["sheet-cccc"]], ["study.openSheet", ["nein"]],
        ["study.status", []], ["study.analyze", [[], "x"]], ["study.createSheet", [{}]], ["study.cancel", []],
        ["study.weekTitles", ["mod-x", "x", [{"key": "w1", "title": "Neu", "hints": ["a"]}]]],
        ["study.deleteSheet", ["sheet-cccc"]],  # PDF außerhalb des Uni-Ordners wird nicht angefasst
    ]
    f = root / "steps.json"
    f.write_text(json.dumps(steps), encoding="utf-8")
    out = run("py", root / "data", f)["results"]
    pdf = str(root / "Uni/Study sheets/Mathe I – Woche 1 – One-pager.pdf")
    expect("study-ipad/openSheet vorhanden", out[0] == {"ok": True, "path": pdf})
    expect("study-ipad/openSheet nicht geladen", out[1].get("code") == "not_downloaded" and out[2].get("code") == "not_downloaded", out[1].get("message", ""))
    expect("study-ipad/openSheet unbekannt", out[3].get("code") == "invalid")
    expect("study-ipad/status", out[4] == {"available": False, "provider": "none", "model": "", "reviewOnly": True})
    expect("study-ipad/erstellen nur am Mac", all(o == {"ok": False, "code": "unsupported", "message": "Create this on your Mac."} for o in (out[5], out[6], out[8])))
    expect("study-ipad/cancel", out[7] == {"ok": True})
    expect("study-ipad/deleteSheet außerhalb", (root / "other/evil.pdf").exists() and out[9] == {"ok": True})
    if os.environ.get("PARITY_KEEP") != "1":
        shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="ordo-sync-parity-", dir=os.environ.get("TMPDIR")))
    print(f"\nAbgleich + Study: Arbeitsordner {work}")
    started = time.time()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        base = work / "base"
        ctx = build_base(base)
        for name, steps in scenarios(ctx).items():
            run_scenario(name, steps, base, work, url)
        # Hochgeladen: genau die PDF, mit content-type application/pdf, auf beiden Seiten
        for side in ("node", "py"):
            body, ctype = Store.uploads.get(f"/up/{side}/a.pdf", (b"", ""))
            expect(f"abgleich/pdf/Upload {side}", body == SHEET_OLD and ctype == "application/pdf", f"{len(body)} Bytes, {ctype}")
        python_only(base, work)
    except Exception as e:  # noqa: BLE001
        results.append(("Ablauf", False))
        print(f"FAIL Ablauf: {e}")
    finally:
        srv.shutdown()
    failed = [r for r in results if not r[1]]
    print(f"\nAbgleich + Study: {len(results) - len(failed)}/{len(results)} gleich ({time.time() - started:.0f} s)")
    if failed:
        print("Abweichungen: " + ", ".join(r[0] for r in failed))
        print(f"Kopien bleiben zum Nachsehen liegen: {work}")
        return 1
    if os.environ.get("PARITY_KEEP") != "1":
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
