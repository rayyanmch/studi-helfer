"""Tests gegen das laufende Test-Moodle (nur mit MOODLE_TEST_URL; gesetzt, aber nicht erreichbar → Fehler).

Prüft, dass Test-Moodle, Testdaten (Manifest) und eingecheckte Fixtures zusammenpassen. Die Skripte laufen als
eigene Prozesse (nur localhost, Dummy-Zugänge aus moodle.sh).
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import subprocess
import sys
import unittest
from pathlib import Path

DEV = Path(__file__).resolve().parents[1] / "dev" / "moodle"


MANIFEST = tests.DEV_DIR / "testdata" / "manifest.json"


def run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    # Unterprozess mit dem Schutz des Gerüsts (Datenordner, Zuhause, toter Proxy, leerer Schlüsselbund)
    # DOCKER_CONFIG: record_fixtures schaltet für Fehlerfälle Einstellungen über moodle.sh um (Docker); nur die
    # Docker-Konfiguration kommt aus dem echten Zuhause, HOME bleibt der Temp-Ordner
    env = tests.subprocess_env() | {"ORDO_MOODLE_MANIFEST": str(MANIFEST), "DOCKER_CONFIG": str(tests.REAL_HOME / ".docker")}
    return subprocess.run([sys.executable, "-I", str(DEV / script), *args], capture_output=True, text=True, timeout=600,
                          env=env)


class TestMoodleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.url = tests.moodle_url(self)

    def test_manifest_passt_zum_test_moodle(self) -> None:
        manifest = json.loads(MANIFEST.read_text())
        self.assertEqual(manifest["wwwroot"].rstrip("/"), self.url, "Manifest stammt von einem anderen Test-Moodle")
        r = run("check_manifest.py")
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("0 Fehler", r.stdout)

    def test_fixtures_haben_dieselbe_form(self) -> None:
        """Neu aufgenommene Antworten haben dieselben Schlüssel/Typen/Anzahlen wie die eingecheckten Fixtures."""
        r = run("record_fixtures.py", "--check")
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
