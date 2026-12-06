"""Testgerüst für den Moodle-Teil des Helfers (docs/moodle/LOOP.md, „Werkzeuge und Befehle“).

Jedes Testmodul beginnt mit ``import tests`` (test_harness prüft das). Aufruf mit ``-t .``, damit dieses Paket
sicher zuerst geladen wird:

    cd services/ilias-sync
    MOODLE_TEST_URL=http://localhost:8360 .venv/bin/python -m unittest discover -s tests -t . -v

Ohne MOODLE_TEST_URL werden die Tests gegen das Test-Moodle übersprungen; ist die Adresse gesetzt, aber nicht
erreichbar oder nicht localhost, scheitern sie. Dann gilt, bevor irgendetwas aus studi_sync geladen wird:

1. Eigener Datenordner und eigenes Zuhause: STUDI_DATA_DIR, HOME und ORDO_DEFAULT_TARGET zeigen in einen frischen
   Temp-Ordner (config.json ohne Konto, Zeitplan und Mitteilungen aus, schedule-set), damit weder der echte
   Datenordner noch ~/Uni erreichbar sind. Danach wird geprüft, dass studi_sync.common.DATA_DIR im Temp-Ordner
   liegt. Am Ende wird der Ordner gelöscht.
2. Schlüsselbund im Speicher (MemoryKeyring); Unterprozesse bekommen per PYTHON_KEYRING_BACKEND den leeren
   Schlüsselbund von keyring.
3. Netzsperre: TCP/UDP-Verbindungen, Senden und Namensauflösung nur zu localhost/127.0.0.1/::1; Unix-Sockets
   gesperrt (z. B. Docker). Proxy-Variablen zeigen auf einen toten Proxy (127.0.0.1:9) mit NO_PROXY=localhost, auch
   für Unterprozesse, damit weder ein lokaler noch der macOS-Systemproxy die Sperre umgeht. Ein gesperrter Zugriff
   wirft NetworkBlocked (BaseException, also nicht von ``except Exception`` verschluckt) und lässt am Ende den
   ganzen Lauf scheitern (Exit 1), auch wenn Code den Fehler doch abgefangen hat.

Bekannte Grenze: Wer ``_socket`` direkt benutzt, umgeht die Sperre (im Helfer nicht der Fall).
"""

import atexit
import faulthandler
import json
import os
import shutil
import socket
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any, Optional

REAL_HOME = Path.home()
REAL_DATA = REAL_HOME / "Library" / "Application Support" / "Studi-Helfer"
DEV_DIR = Path(os.environ.get("ORDO_MOODLE_DEV") or REAL_HOME / "ordo-moodle-dev")  # Test-Moodle, Manifest (außerhalb des Repos)
ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}

if any(m == "studi_sync" or m.startswith("studi_sync.") for m in sys.modules):
    # DATA_DIR wird beim Import von studi_sync.common festgelegt; danach hilft STUDI_DATA_DIR nicht mehr
    raise RuntimeError("studi_sync wurde vor dem Testgerüst geladen: zuerst `import tests`")

# ------------------------------------------------------------------ 1. Datenordner, Zuhause

TEST_ROOT = Path(tempfile.mkdtemp(prefix="ordo-moodle-tests-"))
DATA_DIR = TEST_ROOT / "data"
TARGET_DIR = TEST_ROOT / "Uni"
HOME_DIR = TEST_ROOT / "home"
for d in (DATA_DIR, TARGET_DIR, HOME_DIR):
    d.mkdir()
(DATA_DIR / "schedule-set").write_text("")
(DATA_DIR / "config.json").write_text(json.dumps({
    "schedule": {"enabled": False}, "notifications": False, "targetDir": str(TARGET_DIR), "courses": [],
}))
os.environ["STUDI_DATA_DIR"] = str(DATA_DIR)
os.environ["HOME"] = str(HOME_DIR)
os.environ["ORDO_DEFAULT_TARGET"] = str(TEST_ROOT / "Uni-default")
# Moodle-Schalter nie aus der Umgebung des Aufrufers übernehmen (Tests setzen ihn ausdrücklich)
os.environ.pop("ORDO_MOODLE", None)
atexit.register(shutil.rmtree, TEST_ROOT, True)
# Zeitgrenze für den ganzen Lauf: eine Endlosschleife (z. B. in einer Neuanmelde-Logik) endet mit Traceback statt
# den Lauf ewig hängen zu lassen (der ganze Lauf dauert seit R27 gut 2 min, unter Last bis gut 3 min; daher 600 s)
faulthandler.dump_traceback_later(600, exit=True)

