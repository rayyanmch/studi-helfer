"""Sperre und Markierung für das lokale Test-Moodle (nur Entwicklung, liegt nicht in studi_sync/).

- Sperre über Prozesse (flock auf `<dev>/moodle-tests.lock`): Wer das Test-Moodle nur liest (Live-Tests,
  check_manifest.py, Aufnahme der Fixtures), teilt sie; wer es kurz verändert (Datei ersetzen, Fehlerfälle
  umschalten), hält sie allein. So sehen parallele Läufe (mehrere Prüf-Agents, regress.sh) nie einen Zwischenstand.
- Markierung `<dev>/moodle-replaced.json`: Ein Test schreibt sie, bevor er eine Datei ersetzt, und löscht sie erst
  nach dem Zurückstellen. Liegt sie da, ist ein Schreiber hart abgebrochen (SIGKILL, Zeitlimit mit `_exit`): Das
  Test-Moodle ist noch verändert. `heal()` stellt dann zurück (nur mit der Sperre allein aufrufen).
`<dev>` = `ORDO_MOODLE_DEV` oder `~/ordo-moodle-dev` des echten Benutzers (auch wenn HOME umgeleitet ist).
"""

import fcntl
import json
import os
import pwd
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent


def dev_dir() -> Path:
    return Path(os.environ.get("ORDO_MOODLE_DEV") or Path(pwd.getpwuid(os.getuid()).pw_dir) / "ordo-moodle-dev")


def marker_path() -> Path:
    return dev_dir() / "moodle-replaced.json"


class Lock:
    """flock mit Wartezeit; `set_mode` wechselt zwischen geteilt und allein (nicht atomar, wie flock selbst)."""

    def __init__(self, exclusive: bool = False, wait: float = 120.0):
        self.exclusive = exclusive
        self.wait = wait
        self.fd: Optional[int] = None

    def _flock(self, exclusive: bool) -> None:
        assert self.fd is not None
        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        deadline = time.monotonic() + self.wait
        while True:
            try:
                fcntl.flock(self.fd, mode | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Test-Moodle seit {self.wait:.0f} s von einem anderen Lauf gesperrt "
                                       f"({dev_dir() / 'moodle-tests.lock'})") from None
                time.sleep(0.2)

    def acquire(self) -> "Lock":
        dev_dir().mkdir(parents=True, exist_ok=True)
        self.fd = os.open(dev_dir() / "moodle-tests.lock", os.O_CREAT | os.O_RDWR, 0o644)
        try:
            self._flock(self.exclusive)
        except BaseException:
            os.close(self.fd)
            self.fd = None
            raise
        return self

    def set_mode(self, exclusive: bool) -> None:
        if exclusive != self.exclusive:
            self._flock(exclusive)
            self.exclusive = exclusive

    def release(self) -> None:
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None

    def __enter__(self) -> "Lock":
        return self.acquire()

    def __exit__(self, *exc: Any) -> None:
        self.release()


def read_marker() -> Optional[dict[str, Any]]:
    try:
        data = json.loads(marker_path().read_text())
    except (OSError, ValueError):
        return None if not marker_path().exists() else {}
    return data if isinstance(data, dict) else {}


def write_marker(info: dict[str, Any]) -> None:
    dev_dir().mkdir(parents=True, exist_ok=True)
    tmp = marker_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False))
    os.replace(tmp, marker_path())


def clear_marker() -> None:
    marker_path().unlink(missing_ok=True)


def replace_file(action: str, cmid: int, filepath: str, filename: str, content_b64: Optional[str] = None,
                 env: Optional[dict[str, str]] = None) -> dict[str, Any]:
    """php/replace_file.php über moodle.sh aufrufen; gibt die JSON-Antwort zurück (Fehler → RuntimeError)."""
    args = ["bash", str(HERE / "moodle.sh"), "php", str(HERE / "php" / "replace_file.php"), f"ORDO_ACTION={action}",
            f"ORDO_CMID={cmid}", f"ORDO_FILEPATH={filepath}", f"ORDO_FILENAME={filename}"]
    if content_b64 is not None:
        args.append(f"ORDO_CONTENT_B64={content_b64}")
    r = subprocess.run(args, capture_output=True, text=True, timeout=120, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"replace_file.php {action}: {r.stderr.strip()[-500:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def heal(env: Optional[dict[str, str]] = None) -> bool:
    """Liegt eine Markierung, alle gesicherten Originale zurücklegen (`restore_all`, braucht keine Angaben aus der
    Markierung) und die Markierung löschen. Nur mit der Sperre allein aufrufen. Gibt zurück, ob etwas zu tun war."""
    if read_marker() is None:
        return False
    args = ["bash", str(HERE / "moodle.sh"), "php", str(HERE / "php" / "replace_file.php"), "ORDO_ACTION=restore_all"]
    r = subprocess.run(args, capture_output=True, text=True, timeout=120, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"replace_file.php restore_all: {r.stderr.strip()[-500:]}")
    clear_marker()
    return True
