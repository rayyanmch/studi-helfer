"""Verbindung zu Moodle über die Schnittstelle der offiziellen Moodle-App (Dienst moodle_mobile_app).

- MoodleSite: öffentliche Konfiguration (ohne Anmeldung) und Anmeldung per Passwort (login/token.php).
- MoodleClient: Aufrufe von webservice/rest/server.php mit Token.

Regeln (docs/moodle/README.md, „Anmeldung“, „Moodle-Schnittstelle“, „Sicherheit“):
- Adressen streng: nur http(s), Host nur aus Buchstaben/Ziffern/Punkt/Bindestrich (Umlaut-Domains als Punycode)
  oder eine IP; kein Benutzer/Passwort in der Adresse, kein „\\“; nur https, außer für localhost-Adressen, die
  auch so eingetippt wurden (Test-Moodle).
- Basis ist das `wwwroot` aus der öffentlichen Konfiguration, aber nur auf demselben Host wie eingetippt (sonst
  ginge das Passwort an einen anderen Rechner) und nie von https auf http.
- Keine Weiterleitungen: Ein POST mit Passwort oder Token folgt nie einem 3xx (requests würde bei 307/308 den Körper
  mitschicken, auch an andere Hosts).
- Das Token steht nur im POST-Körper, nie in einer Adresse, einem Log oder einem Fehlertext.
- Fehler kommen bei Moodle oft mit HTTP 200 und JSON; erkannt wird am `errorcode`, nie am (übersetzten) Text.
- `invalidtoken`/`accessexception`: höchstens **einmal je Client** neu anmelden (Kontosperre nach Fehlversuchen).
  `accessexception` ist mehrdeutig (Ablauf, Dienst aus, Funktion nicht erlaubt): bleibt sie nach der Neuanmeldung,
  oder gibt es keine (SSO), wird über die öffentliche Konfiguration geklärt, ob Dienst/Wartung schuld sind.
- Kein User-Agent mit „MoodleMobile“: Ordo gibt sich nicht als offizielle App aus.
"""

import ipaddress
import re
import socket
import threading
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib.parse import urlsplit, urlunsplit

import requests
import requests.adapters
import urllib3.connection
import urllib3.connectionpool
from urllib3.util import parse_url

from ..common import USER_AGENT, AppError, log_detail

SERVICE = "moodle_mobile_app"
TIMEOUT = 30
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
WS_SETTINGS = {"moodlewsrestformat": "json", "moodlewssettingfilter": "true", "moodlewssettingfileurl": "true"}
# Teile, die man beim Kopieren aus dem Browser oft mitnimmt („…/login/index.php“, „…/my/“)
_TAIL_PAGES = ("/login/index.php", "/my/courses.php", "/my/index.php", "/my", "/index.php")
_HOST_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_PATH_OK = re.compile(r"^[A-Za-z0-9._~/%+-]*$")

MSG_UNREACHABLE = "Can't reach Moodle. Check your internet connection and try again."
MSG_NOT_MOODLE = "This address doesn't look like a Moodle site. Check the address and try again."
MSG_INSECURE = "This Moodle site doesn't use a secure connection (https), so Ordo can't sign in."
MSG_MOBILE_DISABLED = "This Moodle site doesn't allow apps. Ask your university to turn on the Moodle app service."
MSG_MAINTENANCE = "Moodle is in maintenance mode right now. Try again later."
MSG_DOWN = "Moodle isn't responding properly right now. Try again later."
MSG_WRONG_PASSWORD = "Wrong username or password."
MSG_SSO_REQUIRED = "This Moodle site signs you in through your university's page."
MSG_TOKEN_INVALID = "Your Moodle sign-in has expired. Please sign in again."
MSG_ACCESS_DENIED = "Moodle doesn't let Ordo do this. Ask your university whether apps may use Moodle."
MSG_PASSWORD_EXPIRED = "Your Moodle password has expired. Change it on the Moodle website, then sign in again."
MSG_UNCONFIRMED = "Your Moodle account isn't confirmed yet. Check your email from Moodle, then sign in again."
MSG_RESET_PASSWORD = "Moodle wants you to set a new password. Do that on the Moodle website, then sign in again."
MSG_SUSPENDED = "Your Moodle account is suspended. Contact your university's Moodle support."
MSG_POLICY = "Open Moodle in your browser once and accept the site policy, then try again."
MSG_GUEST = "Guest accounts can't sign in to Ordo. Use your university account."
MSG_MOODLE_ERROR = "Moodle reported a problem. Try again later."

