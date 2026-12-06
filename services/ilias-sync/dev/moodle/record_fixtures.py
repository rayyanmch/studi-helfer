"""Nimmt Antworten des Test-Moodles als Fixtures auf (für Tests des Moodle-Abrufs ohne laufendes Moodle).

    python3 -I services/ilias-sync/dev/moodle/record_fixtures.py            schreibt tests/fixtures/moodle/
    python3 -I services/ilias-sync/dev/moodle/record_fixtures.py --check [--scenarios]
                                                                            nimmt neu auf und vergleicht nur die Form
                                                                            (Schlüssel, Typen, Anzahl) mit den
                                                                            eingecheckten; Ids und Zeiten ändern sich
                                                                            bei jedem `moodle.sh testdata`;
                                                                            Fehlerszenarien (Einstellungen umschalten)
                                                                            nur mit --scenarios
Die Fehlerszenarien schalten das Test-Moodle kurz um (App-Dienst aus, Wartung, nur SSO) und stellen es danach
zurück, auch bei Abbruch oder SIGTERM. Wurde der Prozess hart beendet (SIGKILL): `bash moodle.sh setup` stellt alles
zurück.

Aufgenommen wird als student1 (Dummy-Zugang aus moodle.sh), was der Moodle-Abruf in Ordo braucht: öffentliche
Konfiguration, Anmeldung, Konto, Kurslisten, Inhalte, Aufgaben samt Abgabestand, Tests, Kurs-Termine, Zeitleiste,
Nachrichtenforum, dazu typische Fehlerantworten. Das Manifest der Testdaten kommt mit (gleiche Ids).

Geheimnisse werden ersetzt, bevor etwas geschrieben wird: Token, privatetoken, userprivateaccesskey (überall im Text,
auch in Adressen), jedes „token=…“, „sesskey=…“, „privatekey=…“, „MoodleSession…=…“ → „<redacted>“. Danach sucht
das Skript nach allem, was wie ein Geheimnis aussieht (auch unbekannte), und bricht ohne zu schreiben ab. Alle
Adressen in den Antworten müssen zum Test-Moodle zeigen. CHECKSUMS.json hält die Prüfsummen fest (test_fixtures.py
erkennt damit Änderungen von Hand). Manifest: ORDO_MOODLE_MANIFEST oder ~/ordo-moodle-dev/testdata/manifest.json.
Nur gegen localhost, nur Standardbibliothek.
"""

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "tests" / "fixtures" / "moodle"
USER, PASSWORD = "student1", "ordo-test-PW-1"  # Dummy, siehe moodle.sh
REDACTED = "<redacted>"
SECRET_PARAMS = re.compile(r"((?:token|sesskey|privatekey|MoodleSession[A-Za-z0-9]*)=)([^\s\"&#]+)")
LEFTOVER = re.compile(r"(?:token|sesskey|privatekey|MoodleSession[A-Za-z0-9]*)=(?!<redacted>)|\b[0-9a-f]{32,}\b")


def redact(text: str, secrets: set[str]) -> str:
    """Bekannte Geheimnisse und jedes token=/sesskey=/privatekey=/MoodleSession…= durch <redacted> ersetzen."""
    for sec in secrets:
        if sec:
            text = text.replace(sec, REDACTED)
    return SECRET_PARAMS.sub(lambda m: m.group(1) + REDACTED, text)


def leftover(text: str, secrets: set[str]) -> bool:
    """Sieht nach dem Ersetzen noch etwas wie ein Geheimnis aus (auch unbekannte: lange Hex-Werte)?"""
    return any(sec and sec in text for sec in secrets) or bool(LEFTOVER.search(text))


def url_ok(url: str, base: str) -> bool:
    """Adressen zeigen aufs Test-Moodle; sonst nur Moodles feste Adressen (download.moodle.org für die App) und
    reservierte Beispiel-Domains aus den Testdaten."""
    host = urllib.parse.urlparse(url).hostname or ""
    return (url == base or url.startswith(base + "/") or host == "download.moodle.org"
            or host.split(".")[-2:] in (["example", "org"], ["example", "com"], ["example", "net"]))


