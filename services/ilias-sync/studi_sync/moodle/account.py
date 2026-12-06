"""Moodle-Konto für die Oberfläche: Seite prüfen, anmelden, Kurse auflisten, abmelden.

Gemeinsam für die Helfer-Befehle (`moodle-check` …, `__main__.py`, Mac) und die iPad-Fassung (`appapi/session.py`,
`appapi/files.py`). Jede Funktion gibt ein fertiges Ergebnis zurück oder wirft `AppError` mit verständlichem Satz.
config.json schreibt diese Datei nie (das tun `desktop/lib/setup.js` bzw. `appapi/files.py`); Token und Passwort
landen nur im Schlüsselbund-Dienst „Ordo Moodle“ (`credentials`).
"""

from __future__ import annotations

import html
import unicodedata
from typing import Any

import keyring.errors

from ..common import AppError, log_detail


def site_text(value: object, limit: int = 200) -> str:
    """Name aus der öffentlichen Konfiguration für die Oberfläche: Text, ohne Steuerzeichen, gekürzt."""
    text = html.unescape(value) if isinstance(value, str) else ""
    # Steuerzeichen (Zeilenumbruch, Tab …) trennen Wörter → Leerzeichen; Format-/Bidi-Zeichen fallen weg
    text = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in text
                   if unicodedata.category(ch) == "Cc" or unicodedata.category(ch)[0] != "C")
    return " ".join(text.split())[:limit]


def address_ok(wwwroot: str) -> None:
    """Nur Adressen, die Ordo in config.json speichern und wiederfinden kann (sources.moodle_url_ok; z. B. keine
    wwwroot auf „…/my“ oder unter einer IP-v6-Adresse): sonst passte das Schlüsselbund-Konto nicht zur Konfiguration."""
    from ..sources import moodle_url_ok

    if not moodle_url_ok(wwwroot):
        raise AppError("unsupported_address", "Ordo can't use this Moodle address yet. Please contact Ordo support.")


def check(url: Any) -> dict[str, Any]:
    """Öffentliche Abfrage der Seite: Adresse, Anmeldeart, Name, Anbieter für die Anmeldung über die Hochschule."""
    from .client import MoodleSite

    if not isinstance(url, str) or not url.strip() or len(url) > 2000:
        raise AppError("invalid", "Enter your university's Moodle address.")
    site = MoodleSite(url)
    try:
        site.check_ready()
        address_ok(site.url)
        kind = site.login_kind()
        cfg = site.config or {}
        raw = cfg.get("identityproviders")
        providers = [site_text(p.get("name")) for p in (raw if isinstance(raw, list) else [])
                     if isinstance(p, dict) and site_text(p.get("name"))]
        return {"url": site.url, "login": kind, "siteName": site_text(cfg.get("sitename")), "providers": providers[:10]}
    finally:
        site.close()


def login(url: Any, username: Any, password: Any, device: str = "Mac") -> dict[str, Any]:
    """Anmelden mit Passwort; Token und Passwort in den Schlüsselbund. Gibt Adresse und echten Kontonamen zurück."""
    from . import credentials
    from .client import MoodleClient, MoodleSite
    from ..sources import _text_ok

    username = username.strip() if isinstance(username, str) else ""
    if not isinstance(url, str) or not url.strip():
        raise AppError("invalid", "Enter your university's Moodle address.")
    if not username or not isinstance(password, str) or not password or "\n" in password or "\r" in password:
        raise AppError("wrong_password", "Enter your Moodle username and password.")
    site = MoodleSite(url)
    try:
        token = site.login_password(username, password)
        wwwroot = site.url
    finally:
        site.close()
    address_ok(wwwroot)
    # Moodle bereinigt den Namen beim Anmelden selbst („student 1“ → „student1“, Großbuchstaben) und meldet trotzdem
    # Erfolg: gespeichert und gemeldet wird der echte Kontoname, sonst passte der Schlüssel nie zur Konfiguration
    client = MoodleClient(wwwroot, token)
    try:
        real = client.site_info().get("username")
    finally:
        client.close()
    if not _text_ok(real):
        raise AppError("moodle_error", "Moodle reported a problem. Try again later.")
    try:
        credentials.save(wwwroot, real, token, password)
    except keyring.errors.KeyringError as e:
        log_detail("moodle-keychain", e)
        raise AppError("keychain", f"Could not save your Moodle sign-in on this {device}. Please try again.") from None
    return {"url": wwwroot, "username": real, "login": "password"}


def courses(cfg: Any) -> list[dict[str, Any]]:
    """Eingeschriebene Kurse in der Form der ILIAS-Kursliste (Ids „mdl-…“), Konto aus dem Block `moodle`."""
    from . import courses as moodle_courses
    from .run import open_client
    from ..sources import moodle_account

    if moodle_account(cfg) is None:
        raise AppError("not_logged_in", "You are not signed in to Moodle.")
    client = open_client(cfg)
    try:
        return moodle_courses.list_courses(client)
    finally:
        client.close()


def logout(candidates: list[tuple[Any, Any]]) -> None:
    """Schlüssel zu allen genannten Konten löschen; zu ungültigen Angaben gibt es keinen Eintrag."""
    from . import credentials

    for url, username in candidates:
        if not isinstance(url, str) or not isinstance(username, str):
            continue
        try:
            credentials.delete(url, username)
        except (ValueError, AppError):
            pass