# errorcode → (Code für die Oberfläche, Text). Quellen: login/token.php, webservice/lib.php (Moodle 4.5).
_ERRORS = {
    "invalidlogin": ("wrong_password", MSG_WRONG_PASSWORD),
    "sitemaintenance": ("maintenance", MSG_MAINTENANCE),
    "servicenotavailable": ("mobile_disabled", MSG_MOBILE_DISABLED),
    "enablewsdescription": ("mobile_disabled", MSG_MOBILE_DISABLED),
    "invalidtoken": ("token_invalid", MSG_TOKEN_INVALID),
    "accessexception": ("access_denied", MSG_ACCESS_DENIED),
    "passwordisexpired": ("password_expired", MSG_PASSWORD_EXPIRED),
    "wsaccessuserexpired": ("password_expired", MSG_PASSWORD_EXPIRED),
    "usernotconfirmed": ("account_unconfirmed", MSG_UNCONFIRMED),
    "wsaccessuserunconfirmed": ("account_unconfirmed", MSG_UNCONFIRMED),
    "restoredaccountresetpassword": ("password_reset_needed", MSG_RESET_PASSWORD),
    "wsaccessusersuspended": ("account_suspended", MSG_SUSPENDED),
    "sitepolicynotagreed": ("policy_not_accepted", MSG_POLICY),
    "noguest": ("guest_not_allowed", MSG_GUEST),
    "wsaccessuserdeleted": ("wrong_password", MSG_WRONG_PASSWORD),
    "wsaccessusernologin": ("wrong_password", MSG_WRONG_PASSWORD),
    "requirecorrectaccess": ("access_denied", MSG_ACCESS_DENIED),
}


@dataclass(frozen=True)
class MoodleToken:
    token: str
    privatetoken: Optional[str] = None

    def __repr__(self) -> str:  # nie das Token zeigen, auch nicht in Tracebacks oder Logs
        return f"MoodleToken(<{len(self.token)} Zeichen>, privatetoken={'ja' if self.privatetoken else 'nein'})"

    __str__ = __repr__


def _not_moodle() -> AppError:
    return AppError("not_moodle", MSG_NOT_MOODLE)


def _clean_host(host: str) -> str:
    """Host prüfen und vereinheitlichen: klein, Umlaute als Punycode, nur erlaubte Zeichen oder eine IP."""
    host = host.strip("[]").rstrip(".")
    try:
        ipaddress.ip_address(host)
        return host.lower()
    except ValueError:
        pass
    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError):
        raise _not_moodle() from None
    labels = ascii_host.split(".")
    if not ascii_host or len(ascii_host) > 253 or not all(_HOST_LABEL.match(label) for label in labels):
        raise _not_moodle()
    return ascii_host


def _parse(url: str) -> tuple[str, str, Optional[int], str]:
    """Adresse streng zerlegen → (scheme, host, port, path). Beide Parser (urllib, urllib3) müssen dasselbe sehen."""
    if any(c in url for c in "\\@") or any(ord(c) < 33 or ord(c) == 127 for c in url):
        raise _not_moodle()  # Backslash-Trick, Benutzer in der Adresse, Leer- und Steuerzeichen
    try:
        parts = urlsplit(url)
        port = parts.port
        other = parse_url(url)
    except ValueError:
        raise _not_moodle() from None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise _not_moodle()
    host = _clean_host(parts.hostname)
    # beide Parser müssen denselben Host sehen (urllib3 liefert Umlaut-Domains schon als Punycode)
    if not other.host or _clean_host(other.host) != host or other.port != port:
        raise _not_moodle()
    path = parts.path
    if not _PATH_OK.match(path):
        raise _not_moodle()
    return parts.scheme, host, port, path