# ------------------------------------------------------------------ 2. Schlüsselbund

os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"  # für Unterprozesse

import keyring  # noqa: E402
import keyring.backend  # noqa: E402
import keyring.errors  # noqa: E402


class MemoryKeyring(keyring.backend.KeyringBackend):
    """Schlüsselbund nur im Speicher dieses Prozesses."""

    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> Optional[str]:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.items:
            raise keyring.errors.PasswordDeleteError("not found")
        del self.items[(service, username)]


KEYRING = MemoryKeyring()
keyring.set_keyring(KEYRING)

# ------------------------------------------------------------------ 3. Netzsperre

DEAD_PROXY = "http://127.0.0.1:9"
for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ[var] = DEAD_PROXY
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1,::1"

BLOCKED: list[str] = []


class NetworkBlocked(BaseException):
    """Ein Test wollte ins Netz (außer localhost). BaseException: ``except Exception`` fängt es nicht."""


def _check(host: Optional[str], what: str) -> None:
    if host is None or host in ALLOWED_HOSTS:
        return
    BLOCKED.append(f"{what} {host}")
    raise NetworkBlocked(f"Netzzugriff in Tests gesperrt: {what} {host}")


def _host_of(address: Any) -> Optional[str]:
    if isinstance(address, tuple) and address:
        return str(address[0])
    return None


_orig = {name: getattr(socket.socket, name) for name in ("connect", "connect_ex", "sendto", "sendmsg")}
_orig_mod = {name: getattr(socket, name) for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "getnameinfo")}


def _guard_addr(sock: socket.socket, address: Any, what: str) -> None:
    if sock.family == socket.AF_UNIX:
        BLOCKED.append(f"{what} unix:{address}")
        raise NetworkBlocked(f"Unix-Socket in Tests gesperrt: {address}")
    if sock.family in (socket.AF_INET, socket.AF_INET6):
        _check(_host_of(address), what)


def _connect(self: socket.socket, address: Any) -> Any:
    _guard_addr(self, address, "connect")
    return _orig["connect"](self, address)


def _connect_ex(self: socket.socket, address: Any) -> Any:
    _guard_addr(self, address, "connect")
    return _orig["connect_ex"](self, address)


def _sendto(self: socket.socket, data: Any, *args: Any) -> Any:
    _guard_addr(self, args[-1], "sendto")
    return _orig["sendto"](self, data, *args)


def _sendmsg(self: socket.socket, buffers: Any, ancdata: Any = (), flags: int = 0, address: Any = None) -> Any:
    if address is not None:
        _guard_addr(self, address, "sendmsg")
    return _orig["sendmsg"](self, buffers, ancdata, flags, *([address] if address is not None else []))


def _name(host: Any) -> Optional[str]:
    if host is None:
        return None
    return host.decode() if isinstance(host, bytes) else str(host)


def _getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
    _check(_name(host), "resolve")
    return _orig_mod["getaddrinfo"](host, *args, **kwargs)


def _gethostbyname(host: Any) -> Any:
    _check(_name(host), "resolve")
    return _orig_mod["gethostbyname"](host)


def _gethostbyname_ex(host: Any) -> Any:
    _check(_name(host), "resolve")
    return _orig_mod["gethostbyname_ex"](host)


def _getnameinfo(sockaddr: Any, flags: int) -> Any:
    _check(_host_of(sockaddr), "resolve")
    return _orig_mod["getnameinfo"](sockaddr, flags)


socket.socket.connect = _connect  # type: ignore[method-assign]
socket.socket.connect_ex = _connect_ex  # type: ignore[method-assign]
socket.socket.sendto = _sendto  # type: ignore[method-assign]
socket.socket.sendmsg = _sendmsg  # type: ignore[method-assign]
socket.getaddrinfo = _getaddrinfo  # type: ignore[assignment]
socket.gethostbyname = _gethostbyname  # type: ignore[assignment]
socket.gethostbyname_ex = _gethostbyname_ex  # type: ignore[assignment]
socket.getnameinfo = _getnameinfo  # type: ignore[assignment]

