"""Schlüsselbund für Unterprozess-Tests (nur Entwicklung, liegt nicht in studi_sync/).

Einbinden mit PYTHON_KEYRING_BACKEND=ordo_test_keyring.FileKeyring, PYTHONPATH=<dieser Ordner> und
ORDO_TEST_KEYRING_FILE=<JSON-Datei im Temp-Ordner des Tests>. Gespeichert werden nur Einträge des Dienstes
„Ordo Moodle“ für Konten auf dem eigenen Rechner („…@localhost…“, Test-Moodle). Alles andere: lesen → None,
schreiben/löschen → Fehler. So erreicht ein Test nie den echten Schlüsselbund und nie „Studi-Helfer ILIAS“.
"""

import json
import os
from pathlib import Path
from typing import Optional

import keyring.backend
import keyring.errors

SERVICE = "Ordo Moodle"


def _allowed(service: str, username: str) -> bool:
    return service == SERVICE and "@localhost:" in username


class FileKeyring(keyring.backend.KeyringBackend):
    priority = 1  # type: ignore[assignment]

    @property
    def _file(self) -> Path:
        path = os.environ.get("ORDO_TEST_KEYRING_FILE")
        if not path:
            raise keyring.errors.KeyringError("ORDO_TEST_KEYRING_FILE fehlt")
        return Path(path)

    def _read(self) -> dict[str, str]:
        try:
            data = json.loads(self._file.read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def get_password(self, service: str, username: str) -> Optional[str]:
        if not _allowed(service, username):
            return None
        return self._read().get(username)

    def set_password(self, service: str, username: str, password: str) -> None:
        if not _allowed(service, username):
            raise keyring.errors.PasswordSetError("Testschlüsselbund: nur „Ordo Moodle“ für localhost")
        data = self._read()
        data[username] = password
        self._file.write_text(json.dumps(data))
        self._file.chmod(0o600)

    def delete_password(self, service: str, username: str) -> None:
        data = self._read()
        if not _allowed(service, username) or username not in data:
            raise keyring.errors.PasswordDeleteError("kein Eintrag")
        del data[username]
        self._file.write_text(json.dumps(data))
