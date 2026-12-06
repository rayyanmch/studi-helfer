"""Golden-Test für den ILIAS-Abruf auf dem Mac-Weg (docs/moodle/LOOP.md, „Werkzeuge“; erste Aufgabe in M3).

Der Abruf läuft wie aus Electron: `studi_sync sync` als eigener Prozess, PFERD als Unterprozess, Abbrechen per SIGTERM
an die pid aus state.json. Nur ILIAS selbst ist ersetzt (PFERD-Crawler „local“, Anmeldung, Schlüsselbund und Netz
gesperrt bzw. aufgezeichnet, siehe tests/golden_sync.py). Das Ergebnis jedes Laufs (Ausgabe, neuer `runs.jsonl`-Eintrag
ohne Zeiten, `state.json`, Ordnerbaum, alte Fassungen, Dateien im Datenordner, echte `pferd.cfg`, Aufrufe der
Attrappen, alle Log-Zeilen von sync.py außer PFERDs eigener Ausgabe) wird mit einer Aufnahme verglichen, die **vor**
der ersten Änderung an sync.py entstand (`tests/fixtures/golden/ilias_sync_mac.json`).

Ändert eine Moodle-Weiche das Ergebnis eines ILIAS-Laufs, schlägt der Test fehl. Ist eine Änderung gewollt (z. B. ein
behobener Fehler aus „Bekannte ILIAS-Annahmen“), neu aufnehmen und den Grund in docs/moodle/STATUS.md festhalten:

    cd services/ilias-sync && GOLDEN_UPDATE=1 .venv/bin/python -m unittest tests.test_golden_ilias -v
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
import unicodedata
import unittest
from pathlib import Path
from typing import Any, Callable, Optional

HERE = Path(__file__).resolve().parent
WRAPPER = HERE / "golden_sync.py"
GOLDEN = HERE / "fixtures" / "golden" / "ilias_sync_mac.json"
NOW = "2026-12-14T08:00:00"  # Montag früh: Fristen-Erinnerung aktiv (6–21 Uhr)
TIME_KEYS = {"id", "start", "end", "duration", "lastEnd", "startedAt", "etaAt", "waitingUntil", "retryAt", "updatedAt"}
STATE_KEYS = {"running", "pid", "trigger", "startedAt", "currentCourse", "order", "courses", "initialCourses",
              "etaSeconds", "etaAt"}


def blank_pdf(width: int, height: int) -> bytes:
    """Leere einseitige PDF, Byte für Byte fest (unabhängig von der pypdf-Fassung)."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Resources << >> >>".encode()]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:12]


def kill_group(proc: "subprocess.Popen[str]") -> None:
    """Hülle samt PFERD-Unterprozess beenden (eigene Prozessgruppe), nur im Fehlerfall."""
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=10)


