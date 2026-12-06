"""Hülle für den Golden-Test des ILIAS-Abrufs auf dem Mac-Weg (tests/test_golden_ilias.py), kein Testmodul.

Startet `studi_sync sync [--auto]` genau wie Electron (eigener Prozess, PFERD als Unterprozess `pferd-run`, Abbrechen
per SIGTERM), ersetzt aber vorher alles, was ILIAS, das Netz oder den echten Schlüsselbund bräuchte, und schreibt mit:

- `sync.write_pferd_config`: die echte Funktion schreibt `pferd.cfg` (Text wird aufgenommen), danach baut die Hülle
  jeden Abschnitt `[crawl:…]` auf den PFERD-Crawler `local` um (Quelle `GOLDEN_SRC/<refId>`; `output_dir`,
  `on_conflict` und `transform` bleiben aus der echten Datei; `tasks`/`downloads` = 1). `ilias-web` läuft nie;
- `studi_sync.ilias.login`: wirft `unreachable`, schreibt Kennung und „Passwort leer?“ mit (nie das Passwort);
  GOLDEN_ILIAS_OK=1: Anmeldung gelingt (Platzhalter-Sitzung), `deadlines.refresh` (ILIAS-Kalender) liefert zwei Fristen
  und `learnmods.refresh` eine neue Selbstlerneinheit; beide schreiben mit, was sync.py ihnen übergibt;
- Schlüsselbund: aufzeichnend und leer (Dienst, Kennung); der PFERD-Unterprozess bekommt den leeren von keyring;
- `sync.wait_for_network`: meldet „erreichbar“ und schreibt die Wartezeit mit; GOLDEN_OFFLINE=1 lässt die echte
  Funktion gegen die Netzsperre laufen;
- GOLDEN_FAST_CLOCK=1: `sync.time` mit einer Uhr, die beim Schlafen nur vorstellt (Netz warten, 10-min-Wiederholung);
- GOLDEN_INTERNET=1: `sync.internet_ok` meldet „Internet geht“ (ILIAS down); sonst läuft die echte gegen die Sperre;
- GOLDEN_NOW=<ISO-Zeit>: feste Uhrzeit für `sync.datetime.now()` (Fristen-Erinnerung, Log-Kopf);
- `sync.notify`: schreibt nur mit (kein osascript); GOLDEN_NOTIFY=1 schaltet Mitteilungen nur im Speicher an
  (config.json auf der Platte bleibt `notifications: false`), GOLDEN_NOTIFY=default nimmt das Feld im Speicher weg
  (Standardwert von sync.py);
- GOLDEN_DELAY=<s>: feste statt zufällige Wartezeit beim automatischen Lauf;
- `sync.run_pferd`: schreibt Marken vor und nach PFERDs Ausgabe ins Log (der Test vergleicht alle anderen Zeilen);
- Netzsperre: Namensauflösung, Verbindungen und Senden außer localhost (und nie zum toten Proxy 127.0.0.1:9) werfen
  OSError, HTTP über requests wirft ConnectionError; alles wird mitgeschrieben (Adresse ohne Abfrageteil). HTTP zum
  eigenen Rechner (Test-Moodle) geht durch und wird nur gezählt (`httpLocal`);
- GOLDEN_MOODLE_SECRET_FILE=<Datei>: Schlüsselbund-Eintrag für den Dienst „Ordo Moodle“ (JSON wie credentials.py, nur
  Test-Moodle); Schreiben dorthin bleibt im Speicher. GOLDEN_MOODLE_SLOW=<s>: jeder Moodle-Download wartet so lange.
- GOLDEN_MOODLE_FAKE=problem:<Text> ersetzt die Moodle-Phase durch einen Fehler mit diesem Text an jedem Moodle-Kurs;
  GOLDEN_MOODLE_FAKE=raise lässt sie mit einer Ausnahme scheitern (prüft die Statusregeln in sync.py).

Am Ende (auch nach SIGTERM) schreibt die Hülle `GOLDEN_CALLS` (JSON). Aufruf nur aus dem Test:
`python golden_sync.py sync [--auto]` mit STUDI_DATA_DIR (Temp-Ordner), HOME, GOLDEN_SRC, GOLDEN_CALLS.
"""

import atexit
import configparser
import json
import os
import pwd
import socket
import sys
import time as _time
from datetime import datetime as _datetime
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
for name in ("STUDI_DATA_DIR", "GOLDEN_SRC", "GOLDEN_CALLS"):
    if not os.environ.get(name):
        sys.exit(f"golden_sync: {name} fehlt")
