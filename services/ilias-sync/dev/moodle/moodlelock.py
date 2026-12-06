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
import sys
import time
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent


def dev_dir() -> Path:
    return Path(os.environ.get("ORDO_MOODLE_DEV") or Path(pwd.getpwuid(os.getuid()).pw_dir) / "ordo-moodle-dev")


def marker_path() -> Path:
    return dev_dir() / "moodle-replaced.json"


class Lock:
    """flock mit Wartezeit. `set_mode` gibt die Sperre erst ganz frei und nimmt sie dann neu (bewusst nicht als
    Hochstufen: auf macOS behält ein gescheitertes Hochstufen die geteilte Sperre, zwei hochstufende Läufe blockierten
    sich dann bis zum Ablauf der Wartezeit; Skeptiker R18). Dazwischen kann ein anderer Lauf drankommen."""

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
        """Wechsel geteilt ↔ allein. Bei TimeoutError ist die Sperre danach ganz frei (nicht mehr gehalten)."""
        if exclusive != self.exclusive:
            assert self.fd is not None
            fcntl.flock(self.fd, fcntl.LOCK_UN)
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


# Normalzustand der Einstellungen, die record_fixtures.py für die Fehlerfälle umschaltet
DEFAULT_SETTINGS = (("mobile", "1"), ("maintenance", "0"), ("typeoflogin", "1"), ("webservices", "1"))


def _moodle_sh(env: Optional[dict[str, str]], *args: str) -> None:
    r = subprocess.run(["bash", str(HERE / "moodle.sh"), *args], capture_output=True, text=True, timeout=180, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"moodle.sh {' '.join(args[:2])}: {r.stderr.strip()[-500:]}")


def heal(env: Optional[dict[str, str]] = None) -> bool:
    """Liegt eine Markierung, das Test-Moodle zurückstellen und die Markierung löschen. Nur mit der Sperre allein
    aufrufen. Ersetzte Dateien: alle gesicherten Originale zurück (`restore_all`, braucht keine Angaben); Fehlerfälle
    von record_fixtures.py (`"scenario"` in der Markierung): alle Einstellungen auf den Normalzustand, CLI-Wartung aus.
    Gibt zurück, ob etwas zu tun war."""
    marker = read_marker()
    if marker is None:
        return False
    _moodle_sh(env, "php", str(HERE / "php" / "replace_file.php"), "ORDO_ACTION=restore_all")
    if "scenario" in marker or not marker:  # kaputte Markierung: vorsichtshalber auch die Einstellungen
        _moodle_sh(env, "cli", "maintenance.php", "--disable")
        for name, value in DEFAULT_SETTINGS:
            _moodle_sh(env, "php", str(HERE / "php" / "setting.php"), f"ORDO_SETTING={name}", f"ORDO_VALUE={value}")
    clear_marker()
    return True


def main(argv: list[str]) -> int:
    """`python3 -I moodlelock.py run -- <befehl …>`: Befehl unter der Sperre allein ausführen (für moodle.sh
    testdata/reset/setup/down, damit parallele Testläufe nie halbe Testdaten sehen); heilt vorher eine Markierung."""
    if len(argv) < 3 or argv[0] != "run" or argv[1] != "--":
        print("Aufruf: python3 -I moodlelock.py run -- <befehl …>", file=sys.stderr)
        return 2
    try:
        with Lock(exclusive=True, wait=300):
            heal()
            return subprocess.run(argv[2:]).returncode
    except TimeoutError as e:
        print(str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
