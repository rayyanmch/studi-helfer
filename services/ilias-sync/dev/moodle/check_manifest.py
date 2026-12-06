"""Gleicht das Manifest der Testdaten mit dem ab, was die Moodle-Schnittstelle student1 tatsächlich liefert.

1. Kurse je Einteilung (laufend/vergangen/künftig) und gefilterte Titel.
2. Dateien: Rohdaten aus core_course_get_contents = Manifest, als Liste mit Anzahl (nicht als Menge).
3. Pfade: unabhängig in Python aus den Daten der Schnittstelle nach der Regel in docs/moodle/README.md
   („Pfade auf dem Mac“) berechnet = Pfade im Manifest (die rechnet testdata.php in PHP).
4. Sicherheit jedes Pfads: kein leerer Teil, kein „.“/„..“, NFC, keine Steuer-/unsichtbaren Zeichen, kein „\\“ oder
   „:“, höchstens 120 Zeichen je Teil, eindeutig nach Unicode-Faltung, keine Datei gleich einem Ordner.
5. Unsichtbares bleibt unsichtbar: Dateien aus verstecktem Abschnitt und aus Aktivitäten mit nicht erfüllter
   Voraussetzung tauchen in keiner Liste auf; die Aufgabe im versteckten Abschnitt liefert keine Frist.
6. Fristen: aus mod_assign_get_assignments (Überschreibungen eingerechnet), mod_assign_get_submission_status
   (Verlängerung, abgegeben → erledigt) und mod_quiz_get_quizzes_by_courses unabhängig in Ordo-Form gebracht
   (wie deadlines.py: „by HH:MM“, 00:00 → „by midnight“ am Vortag) = erwartete Werte im Manifest; Kurs-Termine aus
   core_calendar_get_calendar_events; Ankündigung im Nachrichtenforum; die Zeitleiste lässt Abgegebenes weg.
7. Die gewollten Grenzfälle sind wirklich da (NFD-Name, „..“, große Datei, Unterordner, Kollisionen, Fristen …).

    python3 -I services/ilias-sync/dev/moodle/check_manifest.py [manifest.json]

Nur gegen das lokale Test-Moodle, nur mit den Dummy-Zugängen aus moodle.sh. Das Token geht nur im POST-Körper an
Moodle und wird nie ausgegeben. Nur Standardbibliothek.
"""

import html
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Optional

USER, PASSWORD = "student1", "ordo-test-PW-1"  # Dummy, siehe moodle.sh
RAW_KEYS = ("section", "sectionId", "sectionName", "cmid", "modname", "module", "filepath", "filename", "size")
FILE_MODS = ("resource", "folder")  # Dateien aus core_course_get_contents; Aufgaben-Anhänge kommen aus mod_assign
BERLIN = ZoneInfo("Europe/Berlin")
# gleiche Regel wie EXAM in services/ilias-sync/studi_sync/deadlines.py (hier abgeschrieben, damit das Skript nichts
# aus studi_sync importiert, das beim Import den Datenordner anfassen könnte)
EXAM = re.compile(r"\b(klausur\w*|prüfung\w*|exam\w*|zwischentest\w*|testat\w*|nachklausur)\b", re.I)


def submission_done(lastattempt: dict[str, Any]) -> bool:
    """Erledigt: eigene Abgabe oder (Gruppenabgabe) die der Gruppe ist „submitted“ (README, „Fristen“)."""
    return any((lastattempt.get(k) or {}).get("status") == "submitted" for k in ("submission", "teamsubmission"))


def effective_due(duedate: int, lastattempt: dict[str, Any]) -> int:
    """Fälligkeit für den Nutzer: das spätere von Verlängerung (nur im Abgabestand) und duedate (Überschreibung schon
    eingerechnet), wie Moodle selbst (geändert R17)."""
    return max(int(lastattempt.get("extensionduedate") or 0), int(duedate or 0))


def due_fields(ts: int) -> tuple[str, str]:
    """Abgabezeitpunkt → (date, time) wie deadlines.classify: 00:00 heißt „bis Mitternacht“ am Vortag. ts > 0."""
    dt = datetime.fromtimestamp(ts, BERLIN)
    if (dt.hour, dt.minute) == (0, 0):
        return (dt - timedelta(minutes=1)).date().isoformat(), "by midnight"
    return dt.date().isoformat(), f"by {dt:%H:%M}"