DATA = Path(os.environ["STUDI_DATA_DIR"]).resolve()
TEMP_ROOTS = (str(Path("/var").resolve()), str(Path("/tmp").resolve()))
if DATA == (REAL_HOME / "Library" / "Application Support" / "Studi-Helfer").resolve() or not str(DATA).startswith(TEMP_ROOTS):
    sys.exit("golden_sync: Datenordner muss ein Temp-Ordner sein")
if os.environ.get("PYTHON_KEYRING_BACKEND") != "keyring.backends.null.Keyring":
    sys.exit("golden_sync: PYTHON_KEYRING_BACKEND muss der leere Schlüsselbund sein (für den PFERD-Unterprozess)")
for name in ("ORDO_INPROCESS", "ORDO_PLATFORM", "ORDO_LEARNMODS"):
    os.environ.pop(name, None)  # Mac-Weg: eigener Prozess, PFERD als Unterprozess

CALLS: dict[str, Any] = {"ilias.login": [], "keyring": [], "wait_for_network": [], "internet_ok": 0, "notify": [],
                         "blocked": [], "http": [], "pferdCfg": [], "slept": None, "calendar": [], "learnmods": []}
LOCAL_HTTP = {"n": 0}

# ------------------------------------------------------------------ Netzsperre (OSError, damit echte Prüfungen
# wie internet_ok() oder wait_for_network() „kein Netz“ sehen statt abzustürzen)
ALLOWED = {"localhost", "127.0.0.1", "::1"}
DEAD_PROXY_PORT = 9
_orig_mod = {n: getattr(socket, n) for n in ("getaddrinfo", "gethostbyname", "gethostbyname_ex")}
_orig_sock = {n: getattr(socket.socket, n) for n in ("connect", "connect_ex", "sendto")}


def _blocked(what: Any) -> None:
    CALLS["blocked"].append(str(what))
    raise OSError(f"golden: Netz gesperrt ({what})")


def _name_ok(host: Any) -> None:
    name = host.decode() if isinstance(host, bytes) else host
    if name is not None and str(name) not in ALLOWED:
        _blocked(name)


def _addr_ok(sock: socket.socket, address: Any) -> None:
    if sock.family == socket.AF_UNIX:
        _blocked(f"unix:{address}")
    if sock.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple):
        if str(address[0]) not in ALLOWED:
            _blocked(address[0])
        if len(address) > 1 and address[1] == DEAD_PROXY_PORT:
            _blocked(f"proxy {address[0]}:{address[1]}")


def _wrap_mod(name: str) -> Any:
    def guarded(host: Any, *args: Any, **kwargs: Any) -> Any:
        _name_ok(host)
        return _orig_mod[name](host, *args, **kwargs)
    return guarded


def _connect(self: socket.socket, address: Any) -> Any:
    _addr_ok(self, address)
    return _orig_sock["connect"](self, address)


def _connect_ex(self: socket.socket, address: Any) -> Any:
    _addr_ok(self, address)
    return _orig_sock["connect_ex"](self, address)


def _sendto(self: socket.socket, data: Any, *args: Any) -> Any:
    _addr_ok(self, args[-1])
    return _orig_sock["sendto"](self, data, *args)


for _n in _orig_mod:
    setattr(socket, _n, _wrap_mod(_n))
socket.socket.connect = _connect  # type: ignore[method-assign]
socket.socket.connect_ex = _connect_ex  # type: ignore[method-assign]
socket.socket.sendto = _sendto  # type: ignore[method-assign]


def _write_calls() -> None:
    out = dict(CALLS)
    if LOCAL_HTTP["n"]:
        out["httpLocal"] = LOCAL_HTTP["n"]  # nur wenn das Test-Moodle gefragt wurde (Golden-Aufnahme bleibt gleich)
    Path(os.environ["GOLDEN_CALLS"]).write_text(json.dumps(out, ensure_ascii=False, indent=1))


atexit.register(_write_calls)

# HTTP über requests: Ziel mitschreiben (ohne Abfrageteil, dort stünden Token), nie senden
import requests  # noqa: E402
import requests.adapters  # noqa: E402
from urllib.parse import urlsplit  # noqa: E402


_real_send = requests.adapters.HTTPAdapter.send


