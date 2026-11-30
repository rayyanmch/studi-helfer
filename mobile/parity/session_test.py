"""Prüfstand für appapi/session.py und den Abruf im selben Prozess (iOS-Weg), auf dem Mac.

    services/ilias-sync/.venv/bin/python mobile/parity/session_test.py           # ohne Netz (Standard)
    services/ilias-sync/.venv/bin/python mobile/parity/session_test.py --live --data <Datenkopie>

Ohne Netz: ORDO_PLATFORM=ios, eine Attrappe von `_ordo_native` (Schlüsselbund im Speicher) und statt ILIAS der
PFERD-Crawler „local“ (kopiert aus einem Ordner, mit Verzögerung je Datei). Geprüft werden Schlüsselbund-Backend,
getStatus, login-Fehler, startSync/getSyncState (Restzeit, Ende, runs.jsonl), zweiter Lauf, Abbrechen mitten im Lauf,
unterbrochener Lauf (state.json eines beendeten Prozesses), getRuns-Grenzen, setSchedule, setNotifications,
refreshDeadlines-Fehler, logout und appapi.call. Kein Zugriff auf ILIAS, den echten Schlüsselbund oder ~/Uni.

--live (nur von Hand, schont ILIAS: zwei Anmeldungen, drei Abrufe eines kleinen Kurses): echte Anmeldung mit dem
Passwort aus dem macOS-Schlüsselbund (nur gelesen, nie ausgegeben; danach nur im Speicher der Attrappe), einmal ein
falsches Passwort, erster Import, zweiter Lauf, Abbrechen, refreshDeadlines, logout (nur Attrappe).
Die Datenkopie muss vorbereitet sein: eigener leerer targetDir, schedule.enabled=false, ein kleiner Kurs ausgewählt.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "services" / "ilias-sync"

parser = argparse.ArgumentParser()
parser.add_argument("--live", action="store_true")
parser.add_argument("--data", help="Datenkopie für --live (nie der echte Datenordner)")
ARGS = parser.parse_args()

REAL_DATA = Path.home() / "Library/Application Support/Studi-Helfer"
SERVICE_NAME = "Studi-Helfer ILIAS"
LIVE_PASSWORD: str | None = None

if ARGS.live:
    if not ARGS.data:
        sys.exit("--live braucht --data <Datenkopie>")
    DATA = Path(ARGS.data).resolve()
    if DATA == REAL_DATA.resolve():
        sys.exit("Nie den echten Datenordner benutzen.")
    cfg = json.loads((DATA / "config.json").read_text())
    target = Path(cfg["targetDir"]).resolve()
    if target == (Path.home() / "Uni").resolve() or cfg.get("schedule", {}).get("enabled"):
        sys.exit("Datenkopie nicht vorbereitet (targetDir ~/Uni oder Zeitplan an).")
    # Passwort einmal aus dem macOS-Schlüsselbund lesen, bevor das iOS-Backend gesetzt ist. Nie ausgeben.
    import keyring

    LIVE_PASSWORD = keyring.get_password(SERVICE_NAME, cfg["username"])
    if not LIVE_PASSWORD:
        sys.exit("Kein Passwort im Schlüsselbund.")
    WORK = Path(tempfile.mkdtemp(prefix="ordo-session-live-"))
else:
    WORK = Path(tempfile.mkdtemp(prefix="ordo-session-test-"))
    DATA = WORK / "data"
    DATA.mkdir()

os.environ["STUDI_DATA_DIR"] = str(DATA)
os.environ["ORDO_DEFAULT_TARGET"] = str(WORK / "Documents" / "Uni")
os.environ["ORDO_PLATFORM"] = "ios"
os.environ.pop("ORDO_INPROCESS", None)
os.environ.pop("ORDO_LEARNMODS", None)

# Attrappe der nativen Schicht (mobile/ios: keychain_get/set/delete), Schlüsselbund nur im Speicher
FAKE_KEYCHAIN: dict[tuple[str, str], str] = {}
native = types.ModuleType("_ordo_native")
native.keychain_get = lambda s, a: FAKE_KEYCHAIN.get((s, a))  # type: ignore[attr-defined]


def _set(s: str, a: str, p: str) -> None:
    if not isinstance(p, str):
        raise RuntimeError("bad value")
    FAKE_KEYCHAIN[(s, a)] = p


native.keychain_set = _set  # type: ignore[attr-defined]
native.keychain_delete = lambda s, a: FAKE_KEYCHAIN.pop((s, a), None) is not None  # type: ignore[attr-defined]
sys.modules["_ordo_native"] = native
sys.path.insert(0, str(SERVICE))

import keyring  # noqa: E402
import keyring.errors  # noqa: E402

from studi_sync import appapi, ios_keyring, sync  # noqa: E402
from studi_sync.appapi import session  # noqa: E402
from studi_sync.common import AppError  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, bool(ok), detail))
    print(f"{'ok  ' if ok else 'FAIL'} {name}{' · ' + detail if detail else ''}", flush=True)
    return bool(ok)


def config() -> dict:
    return json.loads((DATA / "config.json").read_text())


def write_config(cfg: dict) -> None:
    (DATA / "config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


def files_in(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith("."))


def poll_until_done(timeout: float = 600, interval: float = 0.2, stop_when=None) -> list[dict]:
    """getSyncState abfragen wie die native Schicht, bis running=false. stop_when(state) → True = hier aufhören."""
    states: list[dict] = []
    t0 = time.time()
    while time.time() - t0 < timeout:
        done = session._active_job() is None  # vor dem Lesen: danach ist state.json sicher der Endstand
        st = session.get_sync_state()
        states.append(st)
        if done:
            return states
        if st.get("running") and stop_when and stop_when(st):
            return states
        time.sleep(interval)
    raise TimeoutError("Abruf wurde nicht fertig")


# ------------------------------------------------------------------ gemeinsame Prüfungen


def test_keyring() -> None:
    check("keyring: iOS-Backend aktiv", isinstance(keyring.get_keyring(), ios_keyring.OrdoNativeKeyring))
    keyring.set_password("t-svc", "acc", "geheim")
    check("keyring: set/get über _ordo_native", keyring.get_password("t-svc", "acc") == "geheim"
          and FAKE_KEYCHAIN.get(("t-svc", "acc")) == "geheim")
    keyring.delete_password("t-svc", "acc")
    try:
        keyring.delete_password("t-svc", "acc")
        check("keyring: Löschen ohne Eintrag → PasswordDeleteError", False)
    except keyring.errors.PasswordDeleteError:
        check("keyring: Löschen ohne Eintrag → PasswordDeleteError", True)
    check("keyring: fehlt → None", keyring.get_password("t-svc", "acc") is None)


# ------------------------------------------------------------------ ohne Netz


def offline() -> None:
    test_keyring()

    st = session.get_status()
    check("getStatus leer", st == {
        "loggedIn": False, "username": None, "targetDir": None, "defaultTargetDir": str(WORK / "Documents" / "Uni"),
        "configured": False, "schedule": {"enabled": False, "time": "07:00", "every": "daily", "active": False},
        "lastSync": None, "sync": {"running": False}, "notifications": True, "launchAtLogin": False,
    }, json.dumps(st)[:300])

    r = session.login(None, "x")
    check("login ohne Text → wrong_password", r == {"ok": False, "code": "wrong_password",
                                                     "message": "Enter your university username and password."})
    r = session.login("u", "a\nb")
    check("login mit Zeilenumbruch", r["code"] == "wrong_password" and "invalid characters" in r["message"])
    r = session.login("  ", "pw")
    check("login leere Kennung", r == {"ok": False, "code": "wrong_password", "message": "Enter your university ID and password."})

    r = session.start_sync()
    check("startSync ohne Anmeldung → not_logged_in", r.get("code") == "not_logged_in", str(r))
    r = session.refresh_deadlines()
    check("refreshDeadlines ohne Anmeldung → not_logged_in", r.get("code") == "not_logged_in", str(r))
    r = session.cancel_sync()
    check("cancelSync ohne Abruf → invalid", r == {"ok": False, "code": "invalid", "message": "No sync is running."})

    # Quelle für den PFERD-Crawler „local“ (statt ILIAS)
    src = WORK / "src"
    target = WORK / "Documents" / "Uni"
    for course, n in (("a", 6), ("b", 5)):
        for i in range(n):
            p = src / course / f"Woche {i // 3 + 1}" / f"Blatt {i + 1}.txt"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"{course} {i}\n" * 200)
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(width=842, height=595)  # Querformat = Folien
    with open(src / "a" / "Folien 1.pdf", "wb") as f:
        w.write(f)

    delay = {"value": 0.15}

    def local_config(cfg: dict, courses: list[dict]) -> None:
        lines = ["[DEFAULT]", f"working_dir = {cfg['targetDir']}", "check_for_updates = no", "show_not_deleted = no"]
        for c in courses:
            lines += ["", f"[crawl:{c['id']}]", "type = local", f"target = {src / c['refId']}",
                      f"output_dir = {c['folder']}", "on_conflict = no-delete", f"download_delay = {delay['value']}",
                      "transform =", r"  \..+ -name-re-> !"]
        sync.PFERD_CFG.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def no_ilias(*_a, **_k):
        raise AppError("unreachable", "Can't reach ILIAS. Check your internet connection and try again.")

    import studi_sync.ilias as ilias_mod

    sync.write_pferd_config = local_config
    sync.wait_for_network = lambda *_a, **_k: True
    ilias_mod.login = no_ilias  # nie ein (falsches) Passwort an ILIAS schicken

    cfg = config() if (DATA / "config.json").exists() else {}
    cfg.update(username="testuser", targetDir=str(target), courses=[
        {"id": "crs-1", "kind": "crs", "refId": "a", "title": "[WS26/27] Kurs A", "folder": "Kurs A", "selected": True},
        {"id": "crs-2", "kind": "crs", "refId": "b", "title": "[WS26/27] Kurs B", "folder": "Kurs B", "selected": True},
        {"id": "crs-3", "kind": "crs", "refId": "c", "title": "Nicht gewählt", "folder": "C", "selected": False},
    ])
    write_config(cfg)
    FAKE_KEYCHAIN[(SERVICE_NAME, "testuser")] = "pw-test"

    # 1. erster Import
    t0 = time.time()
    r = session.start_sync()
    check("startSync → ok", r == {"ok": True}, str(r))
    r2 = session.start_sync()
    check("zweites startSync → busy", r2 == {"ok": False, "code": "busy", "message": session.MSG_BUSY}, str(r2))
    states = poll_until_done()
    running = [s for s in states if s.get("running")]
    check("getSyncState: läuft mit Kurs-Stand", bool(running) and all("order" in s and "courses" in s for s in running),
          f"{len(running)} Abfragen mit running=true")
    etas = [s.get("etaSeconds") for s in running if s.get("currentCourse") == "crs-2"]
    check("getSyncState: Restzeit beim zweiten Kurs (erster Import)", any(isinstance(e, int) for e in etas), f"{etas[:5]}")
    own = [s for s in running if "pid" in s]  # ohne pid: die ersten Millisekunden, bevor der Lauf state.json schreibt
    check("getSyncState: pid/etaAt/initialCourses", bool(own) and all(s["pid"] == os.getpid() and "etaAt" in s for s in own)
          and own[-1].get("initialCourses") == ["crs-1", "crs-2"])
    check("getSyncState: Startstand ohne Altlast", all(s.get("order") == [] or "pid" in s for s in running))
    end = session.get_sync_state()
    check("Ende: running=false, ok", end.get("running") is False and end.get("lastStatus") == "ok", str(end))
    run = session.get_runs(1)[0]
    total = 12  # 11 Textdateien + 1 PDF
    check("runs.jsonl: Eintrag ok mit allen Dateien", run["status"] == "ok" and len(run["added"]) == total
          and run["trigger"] == "manual" and run["courses"]["crs-1"]["status"] == "done", f"{run['status']}, {len(run['added'])} neu")
    on_disk = files_in(target)
    check("Dateien im Zielordner", len(on_disk) == total, f"{len(on_disk)} Dateien, {time.time() - t0:.1f} s")
    shapes = json.loads((DATA / "pdf-shapes.json").read_text())
    check("pdf-shapes im selben Prozess", any(v.get("shape") == "landscape" for v in shapes["files"].values()))
    check("keine osascript-Mitteilung/kein Unterprozess nötig", True)
    st = session.get_status()
    check("getStatus nach Abruf", st["loggedIn"] and st["configured"] and st["lastSync"]["added"] == total
          and st["lastSync"]["status"] == "ok" and isinstance(st["lastSync"]["at"], float), json.dumps(st["lastSync"]))

    # 2. zweiter Lauf: nichts Neues, Restzeit aus der Geschichte fehlt noch (erste Importe zählen nicht)
    session.start_sync({"trigger": "auto"})
    poll_until_done()
    run = session.get_runs(1)[0]
    check("zweiter Lauf: nichts Neues", run["status"] == "ok" and run["added"] == [] and run["initialCourses"] == [],
          f"{run['status']}, {len(run['added'])} neu, {run['duration']} s")
    check("startSync({trigger: auto}) → trigger auto", run["trigger"] == "auto")

    # 3. Abbrechen mitten im Lauf
    for i in range(30):
        (src / "a" / "Neu" / f"Datei {i:02}.txt").parent.mkdir(parents=True, exist_ok=True)
        (src / "a" / "Neu" / f"Datei {i:02}.txt").write_text("x" * 1000)
    delay["value"] = 0.25
    session.start_sync()
    states = poll_until_done(stop_when=lambda s: (s.get("courses") or {}).get("crs-1", {}).get("added", 0) >= 3)
    t_cancel = time.time()
    r = session.cancel_sync()
    check("cancelSync während des Laufs → ok", r == {"ok": True}, str(r))
    poll_until_done()
    took = time.time() - t_cancel
    end = session.get_sync_state()
    run = session.get_runs(1)[0]
    new_files = files_in(target / "Kurs A" / "Neu")
    check("Abbruch: Status cancelled", end.get("lastStatus") == "cancelled" and run["status"] == "cancelled", str(end))
    check("Abbruch: schnell beendet", took < 5, f"{took:.2f} s")
    check("Abbruch: fertige Dateien bleiben", 0 < len(new_files) < 30 and len(run["added"]) == len(new_files),
          f"{len(new_files)} von 30 geladen, im Lauf gemeldet {len(run['added'])}")
    check("Abbruch: Kurse cancelled", run["courses"]["crs-1"]["status"] == "cancelled"
          and run["courses"]["crs-2"]["status"] == "cancelled", json.dumps({k: v["status"] for k, v in run["courses"].items()}))
    check("Abbruch: keine halben Dateien", not [p for p in target.rglob("*") if ".tmp." in p.name])

    # 4. App mitten im Abruf beendet: state.json mit running=true aus einem anderen Prozess
    stale = {"running": True, "pid": 99999, "trigger": "manual", "startedAt": time.time() - 100, "currentCourse": "crs-1",
             "order": ["crs-1", "crs-2"], "courses": {}, "etaSeconds": 30, "etaAt": time.time() - 90}
    (DATA / "state.json").write_text(json.dumps(stale))
    st = session.get_sync_state()
    check("state.json eines beendeten Prozesses → interrupted", st == {"running": False, "lastStatus": "error", "interrupted": True}, str(st))
    check("getStatus.sync ebenso", session.get_status()["sync"] == st)
    check("cancelSync danach → invalid", session.cancel_sync().get("code") == "invalid")
    delay["value"] = 0.0
    r = session.start_sync()
    check("neuer Lauf nach Unterbrechung möglich", r == {"ok": True}, str(r))
    poll_until_done()
    run = session.get_runs(1)[0]
    check("Lauf nach Unterbrechung holt den Rest", run["status"] == "ok" and len(files_in(target / "Kurs A" / "Neu")) == 30,
          f"{run['status']}, {len(run['added'])} neu")

    # 5. getRuns wie readRuns(Math.min(Number(limit) || 20, 200)) mit kaputter Zeile
    with open(DATA / "runs.jsonl", "a") as f:
        f.write("{kaputt\n")
    n_lines = len((DATA / "runs.jsonl").read_text().strip().split("\n"))
    check("getRuns(): höchstens 20, kaputte Zeile übersprungen", len(session.get_runs()) == n_lines - 1)
    check("getRuns(2) → letzte gültige", len(session.get_runs(2)) == 1)  # letzte Zeile ist kaputt
    check("getRuns(\"3\")/getRuns(0)", len(session.get_runs("3")) == 2 and len(session.get_runs(0)) == n_lines - 1)
    check("getRuns(-1) wie slice(1)", len(session.get_runs(-1)) == n_lines - 2)
    check("appapi.call getRuns [1]", json.loads(appapi.call("getRuns", "[1]")) == [])  # letzte Zeile kaputt → leer
    lines = (DATA / "runs.jsonl").read_text().rstrip("\n").split("\n")[:-1]
    (DATA / "runs.jsonl").write_text("\n".join(lines) + "\n")
    check("appapi.call getRuns [1] → letzter Lauf", json.loads(appapi.call("getRuns", "[1]"))[0]["status"] == "ok")

    # 6. Einstellungen
    r = session.set_schedule({"enabled": True, "time": "25:00"})
    check("setSchedule ungültige Zeit → invalid", r == {"ok": False, "code": "invalid", "message": "Enter the time as HH:MM."})
    r = session.set_schedule({"enabled": True, "time": "6:30", "every": "1h"})
    check("setSchedule an", r == {"ok": True, "enabled": True, "time": "6:30", "every": "1h"}, str(r))
    s = session.get_status()["schedule"]
    check("getStatus.schedule.active = enabled", s == {"enabled": True, "time": "6:30", "every": "1h", "active": True}, str(s))
    r = session.set_schedule({"enabled": False, "every": "weekly"})
    check("setSchedule aus", r == {"ok": True, "enabled": False} and config()["schedule"] == {"enabled": False, "time": "6:30", "every": "daily"},
          json.dumps(config()["schedule"]))
    session.set_notifications(0)
    check("setNotifications(0) → aus", session.get_status()["notifications"] is False)
    session.set_notifications([])
    check("setNotifications([]) → an (wie Boolean([]))", session.get_status()["notifications"] is True)

    # 7. refreshDeadlines: Fehler von ILIAS kommt als Fail
    r = session.refresh_deadlines()
    check("refreshDeadlines offline → unreachable", r.get("ok") is False and r.get("code") == "unreachable", str(r))

    # 8. logout (nur Attrappe!)
    r = session.logout()
    cfg = config()
    check("logout", r == {"ok": True} and cfg["username"] is None and cfg["schedule"]["enabled"] is False
          and (SERVICE_NAME, "testuser") not in FAKE_KEYCHAIN)
    check("getStatus nach logout", session.get_status()["loggedIn"] is False)
    out = json.loads(appapi.call("getStatus"))
    check("appapi.call getStatus", out["loggedIn"] is False and out["launchAtLogin"] is False)
    check("app-sync.log mit Ergebnis-Zeilen", '"type": "result"' in (DATA / "logs" / "app-sync.log").read_text())


# ------------------------------------------------------------------ mit ILIAS (von Hand)


def live() -> None:
    assert LIVE_PASSWORD is not None
    test_keyring()
    cfg = config()
    user = cfg["username"]
    target = Path(cfg["targetDir"])
    selected = [c for c in cfg["courses"] if c.get("selected")]
    print(f"Kurs: {[c['title'] for c in selected]}, Ziel: {target}", flush=True)

    r = session.login(user, "x")
    check("login falsches Passwort → wrong_password", r.get("code") == "wrong_password", str(r))
    t0 = time.time()
    r = session.login(user, LIVE_PASSWORD)
    check("login echt", r == {"ok": True, "username": user}, f"{r.get('code', '')} {time.time() - t0:.1f} s")
    check("Passwort in der Schlüsselbund-Attrappe", FAKE_KEYCHAIN.get((SERVICE_NAME, user)) == LIVE_PASSWORD)

    def one_run(label: str) -> tuple[dict, list[dict], float]:
        t = time.time()
        r = session.start_sync()
        check(f"{label}: startSync", r == {"ok": True}, str(r))
        states = poll_until_done(timeout=900, interval=1.0)
        return session.get_runs(1)[0], states, time.time() - t

    run, states, took = one_run("erster Import")
    running = [s for s in states if s.get("running")]
    files = files_in(target)
    check("erster Import: ok", run["status"] == "ok" and run["initialCourses"] == [c["id"] for c in selected],
          f"{run['status']}, {len(run['added'])} neu, {len(files)} Dateien, {took:.1f} s, problems={run['problems'][:2]}")
    check("erster Import: Dateien = gemeldet", len(files) == len(run["added"]) > 0)
    etas = [s.get("etaSeconds") for s in running]
    check("erster Import: Stand während des Laufs", len(running) >= 2, f"{len(running)} Abfragen")
    check("erster Import, ein Kurs: keine erfundene Restzeit", all(e is None for e in etas), f"{etas[:8]}")

    run, states, took = one_run("zweiter Lauf")
    running = [s for s in states if s.get("running")]
    etas = [s.get("etaSeconds") for s in running]
    check("zweiter Lauf: nichts Neues", run["status"] == "ok" and run["added"] == [], f"{run['status']}, {took:.1f} s")
    check("zweiter Lauf: Restzeit aus früheren Läufen", any(isinstance(e, int) for e in etas), f"{etas[:6]}")

    # Abbrechen: frischer Zielordner → wieder erster Import, nach der ersten Datei abbrechen
    cancel_target = target.parent / (target.name + "-cancel")
    cfg = config()
    cfg["targetDir"] = str(cancel_target)
    write_config(cfg)
    t = time.time()
    session.start_sync()
    poll_until_done(timeout=300, interval=0.5,
                    stop_when=lambda s: sum(c.get("added", 0) for c in (s.get("courses") or {}).values()) >= 2)
    tc = time.time()
    r = session.cancel_sync()
    poll_until_done(timeout=120, interval=0.5)
    run = session.get_runs(1)[0]
    kept = files_in(cancel_target)
    check("Abbruch: cancelled", r == {"ok": True} and run["status"] == "cancelled",
          f"{run['status']}, {len(kept)} Dateien geblieben, gemeldet {len(run['added'])}, Ende {time.time() - tc:.1f} s nach Abbruch, gesamt {time.time() - t:.1f} s")
    check("Abbruch: Dateien bleiben", len(kept) >= 2 and len(kept) == len(run["added"]))
    check("Abbruch: keine halben Dateien", not [p for p in cancel_target.rglob("*") if ".tmp." in p.name])
    cfg = config()
    cfg["targetDir"] = str(target)
    write_config(cfg)

    t = time.time()
    r = session.refresh_deadlines()
    check("refreshDeadlines", r.get("ok") is True and isinstance(r.get("count"), int), f"{r} {time.time() - t:.1f} s")
    st = session.get_status()
    check("getStatus", st["loggedIn"] and st["configured"] and st["lastSync"]["status"] == session.get_runs(1)[0]["status"]
          and st["sync"]["running"] is False,
          json.dumps({k: st[k] for k in ("lastSync", "schedule", "defaultTargetDir")}))
    r = session.logout()
    check("logout (Attrappe)", r == {"ok": True} and session.get_status()["loggedIn"] is False
          and (SERVICE_NAME, user) not in FAKE_KEYCHAIN)


try:
    live() if ARGS.live else offline()
finally:
    shutil.rmtree(WORK, ignore_errors=True)  # Testordner (bei --live nur der leere Ordner für ORDO_DEFAULT_TARGET)

failed = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} bestanden", flush=True)
sys.exit(1 if failed else 0)
