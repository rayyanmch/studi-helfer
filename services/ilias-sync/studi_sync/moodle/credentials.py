"""Moodle-Zugang im Schlüsselbund (eigener Dienst, getrennt von „Studi-Helfer ILIAS“).

Dienst „Ordo Moodle“, Konto „<benutzername>@<host>[:port][/pfad]“ (Benutzername klein wie bei Moodle; Port und Pfad,
damit mehrere Moodle-Seiten auf einem Host, z. B. „/ws2324“ und „/aktuell“, sich nicht überschreiben),
Wert JSON: {"token": …, "privatetoken": …?, "password": …?}.
Das Passwort steht nur bei Passwort-Anmeldung drin (damit Ordo ein abgelaufenes Token still neu holen kann), bei SSO
nie. Nichts davon kommt in config.json, Logs oder Fehlertexte.
"""

import json
from typing import Any, Optional

import keyring
import keyring.errors

from ..common import log_detail
from .client import MoodleToken, normalize_url

KEYCHAIN_SERVICE = "Ordo Moodle"


def account(url: str, username: str) -> str:
    name = (username or "").strip().lower()
    if not name:
        raise ValueError("username nötig")
    base = normalize_url(url)  # streng geprüft, ohne Schrägstrich am Ende
    return f"{name}@{base.split('://', 1)[1]}"


def save(url: str, username: str, token: MoodleToken, password: Optional[str] = None) -> None:
    value: dict[str, Any] = {"token": token.token}
    if token.privatetoken:
        value["privatetoken"] = token.privatetoken
    if password:
        value["password"] = password
    keyring.set_password(KEYCHAIN_SERVICE, account(url, username), json.dumps(value))


def _load(url: str, username: str) -> dict[str, Any]:
    raw = keyring.get_password(KEYCHAIN_SERVICE, account(url, username))
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        log_detail("moodle-keychain", RuntimeError("Eintrag ist kein JSON"))  # Inhalt nie ausgeben
        return {}
    return value if isinstance(value, dict) else {}


def load_token(url: str, username: str) -> Optional[MoodleToken]:
    value = _load(url, username)
    if not value.get("token"):
        return None
    return MoodleToken(str(value["token"]), str(value["privatetoken"]) if value.get("privatetoken") else None)


def load_password(url: str, username: str) -> Optional[str]:
    password = _load(url, username).get("password")
    return str(password) if password else None


def delete(url: str, username: str) -> None:
    try:
        keyring.delete_password(KEYCHAIN_SERVICE, account(url, username))
    except keyring.errors.PasswordDeleteError:
        pass