def _no_http(self: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
    u = urlsplit(request.url)
    if u.scheme == "http" and u.hostname in ALLOWED:  # Test-Moodle auf dem eigenen Rechner
        LOCAL_HTTP["n"] += 1
        return _real_send(self, request, *args, **kwargs)
    CALLS["http"].append(f"{request.method} {u.scheme}://{u.netloc}{u.path}")
    raise requests.exceptions.ConnectionError("golden: HTTP gesperrt")


requests.adapters.HTTPAdapter.send = _no_http  # type: ignore[method-assign]

# ------------------------------------------------------------------ Schlüsselbund: aufzeichnend, leer
sys.path.insert(0, str(HERE.parent))
import keyring  # noqa: E402
import keyring.backend  # noqa: E402
import keyring.errors  # noqa: E402


MOODLE_SERVICE = "Ordo Moodle"
_moodle_secret: dict[str, str] = {}
if os.environ.get("GOLDEN_MOODLE_SECRET_FILE"):
    _moodle_secret["value"] = Path(os.environ["GOLDEN_MOODLE_SECRET_FILE"]).read_text()


class RecordingKeyring(keyring.backend.KeyringBackend):
    priority = 1  # type: ignore[assignment]

    def get_password(self, service: str, username: str) -> Optional[str]:
        CALLS["keyring"].append(["get", service, username])
        if service == MOODLE_SERVICE and "@localhost:" in username:
            return _moodle_secret.get("value")
        return None

    def set_password(self, service: str, username: str, password: str) -> None:
        CALLS["keyring"].append(["set", service, username])
        if service == MOODLE_SERVICE and "@localhost:" in username and "value" in _moodle_secret:
            _moodle_secret["value"] = password  # neues Token nach stiller Neuanmeldung, nur im Speicher
            return
        raise keyring.errors.PasswordSetError("golden: kein Schreiben")

    def delete_password(self, service: str, username: str) -> None:
        CALLS["keyring"].append(["delete", service, username])
        raise keyring.errors.PasswordDeleteError("golden: kein Löschen")


keyring.set_keyring(RecordingKeyring())

from studi_sync import __main__ as cli  # noqa: E402
from studi_sync import common, ilias, sync  # noqa: E402
from studi_sync.common import AppError  # noqa: E402

if common.DATA_DIR.resolve() != DATA:
    sys.exit("golden_sync: DATA_DIR stimmt nicht")
SRC = Path(os.environ["GOLDEN_SRC"])

# ------------------------------------------------------------------ Attrappen
_real_write = sync.write_pferd_config


def write_pferd_config(cfg: dict[str, Any], courses: list[dict[str, Any]]) -> None:
    _real_write(cfg, courses)
    real = sync.PFERD_CFG.read_text(encoding="utf-8")
    CALLS["pferdCfg"].append(real)
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(real)
    refs = {c["id"]: c["refId"] for c in courses}
    lines = ["[DEFAULT]", f"working_dir = {parser['DEFAULT']['working_dir']}", "check_for_updates = no",
             "show_not_deleted = no"]
    for section in parser.sections():
        if not section.startswith("crawl:"):
            continue  # [auth:ilias] braucht der local-Crawler nicht
        s = parser[section]
        cid = section.removeprefix("crawl:")
        lines += ["", f"[{section}]", "type = local", f"target = {SRC / str(refs[cid])}", f"output_dir = {s['output_dir']}",
                  f"on_conflict = {s['on_conflict']}", "tasks = 1", "downloads = 1",  # nacheinander: planbarer Abbruch
                  f"download_delay = {os.environ.get('GOLDEN_DOWNLOAD_DELAY', '0')}", "transform ="]
        lines += [f"  {rule}" for rule in s.get("transform", "").splitlines() if rule.strip()]
    text = "\n".join(lines) + "\n"
    if "ilias-web" in text or "base_url" in text:
        raise SystemExit("golden_sync: Umbau auf local fehlgeschlagen")
    sync.PFERD_CFG.write_text(text, encoding="utf-8")


_real_wait = sync.wait_for_network


def wait_for_network(timeout_s: int, log: Any, sleep: Any = None) -> bool:
    CALLS["wait_for_network"].append(timeout_s)
    if os.environ.get("GOLDEN_OFFLINE") == "1":
        return _real_wait(timeout_s, log, sleep=sleep) if sleep is not None else _real_wait(timeout_s, log)
    return True


SESSION = object()  # Platzhalter für die ILIAS-Sitzung (GOLDEN_ILIAS_OK)


def no_ilias(username: Any = None, password: Any = None, *_args: Any, **_kwargs: Any) -> Any:
    CALLS["ilias.login"].append([username, bool(password)])
    if os.environ.get("GOLDEN_ILIAS_OK") == "1":
        return SESSION
    raise AppError("unreachable", "Can't reach ILIAS. Check your internet connection and try again.")


def calendar_refresh(session: Any) -> dict[str, Any]:
    CALLS["calendar"].append({"session": session is SESSION})
    return {"updatedAt": 1, "deadlines": [{"id": "golden|1"}, {"id": "golden|2"}]}


def learnmods_refresh(get_session: Any, found: Any, cfg: Any, synced: Any, initial: Any = (), log: Any = print,
                      progress: Any = None) -> dict[str, Any]:
    CALLS["learnmods"].append({"session": get_session() is SESSION, "found": len(found), "synced": sorted(synced),
                               "initial": sorted(initial), "targetDir": cfg.get("targetDir") is not None})
    if progress is not None:
        progress(12.0)
    return {"added": [{"course": "crs-101", "path": "Selbststudium/Lerneinheit 1.pdf"}], "changed": [],
            "count": 1, "checked": 1, "fetched": 1}


def notify(text: str) -> None:
    CALLS["notify"].append(text)


_real_run_pferd = sync.run_pferd


def run_pferd(run: Any, log: Any) -> int:
    log("<golden:pferd>")
    try:
        return _real_run_pferd(run, log)
    finally:
        log("</golden:pferd>")


class FastClock:
    """Uhr für sync.py: steht still, schlafen stellt nur vor (Summe und Anzahl werden mitgeschrieben). Stillstand statt
    „echte Zeit + Vorlauf“, damit die Zahl der Warte-Runden in wait_for_network nie um eine schwankt."""

    def __init__(self) -> None:
        self.base = _time.time()
        self.offset = 0.0
        CALLS["slept"] = {"count": 0, "seconds": 0.0}

    def time(self) -> float:
        return self.base + self.offset

    def sleep(self, seconds: float) -> None:
        CALLS["slept"]["count"] += 1
        CALLS["slept"]["seconds"] += seconds
        self.offset += seconds

    def __getattr__(self, name: str) -> Any:
        return getattr(_time, name)


if os.environ.get("GOLDEN_NOW"):
    _now = _datetime.fromisoformat(os.environ["GOLDEN_NOW"])

    class FixedDatetime(_datetime):
        @classmethod
        def now(cls, tz: Any = None) -> "FixedDatetime":  # type: ignore[override]
            return cls.fromtimestamp(_now.timestamp(), tz)

    sync.datetime = FixedDatetime  # type: ignore[misc]


def internet_ok() -> bool:
    CALLS["internet_ok"] += 1
    return True


sync.write_pferd_config = write_pferd_config
sync.wait_for_network = wait_for_network
sync.notify = notify
sync.run_pferd = run_pferd
ilias.login = no_ilias
if os.environ.get("GOLDEN_FAST_CLOCK") == "1":
    sync.time = FastClock()  # type: ignore[assignment]
if os.environ.get("GOLDEN_INTERNET") == "1":
    sync.internet_ok = internet_ok
if os.environ.get("GOLDEN_MOODLE_FAKE"):
    from studi_sync.moodle import run as _mrun

    _fake = os.environ["GOLDEN_MOODLE_FAKE"]

    def _fake_phase(run: Any, cfg: Any, courses: Any, target: Any, log: Any = None) -> dict[str, Any]:
        if _fake == "raise":
            raise RuntimeError("golden: Moodle-Phase scheitert")
        text = _fake.removeprefix("problem:")
        for c in courses:
            run.courses[c["id"]]["status"] = "error"
            run.courses[c["id"]]["problems"].append(text)
            run.problems.append({"course": c["id"], "message": text})
        return {"login": False, "offline": False, "fatal": None, "network": 0}

    _mrun.sync_in_run = _fake_phase
if os.environ.get("GOLDEN_MOODLE_SLOW"):
    from studi_sync.moodle import files as _mfiles

    _real_download = _mfiles.download

    def _slow_download(*args: Any, **kwargs: Any) -> Any:
        _time.sleep(float(os.environ["GOLDEN_MOODLE_SLOW"]))
        return _real_download(*args, **kwargs)

    _mfiles.download = _slow_download
if os.environ.get("GOLDEN_ILIAS_OK") == "1":
    from studi_sync import deadlines as _deadlines, learnmods as _learnmods

    _deadlines.refresh = calendar_refresh
    _learnmods.refresh = learnmods_refresh
if os.environ.get("GOLDEN_NOTIFY") == "1":
    _load = sync.load_config
    sync.load_config = lambda: {**_load(), "notifications": True}
elif os.environ.get("GOLDEN_NOTIFY") == "default":
    _load2 = sync.load_config
    sync.load_config = lambda: {k: v for k, v in _load2().items() if k != "notifications"}
if os.environ.get("GOLDEN_DELAY"):
    import random

    random.randint = lambda _a, _b: int(os.environ["GOLDEN_DELAY"])  # type: ignore[assignment]

sys.argv = ["studi-sync", *sys.argv[1:]]
sys.exit(cli.main())
