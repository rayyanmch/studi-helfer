"""Schlüsselbund auf iPad/iPhone: keyring-Backend über das eingebaute Modul `_ordo_native` (mobile/ios).

Auf dem Mac legt keyring das Uni-Passwort im macOS-Schlüsselbund ab. Auf iOS gibt es dieses Backend nicht; die native
Schicht stellt stattdessen `_ordo_native` bereit (iOS-Keychain der App):

    keychain_get(service, account) -> str | None
    keychain_set(service, account, password) -> None      (RuntimeError bei Fehler)
    keychain_delete(service, account) -> bool              (False = gab es nicht)

install() setzt dieses Backend für den ganzen Prozess (common.py ruft es beim Import auf, sobald `_ordo_native`
importierbar ist). Dadurch laufen alle keyring.get_password/set_password/delete_password-Aufrufe unverändert:
__main__.py, sync.py, appapi/session.py und PFERD selbst (`[auth:ilias] type = keyring`).

Das Passwort wird hier weder geloggt noch zwischengespeichert; Fehlermeldungen enthalten es nie.
"""

from __future__ import annotations

import importlib
from typing import Any, Optional

from jaraco.classes import properties
from keyring.backend import KeyringBackend
from keyring.errors import KeyringError, PasswordDeleteError, PasswordSetError

_installed = False


def native() -> Optional[Any]:
    """Das Modul der nativen Schicht oder None (Mac, Tests ohne Attrappe)."""
    try:
        return importlib.import_module("_ordo_native")
    except ImportError:
        return None


class OrdoNativeKeyring(KeyringBackend):
    """iOS-Schlüsselbund über _ordo_native. Dienst = service („Studi-Helfer ILIAS“), Konto = Uni-Kennung."""

    @properties.classproperty
    def priority(cls) -> float:  # noqa: N805 – keyring erwartet eine Klassen-Eigenschaft
        # Ohne _ordo_native nicht „viable“: keyring wählt dann auf dem Mac weiter den macOS-Schlüsselbund,
        # auch wenn dieses Modul (z. B. in Tests) importiert wurde.
        if native() is None:
            raise RuntimeError("_ordo_native is not available")
        return 9

    def __init__(self, module: Any = None) -> None:
        super().__init__()
        self._native = module if module is not None else importlib.import_module("_ordo_native")

    def get_password(self, service: str, username: str) -> Optional[str]:
        try:
            value = self._native.keychain_get(service, username)
        except Exception as e:  # noqa: BLE001
            raise KeyringError(f"iOS keychain read failed ({type(e).__name__})") from None
        return value if isinstance(value, str) else None

    def set_password(self, service: str, username: str, password: str) -> None:
        try:
            self._native.keychain_set(service, username, password)
        except Exception as e:  # noqa: BLE001 – Text der nativen Schicht (OSStatus), nie das Passwort
            raise PasswordSetError(f"iOS keychain write failed ({type(e).__name__}: {e})") from None

    def delete_password(self, service: str, username: str) -> None:
        try:
            found = self._native.keychain_delete(service, username)
        except Exception as e:  # noqa: BLE001 – echter Fehler, nicht „gibt es nicht“
            raise KeyringError(f"iOS keychain delete failed ({type(e).__name__})") from None
        if not found:
            raise PasswordDeleteError("Password not found")


def install() -> bool:
    """Setzt das Backend, wenn _ordo_native da ist. True = iOS-Schlüsselbund aktiv. Mehrfacher Aufruf schadet nicht."""
    global _installed
    if _installed:
        return True
    module = native()
    if module is None:
        return False
    import keyring

    keyring.set_keyring(OrdoNativeKeyring(module))
    _installed = True
    return True
