"""Uni-Postfach auf dem iPad: Port von desktop/lib/unimail.js (window.studi.unimail).

Die eigentliche Arbeit (IMAP/SMTP) macht wie auf dem Mac studi_sync/unimail.py. Hier nur, was
Electron drumherum tut: „verbunden“ merken (unimail.json im Datenordner), geladene Mails im Speicher
halten (danach holt ein Abruf nur Ordner und Gelesen-Status), nie zwei Abrufe gleichzeitig.
Das Passwort kommt aus dem Schlüsselbund (auf iOS über _ordo_native, siehe ios_keyring.py).
"""

from __future__ import annotations

import threading
import time
from typing import Any

from ..common import KEYCHAIN_SERVICE, AppError, log_detail
from .store import DATA_DIR, load_config, read_json, write_json

STATE_FILE = DATA_DIR / "unimail.json"
_GENERIC = "Something went wrong with university mail."

_cache: dict[str, dict[str, Any]] = {}  # id → ganze Mail (ohne folder/unread)
_listing = threading.Lock()  # nie zwei Abrufe gleichzeitig


def _fail(code: str | None = None, message: str | None = None) -> dict[str, Any]:
    return {"ok": False, "code": code or "failed", "message": message or _GENERIC}


def _login() -> tuple[str, str]:
    """Wie _mail_login/_password_for im Helfer."""
    import keyring
    import keyring.errors

    username = load_config().get("username")
    if not username:
        raise AppError("not_logged_in", "You are not signed in. Please sign in again.")
    try:
        password = keyring.get_password(KEYCHAIN_SERVICE, username)
    except keyring.errors.KeyringError as e:
        log_detail("keychain", e)
        raise AppError("keychain", "Could not read your saved password. Please sign in again.") from None
    if not password:
        raise AppError("not_logged_in", "Your saved password is missing. Please sign in again.")
    return username, password


def _run(fn, *args: Any) -> dict[str, Any]:
    """Helfer-Funktion aufrufen; Fehler in die Form von unimail.js fail() bringen."""
    try:
        return fn(*_login(), *args)
    except AppError as e:
        return {"type": "error", "code": e.code, "message": e.message}
    except Exception as e:  # noqa: BLE001 – Technik ins Log, Oberfläche bekommt einen Satz
        log_detail("unimail", e)
        return {"type": "error", "code": "failed", "message": _GENERIC}


def status() -> dict[str, Any]:
    username = load_config().get("username")
    state = read_json(STATE_FILE, {})
    connected = bool(username and isinstance(state, dict) and state.get("connected"))
    return {"signedIn": bool(username), "connected": connected, "address": f"{username}@smail.uni-koeln.de" if username else ""}


def connect() -> dict[str, Any]:
    from .. import unimail

    res = _run(unimail.check)
    if res.get("type") != "result":
        return _fail(res.get("code"), res.get("message"))
    write_json(STATE_FILE, {"connected": True, "connectedAt": int(time.time() * 1000)})
    return {"ok": True, "address": res.get("address", "")}


def disconnect() -> dict[str, Any]:
    write_json(STATE_FILE, {"connected": False})
    _cache.clear()
    return {"ok": True}


def mails() -> dict[str, Any]:
    from .. import unimail

    if not status()["connected"]:
        return {"ok": False, "code": "not_connected", "message": "University mail is not connected."}
    with _listing:
        res = _run(unimail.list_mails, set(_cache.keys()))
    if res.get("type") != "result":
        return _fail(res.get("code"), res.get("message"))
    out: list[dict[str, Any]] = []
    live: set[str] = set()
    for m in res.get("mails") or []:
        mid = m.get("id")
        if not m.get("known"):
            _cache[mid] = {k: v for k, v in m.items() if k not in ("folder", "unread", "known")}
        base = _cache.get(mid)
        if not base or mid in live:
            continue
        live.add(mid)
        out.append({**base, "folder": m.get("folder"), "unread": m.get("unread")})
    for mid in list(_cache):  # was der Server nicht mehr kennt, fliegt raus
        if mid not in live:
            del _cache[mid]
    return {"ok": True, "mails": out}


def modify(mail_id: Any, change: dict[str, Any] | None = None) -> dict[str, Any]:
    from .. import unimail

    change = change or {}
    unread = change.get("unread")
    archive = change.get("archive") is True
    res = _run(unimail.modify, str(mail_id), unread if isinstance(unread, bool) else None, archive)
    if res.get("type") != "result":
        return _fail(res.get("code"), res.get("message"))
    if archive:
        _cache.pop(str(mail_id), None)  # im Archiv bekommt sie eine neue Id
    return {"ok": True}


def send(mail: dict[str, Any] | None = None) -> dict[str, Any]:
    from .. import unimail

    m = mail or {}
    res = _run(unimail.send, {"to": m.get("to"), "subject": m.get("subject"), "body": m.get("body"), "inReplyTo": m.get("inReplyTo")})
    if res.get("type") != "result":
        return _fail(res.get("code"), res.get("message"))
    return {"ok": True, "id": res.get("id") or ""}