def manifest_path() -> Path:
    return Path(os.environ.get("ORDO_MOODLE_MANIFEST") or Path.home() / "ordo-moodle-dev" / "testdata" / "manifest.json")
FILTER = {"moodlewsrestformat": "json", "moodlewssettingfilter": "true", "moodlewssettingfileurl": "true"}


def slug(name: str) -> str:
    """Stabiler Dateiname aus einem Moodle-Namen (Ids ändern sich bei jedem `moodle.sh testdata`)."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "x"


def post(url: str, data: dict[str, Any]) -> tuple[int, str, bytes]:
    body = urllib.parse.urlencode(data).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:  # z. B. 503 im Wartungsmodus: Antwort trotzdem aufnehmen
        return e.code, e.headers.get("Content-Type", ""), e.read()


def moodle_sh(*args: str) -> str:
    r = subprocess.run(["bash", str(HERE / "moodle.sh"), *args], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise SystemExit(f"moodle.sh {args[0]} fehlgeschlagen: {r.stderr[-500:]}")
    return r.stdout


def setting(name: str, value: str) -> None:
    moodle_sh("php", str(HERE / "php" / "setting.php"), f"ORDO_SETTING={name}", f"ORDO_VALUE={value}")


def _moodlelock():  # type: ignore[no-untyped-def]
    """dev/moodle/moodlelock.py (Sperre und Markierung des Test-Moodles); Skripte laufen mit -I, daher per Pfad."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("moodlelock", Path(__file__).resolve().parent / "moodlelock.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def record(manifest_path: Path, out: Path, scenarios: bool = True) -> list[str]:
    """Nimmt unter der Sperre des Test-Moodles auf (geteilt; für die Fehlerfälle allein, ergänzt R16)."""
    ml = _moodlelock()
    lock = ml.Lock(exclusive=False, wait=120)
    try:
        lock.acquire()
    except TimeoutError as e:
        raise SystemExit(str(e)) from None
    try:
        if ml.read_marker() is not None:
            raise SystemExit(f"Test-Moodle ist nach einem abgebrochenen Test noch verändert ({ml.marker_path()}), "
                             "nichts aufgenommen (Live-Test laufen lassen oder replace_file.php ORDO_ACTION=restore_all)")
        return _record(manifest_path, out, scenarios, lock)
    finally:
        lock.release()


