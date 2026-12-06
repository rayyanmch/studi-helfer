"""Moodle-Anmeldung über die Seite der Hochschule (SSO, M4), Teil ohne Fenster.

Ablauf wie bei der offiziellen App (Protokoll aus `admin/tool/mobile/launch.php` in Moodle 4.5 gelesen, kein Code
übernommen): Die App öffnet `launch.php?service=moodle_mobile_app&passport=<Zufall>&urlscheme=moodlemobile` in einem
eigenen Fenster. Nach der Anmeldung leitet Moodle auf `moodlemobile://token=<base64>` um, darin
`siteid:::token[:::privatetoken]` mit `siteid = md5(wwwroot + passport)`. Das `privatetoken` gibt es nur über https,
nur direkt nach einer Anmeldung mit neuem Token und nie für Admins. Moodle ersetzt das Schema durch `forcedurlscheme`
(Standard „moodlemobile“), deshalb fängt das Fenster genau dieses Schema ab (Mac: `desktop/lib/moodle-sso.js`).

Hier: `start` (Seite prüfen, Passport und Startadresse), `parse_redirect` (Umleitung prüfen) und `finish` (Token prüfen,
echten Kontonamen holen, in den Schlüsselbund „Ordo Moodle“). Das Token kommt nur über stdin an den Helfer und landet
nie in Logs, Fehlertexten oder Adressen; config.json schreibt `desktop/lib/setup.js` (Anmeldeart „sso“).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
from typing import Any
from urllib.parse import unquote, urlencode

import keyring.errors

from ..common import AppError, log_detail

SCHEME = "moodlemobile"
SERVICE = "moodle_mobile_app"
MSG_SSO_FAILED = "Signing in through your university didn't finish. Please try again."
MSG_SSO_UNAVAILABLE = "This Moodle site doesn't let apps like Ordo sign in through your university's page."
_PASSPORT = re.compile(r"[0-9a-f]{32}")
_TOKEN = re.compile(r"[A-Za-z0-9]{1,128}")
_SITEID = re.compile(r"[0-9a-f]{32}")


def new_passport() -> str:
    """Zufall je Anmeldung (wie die App: nur einmal gültig); prüft, dass die Umleitung zu diesem Fenster gehört."""
    return secrets.token_hex(16)


def launch_url(wwwroot: str, passport: str, base: str | None = None) -> str:
    """Startadresse; `base` = `launchurl` der Seite (berücksichtigt einen umbenannten Admin-Ordner, `$CFG->admin`)."""
    query = urlencode({"service": SERVICE, "passport": passport, "urlscheme": SCHEME})
    return f"{base or wwwroot.rstrip('/') + '/admin/tool/mobile/launch.php'}?{query}"


def _plain(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 2000 and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def root_ok(raw: Any, url: str) -> bool:
    """Ist `raw` (Moodles `$CFG->wwwroot` aus der öffentlichen Konfiguration) dieselbe Seite wie die geprüfte Adresse
    `url`? Moodle rechnet `siteid` mit dem Rohwert, auch wenn er `:443`, Großbuchstaben oder „/“ am Ende hat (Prüfer
    R38); gespeichert wird weiter die geprüfte Form."""
    from urllib.parse import urlsplit

    if not _plain(raw):
        return False
    try:
        a, b = urlsplit(raw), urlsplit(url)
        return a.scheme.lower() == b.scheme.lower() and (a.hostname or "").rstrip(".") == (b.hostname or "")
    except ValueError:
        return False


def _launch_ok(launch: Any, root: str) -> bool:
    """`launchurl` nur nehmen, wenn sie auf derselben Seite unter `wwwroot` liegt und auf launch.php endet."""
    return (_plain(launch) and launch.startswith(root.rstrip("/") + "/") and launch.endswith("/tool/mobile/launch.php")
            and not any(ch in launch for ch in "?#\\") and "/../" not in launch and "/./" not in launch)


def _app_sso_allowed(cfg: dict[str, Any]) -> bool:
    """launch.php lässt Apps nur bei `typeoflogin` 2/3 oder mit OAuth2 herein (sonst `pluginnotenabledorconfigured`,
    bevor überhaupt die Anmeldeseite kommt; Prüfer R38). OAuth2 erkennt Ordo an den Anbieter-Adressen."""
    if str(cfg.get("typeoflogin", "1")) != "1":
        return True
    providers = cfg.get("identityproviders")
    return any(isinstance(ip, dict) and isinstance(ip.get("url"), str) and "/auth/oauth2/login.php" in ip["url"]
               for ip in (providers if isinstance(providers, list) else []))


def is_redirect(url: Any) -> bool:
    """Gehört die Adresse zum abgefangenen Schema (auch groß geschrieben)?"""
    return isinstance(url, str) and url[:len(SCHEME) + 3].lower() == f"{SCHEME}://"


def _failed(reason: str) -> AppError:
    log_detail("moodle-sso", RuntimeError(reason))  # nur der Grund, nie die Adresse (darin steht das Token)
    return AppError("sso_failed", MSG_SSO_FAILED)


def parse_redirect(redirect: Any, wwwroot: str, passport: str) -> tuple[str, str | None]:
    """`moodlemobile://token=<base64>` prüfen: `siteid` muss md5(wwwroot + passport) sein (sonst gehört die Umleitung
    zu einer anderen Seite oder Anmeldung). Gibt Token und privates Token (oder None) zurück."""
    if not is_redirect(redirect):
        raise _failed("kein moodlemobile-Schema")
    rest = redirect[len(SCHEME) + 3:]
    if not rest.lower().startswith("token="):
        raise _failed("ohne token=")
    data = unquote(rest[len("token="):]).strip().rstrip("/")  # Browser hängen manchmal „/“ an oder kodieren „=“
    try:
        decoded = base64.b64decode(data + "=" * (-len(data) % 4), validate=True).decode("ascii")
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise _failed("kein base64") from None
    parts = decoded.split(":::")
    if len(parts) not in (2, 3) or not _SITEID.fullmatch(parts[0]):
        raise _failed("Aufbau falsch")
    expected = hashlib.md5((wwwroot + passport).encode("utf-8")).hexdigest()
    if not hmac.compare_digest(parts[0], expected):
        raise _failed("siteid passt nicht")
    token = parts[1]
    private = parts[2] if len(parts) == 3 else None
    if not _TOKEN.fullmatch(token) or (private is not None and not _TOKEN.fullmatch(private)):
        raise _failed("Token-Zeichen")
    return token, private


def start(url: Any) -> dict[str, Any]:
    """Seite prüfen und die Startadresse für das Fenster liefern. Bei `typeoflogin` 1 nur mit OAuth2-Anbieter (sonst
    lehnt `launch.php` Apps ab → `sso_unavailable`); `siteRoot` = Moodles `wwwroot` roh für die siteid-Prüfung."""
    from .account import address_ok
    from .client import MoodleSite

    if not isinstance(url, str) or not url.strip() or len(url) > 2000:
        raise AppError("invalid", "Enter your university's Moodle address.")
    site = MoodleSite(url)
    try:
        site.check_ready()
        address_ok(site.url)
        wwwroot = site.url
        cfg = site.config or {}
    finally:
        site.close()
    if not _app_sso_allowed(cfg):
        raise AppError("sso_unavailable", MSG_SSO_UNAVAILABLE)
    raw = cfg.get("wwwroot")
    site_root = raw if root_ok(raw, wwwroot) else wwwroot
    launch = cfg.get("launchurl")
    passport = new_passport()
    return {"url": wwwroot, "siteRoot": site_root, "passport": passport,
            "launchUrl": launch_url(site_root, passport, launch if _launch_ok(launch, site_root) else None)}


def finish(url: Any, passport: Any, redirect: Any, device: str = "Mac", site_root: Any = None) -> dict[str, Any]:
    """Umleitung prüfen (mit Moodles rohem `wwwroot` aus `start`, sonst der geprüften Adresse), mit dem Token den
    echten Kontonamen holen und Token (ohne Passwort) speichern."""
    from . import credentials
    from .account import address_ok
    from .client import MoodleClient, MoodleToken
    from ..sources import _text_ok, moodle_url_ok

    if not isinstance(url, str) or not moodle_url_ok(url):
        raise AppError("invalid", "Enter your university's Moodle address.")
    if not isinstance(passport, str) or not _PASSPORT.fullmatch(passport):
        raise _failed("Passport fehlt")
    address_ok(url)
    token, private = parse_redirect(redirect, site_root if root_ok(site_root, url) else url, passport)
    client = MoodleClient(url, MoodleToken(token, private))
    try:
        real = client.site_info().get("username")
    finally:
        client.close()
    if not _text_ok(real):
        raise AppError("moodle_error", "Moodle reported a problem. Try again later.")
    try:
        credentials.save(url, real, MoodleToken(token, private))
    except keyring.errors.KeyringError as e:
        log_detail("moodle-keychain", e)
        raise AppError("keychain", f"Could not save your Moodle sign-in on this {device}. Please try again.") from None
    return {"url": url, "username": real, "login": "sso"}