def quiz_expected(q: dict[str, Any]) -> dict[str, Any]:
    """Erwartete Frist eines Tests (eigene Umsetzung, README „Fristen“, R17): Klausur nur mit Prüfungswort und
    Öffnen/Schluss am selben Tag, dann Zeitspanne ab Öffnen; sonst Abgabe bis zum Schluss."""
    o, c = int(q.get("timeopen") or 0), int(q["timeclose"])
    od, cd = datetime.fromtimestamp(o, BERLIN), datetime.fromtimestamp(c, BERLIN)
    if EXAM.search(q["name"]) and o and o < c and od.date() == cd.date():
        return {"date": od.date().isoformat(), "time": f"{od:%H:%M}–{cd:%H:%M}", "kind": "klausur", "done": False}
    date, time = due_fields(c)
    return {"date": date, "time": time, "kind": "abgabe", "done": False}


# ------------------------------------------------------------------ Pfad-Regel (eigene Umsetzung, README)

def split_ext(name: str) -> tuple[str, str]:
    m = re.match(r"^(.+?)(\.[A-Za-z0-9]{1,16})$", name, re.S)
    return (m.group(1), m.group(2)) if m else (name, "")


def safe(text: str, is_html: bool, is_file: bool) -> str:
    s = html.unescape(text) if is_html else text
    s = unicodedata.normalize("NFC", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cc", "Cf", "Cs"))
    s = re.sub(r"[/\\:]+", " - ", s)
    s = "".join(" " if unicodedata.category(ch).startswith("Z") else ch for ch in s)
    s = re.sub(r" +", " ", s).strip(" .")
    if len(s) > 120:
        stem, ext = split_ext(s) if is_file else (s, "")
        stem = stem[: 120 - len(ext)].rstrip(" .")
        s = (stem or "Untitled") + ext
    s = unicodedata.normalize("NFC", s)  # ergänzt R11: entfernte unsichtbare Zeichen können Zerlegtes zurücklassen
    return s or "Untitled"


def assign_paths(entries: list[dict[str, Any]]) -> dict[tuple[int, str, str], str]:
    """(cmid, filepath, filename) → Pfad, eindeutig nach casefold (README, „Eindeutig“)."""
    order = sorted(entries, key=lambda e: (e["cmid"], e["filepath"].encode(), e["filename"].encode()))
    files: dict[str, int] = {}
    dirs: set[str] = set()
    out: dict[tuple[int, str, str], str] = {}
    for e in order:
        parts = [safe(e["sectionName"], True, False)]
        if e["modname"] == "folder":
            parts.append(safe(e["module"], True, False))
        parts += [safe(p, False, False) for p in e["filepath"].split("/") if p]
        parts.append(safe(e["filename"], False, True))
        orig = list(parts)
        tries: Counter[int] = Counter()
        for _ in range(1001):
            conflict: Optional[tuple[int, Optional[int]]] = None
            prefix = ""
            for i, part in enumerate(parts):
                prefix = part.casefold() if not prefix else prefix + "/" + part.casefold()
                if prefix in files:
                    conflict = (i, files[prefix])
                    break
                if i == len(parts) - 1 and prefix in dirs:
                    conflict = (i, None)
                    break
            if conflict is None:
                break
            i, owner = conflict
            tries[i] += 1
            n = tries[i]
            suffix = f" ({n + 1})" if owner == e["cmid"] else f" ({e['cmid']})" + (f" ({n})" if n > 1 else "")
            stem, ext = split_ext(orig[i]) if i == len(parts) - 1 else (orig[i], "")
            parts[i] = stem + suffix + ext
        else:
            raise RuntimeError(f"Kollision nicht auflösbar: {orig}")
        prefix = ""
        for i, part in enumerate(parts):
            prefix = part.casefold() if not prefix else prefix + "/" + part.casefold()
            if i < len(parts) - 1:
                dirs.add(prefix)
            else:
                files[prefix] = e["cmid"]
        out[(e["cmid"], e["filepath"], e["filename"])] = "/".join(parts)
    return out


def path_problems(path: str) -> list[str]:
    """Sicherheitsregeln für einen einzelnen Pfad (unabhängig davon, wie er entstand)."""
    probs = []
    if path.startswith("/"):
        probs.append("absolut")
    for part in path.split("/"):
        if part in ("", ".", ".."):
            probs.append(f"Teil {part!r}")
        elif part != part.strip(" ."):
            probs.append(f"Leerzeichen/Punkt am Rand: {part!r}")
        if not unicodedata.is_normalized("NFC", part):
            probs.append(f"nicht NFC: {part!r}")
        if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in part):
            probs.append(f"Steuer-/unsichtbares Zeichen: {part!r}")
        if "\\" in part or ":" in part:
            probs.append(f"\\ oder : in {part!r}")
        if len(part) > 120:
            probs.append(f"länger als 120: {part[:30]!r}…")
    return probs