def _join(scheme: str, host: str, port: Optional[int], path: str) -> str:
    netloc = f"[{host}]" if ":" in host else host
    if port is not None and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        netloc += f":{port}"
    return urlunsplit((scheme, netloc, path.rstrip("/"), "", ""))


def check_secure(url: str) -> None:
    scheme, host, _port, _path = _parse(url)
    if scheme == "https" or (scheme == "http" and host in LOCAL_HOSTS):
        return
    raise AppError("insecure", MSG_INSECURE)


def normalize_url(text: str) -> str:
    """Eingetippte Adresse → Basis-Adresse ohne Schrägstrich am Ende („moodle.uni.de/my/“ → „https://moodle.uni.de“)."""
    raw = (text or "").strip()
    if not raw:
        raise _not_moodle()
    if "://" not in raw:
        raw = "https://" + raw
    # Anfrage und Anker abtrennen, bevor streng geprüft wird („…/?redirect=0“, „…#top“)
    raw = re.split(r"[?#]", raw, maxsplit=1)[0]
    scheme, host, port, path = _parse(raw)
    path = path.rstrip("/")
    for tail in _TAIL_PAGES:
        if path.endswith(tail):
            path = path[: -len(tail)]
            break
    url = _join(scheme, host, port, path)
    check_secure(url)
    return url


def flatten(params: dict[str, Any]) -> dict[str, str]:
    """Parameter in Moodles PHP-Form: {"courseids": [1, 2]} → courseids[0]=1, courseids[1]=2; True → 1."""
    out: dict[str, str] = {}

    def add(key: str, value: Any) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                add(f"{key}[{k}]", v)
        elif isinstance(value, (list, tuple)):
            for i, v in enumerate(value):
                add(f"{key}[{i}]", v)
        elif isinstance(value, bool):
            out[key] = "1" if value else "0"
        elif value is not None:
            out[key] = str(value)

    for k, v in params.items():
        add(k, v)
    return out