def _record(manifest_path: Path, out: Path, scenarios: bool, lock: Any) -> list[str]:
    ml = _moodlelock()
    manifest = json.loads(manifest_path.read_text())
    base = manifest["wwwroot"].rstrip("/")
    if urllib.parse.urlparse(base).hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit(f"Nur gegen das lokale Test-Moodle, nicht gegen {base}")
    secrets: set[str] = set()
    fixtures: dict[str, Any] = {}

    def keep(name: str, request: dict[str, Any], status: int, ctype: str, body: bytes) -> Any:
        text = body.decode("utf-8", "replace")
        try:
            response: Any = json.loads(text)
        except json.JSONDecodeError:
            # z. B. HTML-Seite im Wartungsmodus: Länge und Anfang (ohne Geheimnisse, wird unten geprüft)
            response = {"_raw_bytes": len(body), "_text_head": re.sub(r"\s+", " ", text)[:200]}
        fixtures[name] = {"request": request, "status": status, "contentType": ctype.split(";")[0], "response": response}
        return response

    # öffentlich, ohne Anmeldung (JSON-Körper wie die Moodle-App)
    payload = json.dumps([{"index": 0, "methodname": "tool_mobile_get_public_config", "args": {}}]).encode()
    req = urllib.request.Request(f"{base}/lib/ajax/service-nologin.php?info=tool_mobile_get_public_config", data=payload,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        keep("public_config", {"endpoint": "lib/ajax/service-nologin.php", "methodname": "tool_mobile_get_public_config"},
             r.status, r.headers.get("Content-Type", ""), r.read())

    # Anmeldung (Antwort mit Token → ersetzt), dazu falsches Passwort
    s, ct, b = post(f"{base}/login/token.php", {"username": USER, "password": PASSWORD, "service": "moodle_mobile_app"})
    tok = json.loads(b)
    token = tok["token"]
    secrets.add(token)
    if tok.get("privatetoken"):
        secrets.add(tok["privatetoken"])
    keep("token_ok", {"endpoint": "login/token.php", "username": USER, "password": REDACTED, "service": "moodle_mobile_app"},
         s, ct, b)
    s, ct, b = post(f"{base}/login/token.php", {"username": USER, "password": "falsch", "service": "moodle_mobile_app"})
    keep("token_wrong_password", {"endpoint": "login/token.php", "username": USER, "password": REDACTED}, s, ct, b)

    def ws(name: str, function: str, **params: Any) -> Any:
        s, ct, b = post(f"{base}/webservice/rest/server.php", {"wstoken": token, "wsfunction": function, **FILTER, **params})
        return keep(name, {"endpoint": "webservice/rest/server.php", "wsfunction": function, **FILTER, **params}, s, ct, b)

    info = ws("site_info", "core_webservice_get_site_info")
    if info.get("userprivateaccesskey"):
        secrets.add(info["userprivateaccesskey"])
    for cls in ("inprogress", "past", "future"):
        ws(f"courses_{cls}", "core_course_get_enrolled_courses_by_timeline_classification", classification=cls)
    ws("users_courses", "core_enrol_get_users_courses", userid=info["userid"], returnusercount=0)
    for c in manifest["courses"]:
        ws(f"contents_{c['key']}", "core_course_get_contents", courseid=c["id"])
    course_params = {f"courseids[{i}]": c["id"] for i, c in enumerate(manifest["courses"])}
    # Der erste mod_assign_get_submission_status legt bei Moodle einen leeren Abgabe-Eintrag („new“) an und liefert
    # ihn erst ab dem zweiten Aufruf (in R7 gesehen). Einmal vorab abfragen, damit die Fixtures immer gleich aussehen.
    pre = post(f"{base}/webservice/rest/server.php", {"wstoken": token, "wsfunction": "mod_assign_get_assignments",
                                                      **FILTER, **course_params})
    for course in json.loads(pre[2]).get("courses", []):
        for a in course.get("assignments", []):
            post(f"{base}/webservice/rest/server.php", {"wstoken": token, "wsfunction": "mod_assign_get_submission_status",
                                                        **FILTER, "assignid": a["id"]})
    assigns = ws("assignments", "mod_assign_get_assignments", **course_params)
    keys = {c["id"]: c["key"] for c in manifest["courses"]}
    for course in assigns.get("courses", []):
        for a in course.get("assignments", []):
            name = f"submission_status_{keys.get(course['id'], course['id'])}_{slug(a['name'])}"
            if name in fixtures:
                raise SystemExit(f"Zwei Aufgaben ergeben denselben Fixture-Namen: {name}")
            ws(name, "mod_assign_get_submission_status", assignid=a["id"])
    ws("quizzes", "mod_quiz_get_quizzes_by_courses", **course_params)
    for c in manifest["courses"]:
        evs = ws(f"calendar_events_{c['key']}", "core_calendar_get_calendar_events",
                 **{"events[courseids][0]": c["id"], "options[userevents]": 0, "options[siteevents]": 0})
        for e in evs.get("events", []):
            if e.get("eventtype") == "course":
                ws(f"calendar_event_{c['key']}_{slug(e['name'])}", "core_calendar_get_calendar_event_by_id", eventid=e["id"])
    ws("timeline", "core_calendar_get_action_events_by_timesort", timesortfrom=0, limitnum=50)
    forums = ws("forums", "mod_forum_get_forums_by_courses", **course_params)
    for f in forums:
        if f.get("type") == "news":
            ws(f"discussions_{keys.get(f['course'], f['course'])}", "mod_forum_get_forum_discussions", forumid=f["id"])

    # typische Fehler: falsches Token, Datei ohne Token (HTTP 200 mit JSON)
    s, ct, b = post(f"{base}/webservice/rest/server.php", {"wstoken": "0" * 32, "wsfunction": "core_webservice_get_site_info", **FILTER})
    keep("error_invalid_token", {"endpoint": "webservice/rest/server.php", "wstoken": REDACTED, "wsfunction": "core_webservice_get_site_info"},
         s, ct, b)
    first_file = next((f for name, fx in fixtures.items() if name.startswith("contents_")
                       for sec in fx["response"] for mod in sec.get("modules", []) for f in (mod.get("contents") or [])
                       if f.get("type") == "file"), None)
    if first_file:
        if not first_file["fileurl"].startswith(base + "/"):
            raise SystemExit(f"fileurl zeigt nicht auf das Test-Moodle: {first_file['fileurl'][:60]}")
        with urllib.request.urlopen(first_file["fileurl"], timeout=60) as r:
            keep("error_file_without_token", {"endpoint": "webservice/pluginfile.php", "token": None}, r.status,
                 r.headers.get("Content-Type", ""), r.read())

    # Fehlerfälle: Einstellung kurz umschalten, öffentliche Konfiguration, Anmeldung und einen Aufruf aufnehmen,
    # danach in jedem Fall zurückstellen (auch bei Abbruch)
    def public_config() -> tuple[int, str, bytes]:
        req = urllib.request.Request(f"{base}/lib/ajax/service-nologin.php?info=tool_mobile_get_public_config",
                                     data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", ""), e.read()

    def scenario(prefix: str, on: Any, off: Any) -> None:
        ml.write_marker({"scenario": prefix})  # bricht der Lauf hart ab (SIGKILL), heilt der nächste (ergänzt R18)
        try:
            on()  # im try: schlägt es nach dem Umschalten fehl, wird trotzdem zurückgestellt
            keep(f"{prefix}_public_config", {"endpoint": "lib/ajax/service-nologin.php"}, *public_config())
            s, ct, b = post(f"{base}/login/token.php", {"username": USER, "password": PASSWORD, "service": "moodle_mobile_app"})
            try:
                got = json.loads(b)
                if isinstance(got, dict):
                    secrets.update(v for v in (got.get("token"), got.get("privatetoken")) if v)
            except json.JSONDecodeError:
                pass
            keep(f"{prefix}_token", {"endpoint": "login/token.php", "username": USER, "password": REDACTED}, s, ct, b)
            s, ct, b = post(f"{base}/webservice/rest/server.php", {"wstoken": token, "wsfunction": "core_webservice_get_site_info", **FILTER})
            keep(f"{prefix}_site_info", {"endpoint": "webservice/rest/server.php", "wsfunction": "core_webservice_get_site_info"}, s, ct, b)
        finally:
            off()
            ml.clear_marker()

    if scenarios:
        # Die Fehlerfälle verändern das Test-Moodle: Sperre allein halten wie Tests mit moodle_url(exclusive=True),
        # damit parallel laufende Testläufe keinen umgeschalteten Zwischenstand sehen (ergänzt R16). Nie als Kind
        # eines Tests mit geteilter Sperre aufrufen (würde 120 s warten und abbrechen).
        try:
            lock.set_mode(True)
        except TimeoutError as e:
            raise SystemExit(f"{e}; Fehlerfälle nicht aufgenommen") from None

        # SIGTERM (z. B. Zeitlimit eines Tests) wie Strg-C behandeln, damit die finally-Blöcke zurückstellen
        def on_term(*_: Any) -> None:
            raise KeyboardInterrupt()

        old_term = signal.signal(signal.SIGTERM, on_term)
        try:
            scenario("scenario_mobile_disabled", lambda: setting("mobile", "0"), lambda: setting("mobile", "1"))
            scenario("scenario_maintenance_ui", lambda: setting("maintenance", "1"), lambda: setting("maintenance", "0"))
            scenario("scenario_maintenance_cli", lambda: moodle_sh("cli", "maintenance.php", "--enable"),
                     lambda: moodle_sh("cli", "maintenance.php", "--disable"))
            scenario("scenario_sso_only", lambda: setting("typeoflogin", "2"), lambda: setting("typeoflogin", "1"))
            scenario("scenario_webservices_off", lambda: setting("webservices", "0"), lambda: setting("webservices", "1"))
        finally:
            signal.signal(signal.SIGTERM, old_term)
        state = json.loads(public_config()[2])[0]["data"]
        if state.get("enablemobilewebservice") != 1 or str(state.get("typeoflogin")) != "1" or state.get("maintenanceenabled"):
            raise SystemExit(f"Test-Moodle nicht zurückgestellt: {state} (bash moodle.sh setup)")

    # schreiben, vorher Geheimnisse ersetzen und gegenprüfen
    texts: dict[str, str] = {}
    for name, fx in sorted(fixtures.items()):
        text = redact(json.dumps(fx, ensure_ascii=False, indent=1, sort_keys=True), secrets)
        # alles, was danach noch wie ein Geheimnis aussieht (auch unbekannte), stoppt die Aufnahme
        if leftover(text, secrets):
            raise SystemExit(f"Möglicher Rest eines Geheimnisses in {name}, nichts geschrieben")
        for url in re.findall(r"https?://[^\s\"]+", text):
            if not url_ok(url, base):
                raise SystemExit(f"Adresse außerhalb des Test-Moodles in {name}: {url[:60]}")
        texts[f"{name}.json"] = text + "\n"
    texts["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=1) + "\n"
    # erst jetzt (alle Prüfungen bestanden) die alten Fixtures ersetzen
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        old.unlink()
    for fname, text in texts.items():
        (out / fname).write_text(text)
    sums = {fname: hashlib.sha256(text.encode()).hexdigest() for fname, text in sorted(texts.items())}
    (out / "CHECKSUMS.json").write_text(json.dumps(sums, indent=1, sort_keys=True) + "\n")
    return sorted(n for n in fixtures)


def shape(v: Any) -> Any:
    """Form eines Werts: Schlüssel, Typen und Längen, ohne die Werte (Ids, Zeiten ändern sich je Lauf)."""
    if isinstance(v, dict):
        return {k: shape(x) for k, x in sorted(v.items())}
    if isinstance(v, list):
        # als Menge mit Anzahl: Moodle liefert z. B. Aufgaben nicht immer in derselben Reihenfolge (in R7 gesehen)
        return sorted(json.dumps(shape(x), sort_keys=True) for x in v)
    return type(v).__name__


def main() -> int:
    manifest = manifest_path()
    if "--check" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            with_scenarios = "--scenarios" in sys.argv
            names = record(manifest, Path(tmp), scenarios=with_scenarios)
            diffs = []
            for name in names:
                old = OUT / f"{name}.json"
                if not old.exists():
                    diffs.append(f"neu: {name}")
                    continue
                if shape(json.loads(old.read_text())) != shape(json.loads((Path(tmp) / f"{name}.json").read_text())):
                    diffs.append(f"andere Form: {name}")
            diffs += [f"fehlt jetzt: {p.stem}" for p in OUT.glob("*.json")
                      if p.stem not in ("manifest", "CHECKSUMS") and p.stem not in names
                      and (with_scenarios or not p.stem.startswith("scenario_"))]
        for d in diffs:
            print("ABWEICHUNG", d)
        print(f"Fixtures-Vergleich: {len(names)} aufgenommen, {len(diffs)} Abweichungen")
        return 1 if diffs else 0
    names = record(manifest, OUT)
    print(f"Fixtures: {len(names)} Antworten + manifest.json nach {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