EXPECTED_BLOCKS = 0  # Tests, die die Sperre absichtlich auslösen, zählen hier hoch


def _fail_on_blocked() -> None:
    unexpected = len(BLOCKED) - EXPECTED_BLOCKS
    if unexpected > 0:
        sys.stderr.write(f"\nTestgerüst: {unexpected} unerwartete gesperrte Netzzugriffe: {BLOCKED}\n")
        sys.stderr.flush()
        shutil.rmtree(TEST_ROOT, ignore_errors=True)  # os._exit überspringt die übrigen atexit-Handler
        os._exit(1)


atexit.register(_fail_on_blocked)

# ------------------------------------------------------------------ Prüfung, dass der Schutz greift

from studi_sync import common  # noqa: E402

if not str(common.DATA_DIR.resolve()).startswith(str(TEST_ROOT.resolve())) or common.DATA_DIR.resolve() == REAL_DATA.resolve():
    raise RuntimeError(f"Testgerüst: DATA_DIR ist {common.DATA_DIR}, erwartet unter {TEST_ROOT}")


# ------------------------------------------------------------------ Test-Moodle

MOODLE_LOCK_WAIT = 60  # kürzer als das Zeitlimit des ganzen Laufs (300 s), auch bei mehreren Live-Tests
_ML: Any = None


def moodlelock() -> Any:
    """dev/moodle/moodlelock.py: Sperre und Markierung des Test-Moodles (gemeinsam mit den Dev-Skripten)."""
    global _ML
    if _ML is None:
        import importlib.util

        path = Path(__file__).resolve().parents[1] / "dev" / "moodle" / "moodlelock.py"
        spec = importlib.util.spec_from_file_location("moodlelock", path)
        assert spec and spec.loader
        _ML = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_ML)
    return _ML


def docker_env() -> dict[str, str]:
    """Umgebung für moodle.sh aus Tests: Schutz des Gerüsts, aber die Docker-Konfiguration aus dem echten Zuhause."""
    return subprocess_env() | {"DOCKER_CONFIG": str(REAL_HOME / ".docker")}


def lock_test_moodle(testcase: Any, exclusive: bool = False) -> None:
    """Sperre über Prozesse (moodlelock.Lock): Tests, die das Test-Moodle lesen, teilen sie; Tests, die es kurz
    verändern, halten sie allein. Liegt danach eine Markierung (ein Schreiber ist hart abgebrochen), wird zuerst
    geheilt (Sperre kurz allein, `restore_all`). Freigabe nach dem Test (addCleanup)."""
    ml = moodlelock()
    lock = ml.Lock(exclusive=exclusive, wait=MOODLE_LOCK_WAIT)
    try:
        lock.acquire()
    except TimeoutError as e:
        testcase.fail(str(e))
    testcase.addCleanup(lock.release)
    if ml.read_marker() is not None:
        try:
            lock.set_mode(True)
            ml.heal(env=docker_env())
            lock.set_mode(exclusive)
        except (TimeoutError, RuntimeError) as e:
            testcase.fail(f"Test-Moodle nach abgebrochenem Lauf nicht geheilt: {e}")


def moodle_url(testcase: Any, exclusive: bool = False) -> str:
    """Adresse des Test-Moodles für einen Test. Nicht gesetzt → übersprungen; gesetzt, aber nicht erreichbar → Fehler.
    Nimmt die Sperre `lock_test_moodle` (geteilt; `exclusive=True` für Tests, die das Test-Moodle verändern)."""
    url = os.environ.get("MOODLE_TEST_URL", "").rstrip("/")
    if not url:
        testcase.skipTest("MOODLE_TEST_URL nicht gesetzt")
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname not in ALLOWED_HOSTS:
        testcase.fail(f"MOODLE_TEST_URL muss localhost sein, nicht {parsed.hostname}")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        socket.create_connection((parsed.hostname, port), timeout=3).close()
    except OSError as e:
        testcase.fail(f"Test-Moodle {url} nicht erreichbar ({e}); bash services/ilias-sync/dev/moodle/moodle.sh up")
    lock_test_moodle(testcase, exclusive)
    return url


def subprocess_env() -> dict[str, str]:
    """Umgebung für Unterprozesse: eigener Datenordner und Zuhause, toter Proxy, leerer Schlüsselbund (alles geerbt)."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return env