def _flag(value: Any) -> bool:
    """Moodle liefert Schalter als 0/1, "0"/"1" oder true/false."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in ("1", "true", "yes")


class _Sockets:
    """Sockets einer Moodle-Sitzung, damit ein Stop auch eine Anfrage beenden kann, auf die der Server noch nicht
    geantwortet hat (vorher erst nach dem Lese-Zeitlimit von 30 s; Prüfer R25, R37). `abort()` läuft auch im
    Signal-Handler (Mac: SIGTERM in der Moodle-Phase) und aus einem fremden Thread (iPad: SyncControl): darum ohne
    Sperre (nur `add` sperrt gegen parallele Download-Threads; list.append und tuple() sind unter dem GIL unteilbar,
    und `add` hängt erst an und räumt dann auf, so sieht ein Handler mittendrin den neuen Socket schon). TLS-Sockets
    über `socket.socket.shutdown`: schließt nur die Verbindung darunter und lässt den TLS-Zustand (`SSLSocket.shutdown`
    setzt `_sslobj = None`) unangetastet, den gerade ein anderer Thread zum Lesen benutzt (im Test enden beide Wege mit
    einem Verbindungsfehler; der vorsichtigere bleibt).

    Nach einem Stop bleibt die Liste „abgebrochen“: jede danach gemeldete Verbindung (nächste Anfrage, zweiter
    Download-Thread, Aufbau, der beim Stop noch lief) wird sofort geschlossen (Prüfer R37). Reihenfolge gegen
    Wettläufe: `abort` setzt erst das Merkzeichen und liest dann die Liste, `add` hängt erst an und prüft dann."""

    def __init__(self) -> None:
        self._socks: list[socket.socket] = []
        self._lock = threading.Lock()
        self.aborted = False

    @staticmethod
    def _shut(sock: socket.socket) -> None:
        try:
            if sock.fileno() != -1:
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
        except OSError:
            pass

    def add(self, sock: Any) -> None:
        if not isinstance(sock, socket.socket):
            return
        with self._lock:
            self._socks.append(sock)
            self._socks = [s for s in self._socks if s.fileno() != -1]  # geschlossene fallen weg
        if self.aborted:
            self._shut(sock)

    def abort(self) -> None:
        self.aborted = True
        for sock in tuple(self._socks):
            self._shut(sock)


def _abortable_pools(sockets: _Sockets) -> dict[str, Any]:
    """Pool-Klassen für urllib3, deren Verbindungen ihren Socket nach dem Aufbau melden."""

    # Gemeldet wird zweimal: der TCP-Socket gleich nach dem Aufbau (`_new_conn`, deckt einen Proxy ab, der auf CONNECT
    # nicht antwortet) und nach `connect()` der fertige Socket (bei TLS ein neues SSLSocket-Objekt; der TCP-Socket
    # gibt seinen Deskriptor dabei ab). Ein TLS-Handshake, der selbst hängt, bleibt dazwischen ungemeldet.
    class _Conn(urllib3.connection.HTTPConnection):
        def _new_conn(self) -> socket.socket:
            sock = super()._new_conn()
            sockets.add(sock)
            return sock

        def connect(self) -> None:
            super().connect()
            sockets.add(self.sock)

    class _TlsConn(urllib3.connection.HTTPSConnection):
        def _new_conn(self) -> socket.socket:
            sock = super()._new_conn()
            sockets.add(sock)
            return sock

        def connect(self) -> None:
            super().connect()
            sockets.add(self.sock)

    class _Pool(urllib3.connectionpool.HTTPConnectionPool):
        ConnectionCls = _Conn

    class _TlsPool(urllib3.connectionpool.HTTPSConnectionPool):
        ConnectionCls = _TlsConn

    return {"http": _Pool, "https": _TlsPool}


class _AbortableAdapter(requests.adapters.HTTPAdapter):
    def __init__(self, sockets: _Sockets) -> None:
        self._pools = _abortable_pools(sockets)  # vor super().__init__: das ruft init_poolmanager
        super().__init__()

    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = self._pools

    def proxy_manager_for(self, proxy: str, **proxy_kwargs: Any) -> Any:
        manager = super().proxy_manager_for(proxy, **proxy_kwargs)
        if not proxy.lower().startswith("socks"):  # SOCKS hat eigene Verbindungs-Klassen: dort nur das Zeitlimit
            manager.pool_classes_by_scheme = self._pools
        return manager


def _session(session: Optional[requests.Session]) -> requests.Session:
    if session is not None:
        return session
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    sockets = _Sockets()
    adapter = _AbortableAdapter(sockets)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    s.ordo_sockets = sockets  # type: ignore[attr-defined]
    return s


def abort_session(session: Any) -> None:
    """Laufende Anfragen der Sitzung beenden (Stop); Sitzungen von außen (Tests) haben nichts zu beenden."""
    sockets = getattr(session, "ordo_sockets", None)
    if isinstance(sockets, _Sockets):
        sockets.abort()


def _error(errorcode: str, where: str) -> AppError:
    code, message = _ERRORS.get(errorcode, ("moodle_error", MSG_MOODLE_ERROR))
    log_detail(where, RuntimeError(f"Moodle errorcode {errorcode}"))  # nur der Code, nie Text oder Token
    return AppError(code, message)


def _post(session: requests.Session, url: str, where: str, **kwargs: Any) -> requests.Response:
    """POST ohne Weiterleitungen; Netzfehler → unreachable. Ins Log nur die Art des Fehlers: die Meldung von requests
    enthielte Adresse und Proxy (Frische Augen R36), das Token steht ohnehin nur im Körper."""
    try:
        resp = session.post(url, timeout=TIMEOUT, allow_redirects=False, **kwargs)
    except requests.RequestException as e:
        log_detail(where, RuntimeError(type(e).__name__))
        raise AppError("unreachable", MSG_UNREACHABLE) from None
    if 300 <= resp.status_code < 400:
        log_detail(where, RuntimeError(f"Weiterleitung (HTTP {resp.status_code}) nicht gefolgt"))
        raise AppError("not_moodle", MSG_NOT_MOODLE)
    return resp


def _decode(resp: requests.Response, where: str, public: bool = False) -> Any:
    """Antwort als JSON. Sonst: 503 → maintenance, 403 → mobile_disabled (Web-Services/REST aus), 5xx → down,
    alles andere bei der öffentlichen Konfiguration → not_moodle, sonst → down."""
    try:
        return resp.json()
    except ValueError:
        pass
    status = resp.status_code
    log_detail(where, RuntimeError(f"keine JSON-Antwort (HTTP {status})"))
    if status == 503:
        raise AppError("maintenance", MSG_MAINTENANCE)
    if status == 403:
        raise AppError("mobile_disabled", MSG_MOBILE_DISABLED)
    if status >= 500 or not public:
        raise AppError("moodle_down", MSG_DOWN)
    raise _not_moodle()


class MoodleSite:
    """Eine Moodle-Seite vor der Anmeldung."""

    def __init__(self, url: str, session: Optional[requests.Session] = None):
        self.url = normalize_url(url)
        self.entered = self.url
        self.session = _session(session)
        self.config: dict[str, Any] = {}

    def close(self) -> None:
        self.session.close()

    def public_config(self) -> dict[str, Any]:
        """tool_mobile_get_public_config ohne Anmeldung. Danach ist self.url das `wwwroot` der Seite."""
        body = [{"index": 0, "methodname": "tool_mobile_get_public_config", "args": {}}]
        resp = _post(self.session, f"{self.entered}/lib/ajax/service-nologin.php?info=tool_mobile_get_public_config",
                     "moodle-config", json=body)
        data = _decode(resp, "moodle-config", public=True)
        if not (isinstance(data, list) and data and isinstance(data[0], dict)):
            raise _not_moodle()
        if data[0].get("error"):
            exc = data[0].get("exception")
            raise _error(str(exc.get("errorcode") if isinstance(exc, dict) else "unknown"), "moodle-config")
        cfg = data[0].get("data")
        if not isinstance(cfg, dict) or not isinstance(cfg.get("wwwroot"), str) or not cfg["wwwroot"]:
            raise _not_moodle()
        wwwroot = self._accept_wwwroot(cfg["wwwroot"])
        self.url = wwwroot
        self.config = cfg
        return cfg

    def _accept_wwwroot(self, wwwroot: str) -> str:
        """wwwroot nur übernehmen, wenn es derselbe Host ist und nicht von https auf http wechselt."""
        scheme, host, port, path = _parse(wwwroot.rstrip("/") or wwwroot)
        e_scheme, e_host, e_port, _ = _parse(self.entered)
        if host != e_host:
            log_detail("moodle-config", RuntimeError(f"wwwroot auf anderem Host ({host})"))
            raise AppError("wrong_address", f"This Moodle site's address is {host}. Enter that address instead.")
        if e_scheme == "https" and scheme != "https":
            raise AppError("insecure", MSG_INSECURE)
        url = _join(scheme, host, port, path)
        check_secure(url)
        return url

    def check_ready(self) -> None:
        """Wartung oder ausgeschalteter App-Dienst → klarer Fehler, bevor man nach dem Passwort fragt."""
        cfg = self.config or self.public_config()
        if _flag(cfg.get("maintenanceenabled")):
            raise AppError("maintenance", MSG_MAINTENANCE)
        if not _flag(cfg.get("enablemobilewebservice")):
            raise AppError("mobile_disabled", MSG_MOBILE_DISABLED)

    def login_kind(self) -> str:
        """„password“ (typeoflogin 1 mit Anmeldeformular) oder „sso“ (2/3, oder ohne Formular nur über Anbieter)."""
        cfg = self.config or self.public_config()
        if str(cfg.get("typeoflogin", "1")) != "1":
            return "sso"
        if "showloginform" in cfg and not _flag(cfg.get("showloginform")):
            return "sso"  # nur OAuth/Anbieter-Knöpfe, kein Passwortfeld
        return "password"

    def login_password(self, username: str, password: str) -> MoodleToken:
        self.check_ready()
        if self.login_kind() != "password":
            raise AppError("sso_required", MSG_SSO_REQUIRED)
        resp = _post(self.session, f"{self.url}/login/token.php", "moodle-login",
                     data={"username": username, "password": password, "service": SERVICE})
        data = _decode(resp, "moodle-login")
        if not isinstance(data, dict):
            raise AppError("moodle_down", MSG_DOWN)
        if isinstance(data.get("token"), str) and data["token"]:
            private = data.get("privatetoken")
            return MoodleToken(data["token"], private if isinstance(private, str) and private else None)
        raise _error(str(data.get("errorcode") or "unknown"), "moodle-login")


class MoodleClient:
    """Aufrufe mit Token. `relogin` (optional) holt ein neues Token, z. B. per Passwort aus dem Schlüsselbund;
    es wird höchstens einmal je Client benutzt."""

    def __init__(self, url: str, token: MoodleToken, session: Optional[requests.Session] = None,
                 relogin: Optional[Callable[[], MoodleToken]] = None):
        check_secure(url)
        self.url = url.rstrip("/")
        self.token = token
        self.session = _session(session)
        self.relogin = relogin
        self._relogin_used = False

    def close(self) -> None:
        self.session.close()

    def abort(self) -> None:
        """Stop: laufende Anfragen sofort beenden, auch vor der Antwort des Servers (Downloads in anderen Threads mit)."""
        abort_session(self.session)

    def _diagnose(self, function: str, errorcode: str, where: str) -> AppError:
        """`accessexception`/`invalidtoken` ohne (weitere) Neuanmeldung klären:
        1. Dienst aus oder Wartung (öffentliche Konfiguration) → mobile_disabled / maintenance;
        2. `invalidtoken` → token_invalid;
        3. `accessexception`: gilt das Token noch? Probe mit core_webservice_get_site_info (im Dienst immer erlaubt):
           geht sie, ist nur diese Funktion verboten → access_denied; sonst ist das Token abgelaufen → token_invalid.
           (Sonst hieße es bei SSO bei jeder verbotenen Funktion „Sign in again“, endlos.)"""
        site = MoodleSite(self.url, session=self.session)
        site.entered = self.url
        try:
            site.check_ready()  # wirft mobile_disabled / maintenance, wenn das der Grund ist
        except AppError as e:
            if e.code in ("mobile_disabled", "maintenance"):
                return e
        log_detail(where, RuntimeError(f"Moodle errorcode {errorcode}"))
        if errorcode == "invalidtoken" or function == "core_webservice_get_site_info":
            return AppError("token_invalid", MSG_TOKEN_INVALID)
        data = {"wstoken": self.token.token, "wsfunction": "core_webservice_get_site_info", **WS_SETTINGS}
        try:
            probe = _decode(_post(self.session, f"{self.url}/webservice/rest/server.php", where, data=data), where)
        except AppError:
            return AppError("token_invalid", MSG_TOKEN_INVALID)
        if isinstance(probe, dict) and "userid" in probe and "errorcode" not in probe:
            return AppError("access_denied", MSG_ACCESS_DENIED)
        return AppError("token_invalid", MSG_TOKEN_INVALID)

    def call(self, function: str, **params: Any) -> Any:
        where = f"moodle-{function}"
        for _attempt in range(2):  # feste Obergrenze: ein Fehler in der Neuanmelde-Logik kann nie endlos laufen
            data = {"wstoken": self.token.token, "wsfunction": function, **WS_SETTINGS, **flatten(params)}
            resp = _post(self.session, f"{self.url}/webservice/rest/server.php", where, data=data)
            result = _decode(resp, where)
            if not (isinstance(result, dict) and ("exception" in result or "errorcode" in result)):
                return result
            errorcode = str(result.get("errorcode") or "unknown")
            if errorcode not in ("invalidtoken", "accessexception"):
                raise _error(errorcode, where)
            if self.relogin is not None and not self._relogin_used:
                self._relogin_used = True  # vor dem Versuch: auch ein fehlgeschlagener zählt (Kontosperre)
                self.token = self.relogin()
                continue
            raise self._diagnose(function, errorcode, where)
        raise AppError("token_invalid", MSG_TOKEN_INVALID)

    def site_info(self) -> dict[str, Any]:
        """Konto und erlaubte Funktionen. Achtung: enthält `userprivateaccesskey` (Geheimnis), nie loggen."""
        info = self.call("core_webservice_get_site_info")
        if not isinstance(info, dict) or "userid" not in info:
            raise AppError("moodle_error", MSG_MOODLE_ERROR)
        return info