class Workspace:
    """Eigener Temp-Ordner je Ablauf: Datenordner (config.json ohne echtes Konto, Zeitplan und Mitteilungen aus,
    schedule-set), Zielordner, Quelle für den local-Crawler, Zuhause."""

    def __init__(self, name: str):
        self.root = tests.TEST_ROOT / f"golden-{name}"
        self.data, self.target, self.src, self.home = (self.root / n for n in ("data", "Uni", "src", "home"))
        for d in (self.data, self.target, self.src, self.home):
            d.mkdir(parents=True)
        (self.data / "schedule-set").write_text("")
        self.calls = self.root / "calls.json"
        self.config = {
            "username": "golden-test", "targetDir": str(self.target), "notifications": False, "randomDelayMin": 0,
            "schedule": {"enabled": False, "every": "daily", "time": "07:00"},
            "courses": [
                {"id": "crs-101", "kind": "crs", "refId": "101", "title": "[WS26/27] Kurs A", "folder": "Kurs A",
                 "selected": True, "videos": True},
                {"id": "grp-202", "kind": "grp", "refId": "202", "title": "[SoSe26] Übung: Analysis/Lineare Algebra",
                 "selected": True},  # ohne folder: Ordnername aus dem Titel (folder_name), Gruppe: goto-Adresse
                {"id": "crs-303", "kind": "crs", "refId": "303", "title": "Nicht gewählt", "folder": "C",
                 "selected": False},
            ],
        }
        self.save_config()

    def save_config(self) -> None:
        (self.data / "config.json").write_text(json.dumps(self.config, ensure_ascii=False, indent=1))

    def put(self, rel: str, content: bytes | str, mtime: Optional[float] = None) -> Path:
        p = self.src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content.encode() if isinstance(content, str) else content)
        if mtime is not None:
            os.utime(p, (mtime, mtime))
        return p

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("GOLDEN_") and k not in ("ORDO_INPROCESS", "ORDO_PLATFORM", "ORDO_LEARNMODS")}
        # GOLDEN_DOWNLOAD_DELAY 0.2: jede geladene Datei braucht 0,1–0,2 s, damit Kurse mit Downloads eine Dauer > 0
        # haben (course_history verwirft 0) und die Restzeit aus der Geschichte in der Aufnahme sichtbar wird
        env.update(STUDI_DATA_DIR=str(self.data), HOME=str(self.home), GOLDEN_SRC=str(self.src),
                   GOLDEN_CALLS=str(self.calls), GOLDEN_NOW=NOW, GOLDEN_DOWNLOAD_DELAY="0.2",
                   PYTHONDONTWRITEBYTECODE="1")
        env.update(extra)
        return env

    def runs(self) -> list[str]:
        try:
            return (self.data / "runs.jsonl").read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []

    def start(self, *args: str, **env: str) -> "subprocess.Popen[str]":
        self.calls.unlink(missing_ok=True)
        (self.data / "logs" / "current.log").unlink(missing_ok=True)  # nur die Zeilen dieses Laufs
        self._runs_before = len(self.runs())
        # Arbeitsordner wie Electron in der Entwicklung (backend.js: cwd = services/ilias-sync, `python -m studi_sync`);
        # eigene Prozessgruppe nur, damit ein hängender Lauf samt PFERD sicher beendet werden kann
        return subprocess.Popen([sys.executable, str(WRAPPER), "sync", *args], cwd=str(HERE.parent), env=self.env(**env),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)

    def run(self, *args: str, **env: str) -> dict[str, Any]:
        proc = self.start(*args, **env)
        try:
            out, err = proc.communicate(timeout=90)
        finally:
            kill_group(proc)
        return self.snapshot(proc.returncode, out, err)

    def state(self) -> dict[str, Any]:
        try:
            return json.loads((self.data / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # ------------------------------------------------------------------ Ergebnis eines Laufs, ohne Zeiten

    def snapshot(self, rc: int, out: str, err: str) -> dict[str, Any]:
        stdout = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
        new_runs = [json.loads(line) for line in self.runs()[self._runs_before:]]
        for r in new_runs:
            for key in ("added", "changed", "deleted"):
                r[key] = sorted(r[key], key=lambda e: (e["course"], e["path"]))
            r["problems"] = sorted(r["problems"], key=lambda p: (p.get("course") or "", p["message"]))
        tree = {str(p.relative_to(self.target)): [p.stat().st_size, sha(p)]
                for p in sorted(self.target.rglob("*")) if p.is_file() and not p.name.startswith(".")}
        hidden = sorted(str(p.relative_to(self.target)) for p in self.target.rglob(".*"))
        versions_dir = self.data / "versions"
        versions = {str(p.relative_to(versions_dir)): sha(p)
                    for p in sorted(versions_dir.rglob("*")) if p.is_file()} if versions_dir.is_dir() else {}
        data_files = sorted(p.name + ("/" if p.is_dir() else "") for p in self.data.iterdir())
        logs_dir = self.data / "logs"
        log_files = sorted(p.name for p in logs_dir.iterdir()) if logs_dir.is_dir() else []
        try:
            raw_log = (self.data / "logs" / "current.log").read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            raw_log = []
        log, inside = [], False  # alles außer PFERDs eigener Ausgabe (zwischen den Marken der Hülle)
        for line in raw_log:
            if line == "<golden:pferd>":
                inside = True
                log.append("<PFERD>")
            elif line == "</golden:pferd>":
                inside = False
            elif not inside and line.strip():
                log.append(line)
        calls = json.loads(self.calls.read_text()) if self.calls.exists() else None
        if calls:  # gesperrte Ziele als Zähler (beim Warten auf das Netz sind es sonst Hunderte gleiche Zeilen)
            counts: dict[str, int] = {}
            for host in calls["blocked"]:
                counts[host] = counts.get(host, 0) + 1
            calls["blocked"] = counts
        snap = {
            "rc": rc, "stdout": stdout, "runs": new_runs, "state": self.state(), "tree": tree, "hidden": hidden,
            "versions": versions, "dataFiles": data_files, "logFiles": log_files, "calls": calls, "log": log,
        }
        if rc not in (0, 1) or "Traceback" in err:
            snap["stderr"] = err.strip().splitlines()[-5:]
        return normalize(snap, self.root)


def normalize(obj: Any, root: Path, key: str = "") -> Any:
    if isinstance(obj, dict):  # Schlüssel auch (z. B. Pfade alter Fassungen mit Zeitstempel)
        return {normalize(k, root): normalize(v, root, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [normalize(v, root, key) for v in obj]
    if key in TIME_KEYS and (isinstance(obj, (int, float)) and not isinstance(obj, bool) or
                             isinstance(obj, str) and obj.isdigit()):
        return "<t>"
    if key == "pid" and isinstance(obj, int):
        return "<pid>"
    if key == "etaSeconds" and isinstance(obj, (int, float)) and not isinstance(obj, bool):
        return "<eta>"  # Wert hängt an gemessenen Dauern; ob es eine Schätzung gibt, nicht
    if isinstance(obj, str):
        for form in sorted({str(root.resolve()), str(root)}, key=len, reverse=True):  # längere zuerst (/private/var)
            obj = obj.replace(form, "<root>")
        obj = re.sub(r"@\d{8}-\d{6}", "@<stamp>", obj)
        obj = re.sub(r"^(Fertig: .*, )\d+ s$", r"\1<t> s", obj)
    return obj


def wait_for(cond: Callable[[], bool], timeout: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return
        time.sleep(0.05)
    raise TimeoutError("Bedingung nicht erreicht")


def children_of(pid: int) -> list[int]:
    r = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True)
    return [int(x) for x in r.stdout.split()]


def fill_course_a(ws: Workspace) -> None:
    ws.put("101/Woche 1/Folien 1.pdf", blank_pdf(842, 595), mtime=1_790_000_000)
    ws.put("101/Woche 1/Blatt 1.txt", "Übungsblatt 1\n" * 50, mtime=1_790_000_100)
    ws.put("101/Woche 2/Blatt 2.txt", "Übungsblatt 2\n" * 60, mtime=1_790_000_200)
    ws.put(unicodedata.normalize("NFD", "101/Woche 2/Lösung 1.txt"), "Lösung\n" * 10, mtime=1_790_000_300)
    ws.put("101/Organisatorisches/.DS_Store", "x")   # versteckt: Transform „\..+ → !“
    ws.put("101/Organisatorisches/seite.html", "<p>")  # HTML: Transform „.+\.html → !“
    ws.put("101/Organisatorisches/Termine.txt", "Vorlesung Mi 10:00\n", mtime=1_790_000_400)


def deadline(cid: str, title: str, day: str, time_: str) -> dict[str, Any]:
    return {"id": f"{cid}|{title.lower()}|{day}", "courseId": cid, "title": title, "date": day, "time": time_,
            "kind": "abgabe", "category": "exercise", "source": "ILIAS calendar", "start": f"{day}T10:00:00+01:00",
            "url": None, "location": None}


class GoldenIliasTest(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self.assertNotEqual(os.geteuid(), 0, "nicht als root starten: der Fall „Datei ohne Leserecht“ braucht das")

    def locked_run(self, ws: Workspace, rel: str, *args: str, **env: str) -> dict[str, Any]:
        """Lauf mit einer Datei ohne Leserecht in der Quelle (PFERD meldet „Error … Permission denied: '<Pfad>'“)."""
        locked = ws.put(rel, "geheim\n", mtime=1_790_102_000)
        locked.chmod(0)
        try:
            return ws.run(*args, **env)
        finally:
            locked.chmod(0o644)
            locked.unlink()

    def test_ablauf_wie_aufgenommen(self) -> None:
        """Elf Läufe nacheinander in einem Datenordner (Geschichte zählt mit), je Lauf Vergleich mit der Aufnahme."""
        ws = Workspace("ablauf")
        fill_course_a(ws)
        ws.put("202/Blatt 1.txt", "Gruppe\n" * 20, mtime=1_790_001_000)
        # Logs: eines älter als 30 Tage (räumt sync.py weg), eines von gestern (bleibt)
        (ws.data / "logs").mkdir()
        for name, age_days in (("2026-10-01.log", 40), ("2026-12-13.log", 1)):
            old = ws.data / "logs" / name
            old.write_text("alt\n")
            os.utime(old, (time.time() - age_days * 86400,) * 2)
        got: dict[str, Any] = {}

        # Erster Import mit gelingender ILIAS-Anmeldung: Fristen vorab, Kalender und Selbstlerneinheiten laufen durch
        got["01-erster-import"] = ws.run(GOLDEN_ILIAS_OK="1")
        got["02-zweiter-lauf"] = ws.run()

        ws.put("101/Woche 1/Blatt 1.txt", "Übungsblatt 1 (korrigiert)\n" * 50, mtime=1_790_100_100)
        ws.put("101/Woche 3/Blatt 3.txt", "Übungsblatt 3\n" * 70, mtime=1_790_100_200)
        got["03-geaendert-und-neu"] = ws.run()

        # Automatischer Lauf mit Mitteilung und Fristen-Erinnerung (offene Abgaben heute/morgen aus deadlines.json;
        # erledigte und ausgeblendete fallen weg, danach steht alles in reminders-sent.json)
        ws.put("202/Blatt 2.txt", "Gruppe 2\n" * 20, mtime=1_790_101_000)
        (ws.data / "deadlines.json").write_text(json.dumps({"updatedAt": 1, "deadlines": [
            deadline("crs-101", "Blatt 9", "2026-12-14", "by 10:00"),
            deadline("grp-202", "Essay", "2026-12-15", "by midnight"),
            deadline("crs-101", "Erledigt", "2026-12-14", "by 12:00"),
            deadline("crs-101", "Ausgeblendet", "2026-12-15", "by 12:00"),
            deadline("crs-101", "Übermorgen", "2026-12-16", "by 12:00"),
        ]}))
        (ws.data / "deadlines-done.json").write_text(json.dumps({"done": {"crs-101|erledigt|2026-12-14": True}}))
        (ws.data / "custom-events.json").write_text(json.dumps({"events": [], "hidden": ["crs-101|ausgeblendet|2026-12-15"]}))
        got["04-auto-mitteilung-und-erinnerung"] = ws.run("--auto", GOLDEN_NOTIFY="1")

        # Fehler in einem Kurs (automatisch: Mitteilung „Couldn't check …“); dazu genau eine neue offene Abgabe heute,
        # die Erinnerung nimmt dann den Satz für eine Frist („Due today: …“)
        data = json.loads((ws.data / "deadlines.json").read_text())
        data["deadlines"].append(deadline("grp-202", "Blatt 10", "2026-12-14", "by 14:00"))
        (ws.data / "deadlines.json").write_text(json.dumps(data))
        got["05-auto-fehler-in-einem-kurs"] = self.locked_run(ws, "101/Woche 4/Gesperrt.txt", "--auto", GOLDEN_NOTIFY="1")
        # Anmeldefehler: die Fehlerzeile enthält „Login failed“ (aus dem Dateinamen) → AUTH_ERRORS → Status login
        # (Mitteilungen hier über den Standardwert von sync.py: Feld „notifications“ fehlt in der Konfiguration)
        got["06-auto-anmeldung-abgelaufen"] = self.locked_run(ws, "101/Woche 5/Login failed.txt", "--auto",
                                                              GOLDEN_NOTIFY="default")

        # Offline: echtes wait_for_network gegen die Netzsperre (Uhr stellt nur vor); manuell = 1 Versuch, 20 s
        got["07-offline-manuell"] = ws.run(GOLDEN_OFFLINE="1", GOLDEN_FAST_CLOCK="1")
        # Automatisch: 3 Versuche je 300 s mit 10 min Pause; Internet geht, nur ILIAS nicht → iliasDown, keine Mitteilung
        got["08-auto-offline-ilias-down"] = ws.run("--auto", GOLDEN_OFFLINE="1", GOLDEN_FAST_CLOCK="1",
                                                    GOLDEN_INTERNET="1", GOLDEN_NOTIFY="1")

        # Läuft die App (app.pid eines lebenden Prozesses), schickt sync.py keine Mitteilung und keine Erinnerung
        ws.put("202/Blatt 3.txt", "Gruppe 3\n" * 20, mtime=1_790_103_000)
        (ws.data / "app.pid").write_text(str(os.getpid()))
        try:
            got["09-auto-app-laeuft"] = ws.run("--auto", GOLDEN_NOTIFY="1")
        finally:
            (ws.data / "app.pid").unlink()

        ws.config["randomDelayMin"] = 1
        ws.save_config()
        proc = ws.start("--auto", GOLDEN_DELAY="30")
        try:
            wait_for(lambda: "waitingUntil" in ws.state())
            waiting = ws.state()
            self.assertEqual(waiting["pid"], proc.pid)  # vor dem Signal: nie einen fremden Prozess treffen
            time.sleep(0.5)  # erst schlafen lassen: SIGTERM vor dem try um time.sleep wäre ein anderer Fall
            os.kill(waiting["pid"], signal.SIGTERM)  # wie Electron (backend.js): an die pid aus state.json
            out, err = proc.communicate(timeout=30)
        finally:
            kill_group(proc)
        got["10-abbruch-in-der-wartezeit"] = {**ws.snapshot(proc.returncode, out, err),
                                              "stateWaiting": normalize(waiting, ws.root)}
        ws.config["randomDelayMin"] = 0

        del ws.config["username"]
        ws.save_config()
        got["11-ohne-anmeldung"] = ws.run()

        if os.environ.get("GOLDEN_UPDATE") == "1":
            GOLDEN.parent.mkdir(parents=True, exist_ok=True)
            GOLDEN.write_text(json.dumps(got, indent=1, ensure_ascii=True, sort_keys=True) + "\n")
        want = json.loads(GOLDEN.read_text())
        self.assertEqual(sorted(got), sorted(want))
        for name in sorted(want):
            with self.subTest(lauf=name):
                self.assertEqual(json.loads(json.dumps(got[name])), want[name])

    def test_restzeit_aus_der_geschichte(self) -> None:
        """course_history() und Run.eta() direkt (im Golden-Lauf hängen die Dauern an der Messung): Median der letzten
        drei normalen Läufe je Kurs, erste Importe, Fehler und Dauer 0 zählen nicht; ohne Grundlage keine Schätzung."""
        from studi_sync import sync
        from studi_sync.common import RUNS

        def entry(courses: dict[str, Any], initial: tuple[str, ...] = ()) -> str:
            return json.dumps({"courses": courses, "initialCourses": list(initial)})

        done = lambda d: {"status": "done", "duration": d}  # noqa: E731
        lines = [entry({"crs-1": done(99)}, initial=("crs-1",)), entry({"crs-1": done(10), "crs-2": done(5)}),
                 "{kaputt", entry({"crs-1": done(30), "crs-2": {"status": "error", "duration": 50}}),
                 entry({"crs-1": done(20), "crs-2": done(0.0)}), entry({"crs-1": done(40)})]
        backup = RUNS.read_bytes() if RUNS.exists() else None
        try:
            RUNS.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertEqual(sync.course_history(), {"crs-1": 30.0, "crs-2": 5.0})  # crs-1: Median aus 30, 20, 40
            courses = [{"id": "crs-1", "title": "A"}, {"id": "crs-2", "title": "B"}]
            self.assertEqual(sync.Run("manual", courses).eta(), 35)
            run = sync.Run("manual", courses)
            run.start_course("crs-1")  # läuft gerade, kaum Zeit vergangen: volle 30 s + 5 s für den wartenden Kurs
            self.assertEqual(run.eta(), 35)
            self.assertIsNone(sync.Run("manual", [*courses, {"id": "crs-3", "title": "C"}]).eta())  # crs-3 ohne Grundlage
            first = sync.Run("manual", courses)
            first.initial.add("crs-1")  # erster Import zählt die Geschichte nicht
            self.assertIsNone(first.eta())
        finally:
            if backup is None:
                RUNS.unlink(missing_ok=True)
            else:
                RUNS.write_bytes(backup)

    def test_abbruch_waehrend_des_abrufs(self) -> None:
        """SIGTERM an die pid aus state.json mitten im Laden (wie „Stop“ in der App): PFERD wird beendet, der Lauf endet
        sauber als cancelled, fertige Dateien bleiben und stehen im Eintrag. Wie viele es sind, hängt am Zeitpunkt,
        deshalb nur Regeln."""
        ws = Workspace("abbruch")
        for i in range(30):
            ws.put(f"101/Neu/Datei {i:02}.txt", f"{i}\n" * 100)
        ws.put("202/Blatt 1.txt", "Gruppe\n")
        proc = ws.start(GOLDEN_DOWNLOAD_DELAY="0.25")
        try:
            wait_for(lambda: (ws.state().get("courses") or {}).get("crs-101", {}).get("added", 0) >= 3, timeout=60)
            mid = ws.state()
            self.assertEqual(mid["pid"], proc.pid)  # vor dem Signal: nie einen fremden Prozess treffen
            t0 = time.time()
            os.kill(mid["pid"], signal.SIGTERM)  # wie Electron (backend.js): an die pid aus state.json
            out, err = proc.communicate(timeout=30)
        finally:
            kill_group(proc)
        took = time.time() - t0
        # Zwischenstand, wie ihn Electron liest
        self.assertEqual(set(mid), STATE_KEYS)
        self.assertEqual((mid["running"], mid["trigger"], mid["currentCourse"], mid["order"], mid["initialCourses"]),
                         (True, "manual", "crs-101", ["crs-101", "grp-202"], ["crs-101", "grp-202"]))
        self.assertEqual((mid["courses"]["crs-101"]["status"], mid["courses"]["grp-202"]["status"]), ("running", "waiting"))

        snap = ws.snapshot(proc.returncode, out, err)
        run = snap["runs"][0]
        on_disk = [p for p in snap["tree"] if p.startswith("Kurs A/Neu/")]
        self.assertEqual(snap["rc"], 0, snap)
        self.assertEqual((snap["stdout"][-1]["type"], snap["stdout"][-1]["status"]), ("result", "cancelled"))
        self.assertEqual(run["status"], "cancelled")
        self.assertEqual({k: v["status"] for k, v in run["courses"].items()},
                         {"crs-101": "cancelled", "grp-202": "cancelled"})
        self.assertTrue(0 < len(on_disk) < 30, on_disk)
        self.assertEqual(sorted(e["path"] for e in run["added"]), sorted(p.removeprefix("Kurs A/") for p in on_disk))
        self.assertEqual(snap["state"], {"running": False, "lastEnd": "<t>", "lastStatus": "cancelled"})
        # Halbe Dateien sieht niemand: PFERD lädt in eine versteckte Temp-Datei. Bekannt (Stand vor M3, kein
        # Rückschritt): beim Abbruch per SIGTERM bleibt die gerade geladene als „.<Name>.tmp.<zufall>“ liegen.
        leftovers = [h for h in snap["hidden"] if not h.endswith("/.report")]
        self.assertTrue(all(re.fullmatch(r"Kurs A/Neu/\.Datei \d\d\.txt\.tmp\.[a-z0-9_]+", h) for h in leftovers), leftovers)
        self.assertLessEqual(len(leftovers), 1, leftovers)
        self.assertLess(took, 10)
        self.assertEqual((snap["calls"]["blocked"], snap["calls"]["http"]), ({}, []))
        self.assertEqual(snap["calls"]["ilias.login"], [["golden-test", False]])  # nur „Fristen vorab“ (erster Import)
        self.assertEqual(snap["log"][-1], "Fertig: cancelled, %d neu, <t> s" % len(on_disk))

        again = ws.run()  # nächster Lauf holt den Rest
        run = again["runs"][0]
        self.assertEqual(run["status"], "ok", again)
        self.assertEqual(len([p for p in again["tree"] if p.startswith("Kurs A/Neu/")]), 30)
        self.assertEqual(sorted(e["path"] for e in run["added"] if e["course"] == "crs-101"),
                         sorted(f"Neu/Datei {i:02}.txt" for i in range(30) if f"Kurs A/Neu/Datei {i:02}.txt" not in snap["tree"]))
        self.assertEqual(run["initialCourses"], ["grp-202"])  # die Gruppe kam vor dem Abbruch nicht dran

    def test_pferd_stirbt_mitten_im_lauf(self) -> None:
        """PFERD-Unterprozess wird hart beendet (SIGKILL, kein Bericht): heutiges Verhalten von _after_pferd ist, dass
        der laufende Kurs ohne Fehlerzeile als done gilt, der noch wartende als error, der Lauf als error (Exit -9)."""
        ws = Workspace("pferd-stirbt")
        for i in range(30):
            ws.put(f"101/Neu/Datei {i:02}.txt", f"{i}\n" * 100)
        ws.put("202/Blatt 1.txt", "Gruppe\n")
        proc = ws.start(GOLDEN_DOWNLOAD_DELAY="0.25")
        try:
            wait_for(lambda: (ws.state().get("courses") or {}).get("crs-101", {}).get("added", 0) >= 3, timeout=60)
            kids = children_of(proc.pid)
            self.assertEqual(len(kids), 1, kids)  # genau ein pferd-run
            os.kill(kids[0], signal.SIGKILL)
            out, err = proc.communicate(timeout=30)
        finally:
            kill_group(proc)
        snap = ws.snapshot(proc.returncode, out, err)
        run = snap["runs"][0]
        on_disk = [p for p in snap["tree"] if p.startswith("Kurs A/Neu/")]
        self.assertEqual((snap["rc"], run["status"], run["exit"]), (0, "error", -9), snap)
        self.assertEqual({k: v["status"] for k, v in run["courses"].items()}, {"crs-101": "done", "grp-202": "error"})
        self.assertEqual(run["problems"], [])
        self.assertTrue(0 < len(on_disk) < 30, on_disk)
        self.assertEqual(sorted(e["path"] for e in run["added"]), sorted(p.removeprefix("Kurs A/") for p in on_disk))
        self.assertEqual(snap["state"], {"running": False, "lastEnd": "<t>", "lastStatus": "error"})
        # Schritte nach dem Abruf laufen wie bei jedem Fehler-Lauf
        self.assertEqual(snap["log"][snap["log"].index("<PFERD>") + 1:], [
            "Fristen konnten nicht aktualisiert werden: AppError: Can't reach ILIAS. Check your internet connection and try again.",
            "Fristen aus Übungsblättern (Regeln): 0", "Termine aus weiteren Kalendern: 0",
            "Stundenplan aus Orga-Folien: 0 Wochentermine", "Lernmodule: 0 gefunden, 0 geprüft, 0 neu geholt",
            "Fertig: error, %d neu, <t> s" % len(on_disk)])


if __name__ == "__main__":
    unittest.main()