# ------------------------------------------------------------------ Moodle

def post(url: str, data: dict[str, Any]) -> Any:
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60) as r:
        return json.loads(r.read().decode())


def _moodlelock():  # type: ignore[no-untyped-def]
    """dev/moodle/moodlelock.py (Sperre und Markierung des Test-Moodles); Skripte laufen mit -I, daher per Pfad."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("moodlelock", Path(__file__).resolve().parent / "moodlelock.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ml = _moodlelock()
    try:
        lock = ml.Lock(exclusive=False, wait=120).acquire()  # geteilt: wartet, solange ein Test das Moodle verändert
    except TimeoutError as e:
        print(str(e), file=sys.stderr)
        return 1
    try:
        if ml.read_marker() is not None:
            print(f"Test-Moodle ist nach einem abgebrochenen Test noch verändert ({ml.marker_path()}): einen Live-Test "
                  "laufen lassen (heilt von selbst) oder replace_file.php ORDO_ACTION=restore_all", file=sys.stderr)
            return 1
        return _check()
    finally:
        lock.release()


def _check() -> int:
    mpath = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ORDO_MOODLE_MANIFEST")
                 or os.path.expanduser("~/ordo-moodle-dev/testdata/manifest.json"))
    manifest = json.loads(mpath.read_text())
    if datetime.now().timestamp() >= manifest.get("validUntil", float("inf")):
        print("Manifest veraltet (eine Voraussetzung ist inzwischen erfüllt): bash moodle.sh testdata neu ausführen",
              file=sys.stderr)
        return 1
    base = manifest["wwwroot"].rstrip("/")
    host = urllib.parse.urlparse(base).hostname
    if host not in ("localhost", "127.0.0.1"):
        print(f"Nur gegen das lokale Test-Moodle, nicht gegen {host}", file=sys.stderr)
        return 2
    tok = post(f"{base}/login/token.php", {"username": USER, "password": PASSWORD, "service": "moodle_mobile_app"})
    token = tok.get("token") if isinstance(tok, dict) else None
    if not token:
        print(f"Kein Token: {tok.get('errorcode') if isinstance(tok, dict) else tok}", file=sys.stderr)
        return 1

    def ws(function: str, **params: Any) -> Any:
        data = {"wstoken": token, "wsfunction": function, "moodlewsrestformat": "json",
                "moodlewssettingfilter": "true", "moodlewssettingfileurl": "true", **params}
        res = post(f"{base}/webservice/rest/server.php", data)
        if isinstance(res, dict) and ("exception" in res or "errorcode" in res):
            raise RuntimeError(f"{function}: {res.get('errorcode')}")
        return res

    problems: list[str] = []
    ok = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal ok
        if cond:
            ok += 1
        else:
            problems.append(msg)

    # 1. Kurse je Einteilung, Titel
    seen: dict[int, tuple[str, str]] = {}
    for cls in ("inprogress", "past", "future"):
        for c in ws("core_course_get_enrolled_courses_by_timeline_classification", classification=cls).get("courses", []):
            seen[int(c["id"])] = (cls, html.unescape(c["fullname"]))
    for mc in manifest["courses"]:
        cls, title = seen.get(mc["id"], (None, None))
        check(cls == mc["classification"], f"{mc['key']}: Einteilung {cls!r} ≠ Manifest {mc['classification']!r}")
        check(title == mc["title"], f"{mc['key']}: Titel {title!r} ≠ Manifest {mc['title']!r}")

    all_paths: list[tuple[str, str]] = []
    for mc in manifest["courses"]:
        # 2. Rohdaten, als Liste mit Anzahl
        got = []
        anywhere: set[str] = set()   # alle Dateinamen, die student1 irgendwo sieht (für die Unsichtbarkeits-Prüfung)
        cm_section: dict[int, dict[str, Any]] = {}
        for sec in ws("core_course_get_contents", courseid=mc["id"]):
            for mod in sec.get("modules", []):
                cm_section[int(mod["id"])] = {"section": sec["section"], "sectionId": sec["id"],
                                              "sectionName": sec["name"], "module": mod["name"]}
                for f in mod.get("contents") or []:
                    if f.get("type") != "file":
                        continue
                    anywhere.add(f["filename"])
                    if mod["modname"] in FILE_MODS:
                        got.append({"section": sec["section"], "sectionId": sec["id"], "sectionName": sec["name"],
                                    "cmid": mod["id"], "modname": mod["modname"], "module": mod["name"],
                                    "filepath": f["filepath"], "filename": f["filename"], "size": f["filesize"]})
        assignments = {}
        for course in ws("mod_assign_get_assignments", **{"courseids[0]": mc["id"]}).get("courses", []):
            for a in course.get("assignments", []):
                assignments[int(a["cmid"])] = a
                for f in a.get("introattachments") or []:
                    anywhere.add(f["filename"])
                    loc = cm_section.get(int(a["cmid"]))
                    if loc is None:
                        problems.append(f"{mc['key']}: Aufgabe {a['name']!r} nicht in core_course_get_contents")
                        continue
                    got.append({**{k: loc[k] for k in ("section", "sectionId", "sectionName", "module")},
                                "cmid": a["cmid"], "modname": "assign",
                                "filepath": f["filepath"], "filename": f["filename"], "size": f["filesize"]})
        want = [{k: f[k] for k in RAW_KEYS} for f in mc["files"]]
        key = lambda d: json.dumps(d, sort_keys=True, ensure_ascii=False)  # noqa: E731
        cg, cw = Counter(map(key, got)), Counter(map(key, want))
        for k in (cw - cg):
            problems.append(f"{mc['key']}: fehlt in Moodle (oder doppelt im Manifest): {k}")
        for k in (cg - cw):
            problems.append(f"{mc['key']}: nur in Moodle: {k}")
        ok += sum((cw & cg).values())

        # 3. Pfade unabhängig aus den Daten der Schnittstelle
        expected = assign_paths(got)
        for f in mc["files"]:
            exp = expected.get((f["cmid"], f["filepath"], f["filename"]))
            check(exp == f["path"], f"{mc['key']}: Pfad Manifest {f['path']!r} ≠ Regel {exp!r}")

        # 4. Sicherheit und Eindeutigkeit
        folded: Counter[str] = Counter()
        dirs: set[str] = set()
        for f in mc["files"]:
            probs = path_problems(f["path"])
            check(not probs, f"{mc['key']}: unsicherer Pfad {f['path']!r}: {probs}")
            folded[f["path"].casefold()] += 1
            parts = f["path"].casefold().split("/")
            dirs.update("/".join(parts[:i]) for i in range(1, len(parts)))
            all_paths.append((mc["key"], f["path"]))
        dup = [p for p, n in folded.items() if n > 1]
        check(not dup, f"{mc['key']}: doppelte Pfade (Groß/Klein egal): {dup}")
        clash = sorted(set(folded) & dirs)
        check(not clash, f"{mc['key']}: Datei gleich Ordner: {clash}")

        # 5. Unsichtbares bleibt unsichtbar
        for h in mc.get("hiddenFiles", []):
            check(h["filename"] not in anywhere, f"{mc['key']}: Datei ({h['reason']}) {h['filename']!r} ist sichtbar")

        # 6. Fristen (beide Richtungen: jede Frist im Manifest ist in Moodle, jede Aufgabe/jeder Test in Moodle im Manifest)
        quizzes = {int(q["coursemodule"]): q for q in
                   ws("mod_quiz_get_quizzes_by_courses", **{"courseids[0]": mc["id"]}).get("quizzes", [])}
        listed = {d["cmid"] for d in mc.get("deadlines", [])}
        for cmid, a in assignments.items():
            check(cmid in listed, f"{mc['key']}: Aufgabe {a['name']!r} in Moodle, aber nicht im Manifest")
        for cmid, q in quizzes.items():
            check(cmid in listed, f"{mc['key']}: Test {q['name']!r} in Moodle, aber nicht im Manifest")
        for d in mc.get("deadlines", []):
            raw = d["raw"]
            if d["modname"] == "assign":
                a = assignments.get(d["cmid"])
                # versteckt (Abschnitt verborgen): darf gar nicht kommen; „ohne Fälligkeitsdatum“ kommt, nur ohne Datum
                if not d["visible"]:
                    check(a is None and d["expected"] == "none",
                          f"{mc['key']}: versteckte Aufgabe {d['name']!r} kommt in mod_assign_get_assignments")
                    continue
                if a is None:
                    problems.append(f"{mc['key']}: Aufgabe {d['name']!r} fehlt in mod_assign_get_assignments")
                    continue
                st = ws("mod_assign_get_submission_status", assignid=a["id"])
                last = st.get("lastattempt") or {}
                ext = int(last.get("extensionduedate") or 0)  # Rohwert für den Vergleich unten
                # Rohwerte: Überschreibung ist in duedate eingerechnet, Verlängerung steht nur im Abgabestand
                check(int(a["duedate"]) == raw.get("overrideduedate", raw["duedate"])
                      and int(a["cutoffdate"]) == raw["cutoffdate"] and ext == raw.get("extensionduedate", 0)
                      and int(a["id"]) == d["instance"],
                      f"{mc['key']}: Rohwerte {d['name']!r}: Moodle duedate={a['duedate']} cutoff={a['cutoffdate']} "
                      f"ext={ext} id={a['id']} ≠ Manifest {raw}, id={d['instance']}")
                own = (last.get("submission") or {}).get("status")
                check((own if own not in (None, "new") else None) == raw.get("submissionstatus")
                      and bool(int(a.get("teamsubmission") or 0)) == bool(raw.get("teamsubmission")),
                      f"{mc['key']}: Abgabestand {d['name']!r}: Moodle eigene={own} team={a.get('teamsubmission')} "
                      f"≠ Manifest {raw.get('submissionstatus')}/{raw.get('teamsubmission')}")
                effective = effective_due(int(a["duedate"]), last)
                done = submission_done(last)
                if not effective:
                    got_d: Any = "none"
                else:
                    date, time = due_fields(effective)
                    got_d = {"date": date, "time": time, "kind": "abgabe", "done": done}
            elif d["modname"] == "quiz":
                q = quizzes.get(d["cmid"])
                if not d["visible"]:
                    check(q is None and d["expected"] == "none",
                          f"{mc['key']}: versteckter Test {d['name']!r} kommt in mod_quiz_get_quizzes_by_courses")
                    continue
                if q is None:
                    problems.append(f"{mc['key']}: Test {d['name']!r} fehlt in mod_quiz_get_quizzes_by_courses")
                    continue
                check(int(q["timeclose"]) == raw["timeclose"] and int(q["id"]) == d["instance"],
                      f"{mc['key']}: Rohwerte {d['name']!r}: Moodle timeclose={q['timeclose']} id={q['id']} ≠ Manifest {raw}")
                if not int(q["timeclose"]):
                    got_d = "none"
                else:
                    got_d = quiz_expected(q)
            else:
                problems.append(f"{mc['key']}: unbekannte Frist-Art {d['modname']}")
                continue
            check(got_d == d["expected"], f"{mc['key']}: Frist {d['name']!r}: Moodle → {got_d} ≠ Manifest {d['expected']}")
        # ohne persönliche Termine: verwaiste Nutzer-Termine lassen den Aufruf sonst ganz scheitern (README);
        # nur eventtype „course“: der Aufruf liefert auch due/open/close von Aufgaben und Tests (ohne Überschreibung)
        evs = [x for x in ws("core_calendar_get_calendar_events", **{"events[courseids][0]": mc["id"], "options[userevents]": 0,
                                                                     "options[siteevents]": 0}).get("events", [])
               if x["eventtype"] == "course"]
        names = {e["name"] for e in mc.get("events", [])}
        for x in evs:
            check(x["name"] in names, f"{mc['key']}: Kurs-Termin {x['name']!r} in Moodle, aber nicht im Manifest")
        for e in mc.get("events", []):
            ev = next((x for x in evs if x["name"] == e["name"]), None)
            if ev is None:
                problems.append(f"{mc['key']}: Termin {e['name']!r} fehlt in core_calendar_get_calendar_events")
                continue
            check(int(ev["timestart"]) == e["timestart"] and int(ev["timeduration"]) == e["timeduration"],
                  f"{mc['key']}: Rohwerte Termin {e['name']!r}: Moodle {ev['timestart']}/{ev['timeduration']} ≠ Manifest "
                  f"{e['timestart']}/{e['timeduration']}")
            s = datetime.fromtimestamp(int(ev["timestart"]), BERLIN)
            dur = int(ev["timeduration"])
            end = datetime.fromtimestamp(int(ev["timestart"]) + dur, BERLIN)  # echte Zeit, nicht Wanduhr + Dauer
            if (s.hour, s.minute) == (0, 0) and (not dur or (end.hour, end.minute) == (0, 0)):
                when = "all day"
            elif dur and end.date() == s.date():
                when = f"{s:%H:%M}–{end:%H:%M}"
            else:
                when = f"{s:%H:%M}"
            got_e = {"date": s.date().isoformat(), "time": when,
                     "kind": "klausur" if EXAM.search(ev["name"]) else "termin"}
            if "location" in e["expected"]:
                # Ort liefert nur core_calendar_get_calendar_event_by_id, nicht core_calendar_get_calendar_events
                one = ws("core_calendar_get_calendar_event_by_id", eventid=ev["id"]).get("event", {})
                got_e["location"] = one.get("location")
            check(got_e == e["expected"], f"{mc['key']}: Termin {e['name']!r}: Moodle → {got_e} ≠ Manifest {e['expected']}")
        # Ankündigungen immer prüfen: auch solche, die nur in Moodle stehen, sollen auffallen
        forums = ws("mod_forum_get_forums_by_courses", **{"courseids[0]": mc["id"]})
        news = next((f for f in forums if f["type"] == "news"), None)
        discussions = ws("mod_forum_get_forum_discussions", forumid=news["id"]).get("discussions", []) if news else []
        subjects = {a["subject"] for a in mc.get("announcements", [])}
        for x in discussions:
            check(html.unescape(x["subject"]) in subjects,
                  f"{mc['key']}: Ankündigung {x['subject']!r} in Moodle, aber nicht im Manifest")
        for a in mc.get("announcements", []):
            hit = next((x for x in discussions if html.unescape(x["subject"]) == a["subject"]), None)
            plain = lambda s: re.sub(r"<[^>]+>", "", s).strip()  # noqa: E731
            check(hit is not None and plain(hit["message"]) == plain(a["message"]),
                  f"{mc['key']}: Ankündigung {a['subject']!r} fehlt oder Text anders")
        # Zeitleiste lässt Abgegebenes weg (darum taugt sie nicht als einzige Quelle für Fristen)
        if any(d["expected"] != "none" and d["expected"].get("done") for d in mc.get("deadlines", [])):
            tl = ws("core_calendar_get_action_events_by_timesort", timesortfrom=int(datetime.now().timestamp()) - 30 * 86400,
                    limitnum=50).get("events", [])
            # Achtung: „instance“ in der Zeitleiste ist die Aktivitäts-Id (cmid), nicht die Id der Aufgabe (in R5 gesehen)
            tl_cms = {int(x["instance"]) for x in tl if x.get("modulename") == "assign"}
            for d in mc["deadlines"]:
                if d["modname"] == "assign" and d["expected"] != "none":
                    present = d["cmid"] in tl_cms
                    check(present != d["expected"]["done"],
                          f"{mc['key']}: Zeitleiste: {d['name']!r} {'da' if present else 'fehlt'}, erledigt={d['expected']['done']}")

    # 5. Gewollte Grenzfälle vorhanden
    files = [(mc, f) for mc in manifest["courses"] for f in mc["files"]]
    cases = {
        "mehrsprachiger Kurstitel": any("multilang" in mc["fullnameRaw"] and "multilang" not in mc["title"]
                                        for mc in manifest["courses"]),
        "alle drei Einteilungen": {mc["classification"] for mc in manifest["courses"]} >= {"inprogress", "past", "future"},
        "Dateiname in NFD": any(not unicodedata.is_normalized("NFC", f["filename"]) for _, f in files),
        "Abschnittsname mit ..": any(".." in f["sectionName"] for _, f in files),
        "Aktivitätsname mit Entity (&amp;)": any("&amp;" in f["module"] for _, f in files),
        "Abschnittsname mit Entity (&amp;)": any("&amp;" in f["sectionName"] for _, f in files),
        "Datei ≥ 10 MB": any(f["size"] >= 10 * 1024 * 1024 for _, f in files),
        "Unterordner (Tiefe ≥ 2)": any(f["filepath"].strip("/").count("/") >= 1 for _, f in files),
        "gleicher Dateiname in zwei Abschnitten": any(
            len({f["section"] for _, f in files if (m["key"], f["filename"]) == (mk, fn)}) > 1
            for mk, fn in {(m["key"], f["filename"]) for m, f in files} for m in [next(c for c in manifest["courses"] if c["key"] == mk)]),
        "Kollision andere Aktivität → (cmid)": any(f["path"].endswith(f" ({f['cmid']}){split_ext(f['filename'])[1]}") for _, f in files),
        "Kollision gleiche Aktivität → (2)": any(" (2)" in f["path"] for _, f in files),
        "Name über 120 Zeichen, Endung bleibt": any(len(f["filename"]) > 120 and f["path"].endswith(split_ext(f["filename"])[1])
                                                     for _, f in files),
        "Richtungs-/unsichtbares Zeichen im Dateinamen": any(any(unicodedata.category(ch) == "Cf" for ch in f["filename"])
                                                            for _, f in files),
        "Abschnitt wird „Untitled“": any(f["path"].startswith("Untitled/") for _, f in files),
        "unbenannte Abschnitte (Neuer Abschnitt)": sum(1 for _, f in files if f["sectionName"] == "Neuer Abschnitt") >= 2,
        "Aufgaben-Anhang als Datei": any(f["modname"] == "assign" for _, f in files),
        "Datei im versteckten Abschnitt": any(h["reason"] == "hidden" for mc in manifest["courses"] for h in mc.get("hiddenFiles", [])),
        "Datei mit nicht erfüllter Voraussetzung": any(h["reason"] == "restricted" for mc in manifest["courses"]
                                                       for h in mc.get("hiddenFiles", [])),
    }
    dls = [d for mc in manifest["courses"] for d in mc.get("deadlines", [])]
    cases.update({
        "Frist: abgegeben → erledigt": any(d["expected"] != "none" and d["expected"]["done"] for d in dls),
        "Frist: bis Mitternacht": any(d["expected"] != "none" and d["expected"]["time"] == "by midnight" for d in dls),
        "Frist: Verlängerung": any("extensionduedate" in d["raw"] for d in dls),
        "Frist: Überschreibung": any("overrideduedate" in d["raw"] for d in dls),
        "Frist: Test mit Schließdatum": any(d["modname"] == "quiz" for d in dls),
        "Frist: versteckte Aufgabe": any(d["expected"] == "none" and d["raw"].get("duedate") for d in dls),
        "Frist: Aufgabe ohne Fälligkeitsdatum": any(d["modname"] == "assign" and not d["raw"].get("duedate") for d in dls),
        "Frist: Gruppenabgabe durch Teammitglied → erledigt": any(d["raw"].get("teamsubmission") and d["expected"] != "none"
                                                                  and d["expected"]["done"] for d in dls),
        "Frist: Entwurf → nicht erledigt": any(d["raw"].get("submissionstatus") == "draft" for d in dls),
        "Frist: Test mit Prüfungswort → klausur": any(d["modname"] == "quiz" and d["expected"] != "none"
                                                       and d["expected"]["kind"] == "klausur" for d in dls),
        "Kurs-Termin Klausur mit Ort": any(e["expected"]["kind"] == "klausur" and e["expected"].get("location")
                                          for mc in manifest["courses"] for e in mc.get("events", [])),
        "Ankündigung im Nachrichtenforum": any(mc.get("announcements") for mc in manifest["courses"]),
    })
    for name, present in cases.items():
        check(present, f"Grenzfall fehlt in den Testdaten: {name}")

    for p in problems:
        print("FEHLER", p)
    print(f"Manifest-Abgleich: {ok} Prüfungen ok, {len(problems)} Fehler "
          f"({len(manifest['courses'])} Kurse, {len(files)} Dateien, {len(cases)} Grenzfälle)")
    return 1 if problems else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        if "invalidrecord" in str(e):
            # z. B. nach „moodle.sh reset“: das Manifest nennt Kurse, die es im Test-Moodle nicht mehr gibt
            print(f"Manifest passt nicht zum Test-Moodle ({e}): bash moodle.sh testdata neu ausführen", file=sys.stderr)
            sys.exit(1)
        raise
