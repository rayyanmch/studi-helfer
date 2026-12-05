"""Regeln einzeln (ohne Netz): Erledigt/Fälligkeit, Pfad-Regel, Sicherheitsprüfung der Pfade, erlaubte Adressen und
Ersetzen von Geheimnissen in Fixtures. Die Eingaben sind ausgedachte Daten für reine Funktionen (keine
Moodle-Antworten; die stehen nur in den aufgenommenen Fixtures)."""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(name, ROOT / "dev" / "moodle" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cm = _load_script("check_manifest")
rf = _load_script("record_fixtures")


class DeadlineRulesTest(unittest.TestCase):
    def test_erledigt(self) -> None:
        self.assertTrue(cm.submission_done({"submission": {"status": "submitted"}}))
        # Gruppenabgabe: eigener Eintrag fehlt oder ist „new“, die Gruppe hat abgegeben → erledigt
        self.assertTrue(cm.submission_done({"teamsubmission": {"status": "submitted"}}))
        self.assertTrue(cm.submission_done({"submission": {"status": "new"}, "teamsubmission": {"status": "submitted"}}))
        self.assertFalse(cm.submission_done({"submission": {"status": "draft"}}))
        self.assertFalse(cm.submission_done({"submission": {"status": "new"}, "teamsubmission": {"status": "draft"}}))
        self.assertFalse(cm.submission_done({}))

    def test_faelligkeit(self) -> None:
        self.assertEqual(cm.effective_due(1000, {"extensionduedate": 2000}), 2000)  # Verlängerung gewinnt
        self.assertEqual(cm.effective_due(1000, {"extensionduedate": 0}), 1000)
        self.assertEqual(cm.effective_due(1000, {}), 1000)
        self.assertEqual(cm.effective_due(0, {}), 0)  # keine Frist

    def test_mitternacht_und_zeit(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        berlin = ZoneInfo("Europe/Berlin")
        ts = lambda *a: int(datetime(*a, tzinfo=berlin).timestamp())  # noqa: E731
        self.assertEqual(cm.due_fields(ts(2027, 3, 1, 0, 0)), ("2027-02-28", "by midnight"))  # Monatserster
        self.assertEqual(cm.due_fields(ts(2027, 3, 28, 12, 0)), ("2027-03-28", "by 12:00"))  # Tag der Zeitumstellung
        self.assertEqual(cm.due_fields(ts(2026, 12, 7, 10, 0)), ("2026-12-07", "by 10:00"))


class PathRuleTest(unittest.TestCase):
    def test_leerzeichen_aller_art(self) -> None:
        self.assertEqual(cm.safe("Woche 1 Teil　A", True, False), "Woche 1 Teil A")

    def test_datei_und_ordner_gleichen_namens(self) -> None:
        """Datei „Material“ (ohne Endung) und Verzeichnis „Material“ im selben Abschnitt, beide Reihenfolgen."""
        for file_cmid, folder_cmid in ((1, 2), (2, 1)):
            entries = [
                {"sectionName": "Woche 1", "module": "Skript", "modname": "resource", "cmid": file_cmid,
                 "filepath": "/", "filename": "Material"},
                {"sectionName": "Woche 1", "module": "Material", "modname": "folder", "cmid": folder_cmid,
                 "filepath": "/", "filename": "a.pdf"},
            ]
            with self.subTest(file_first=file_cmid < folder_cmid):
                paths = cm.assign_paths(entries)
                file_path = paths[(file_cmid, "/", "Material")]
                folder_file = paths[(folder_cmid, "/", "a.pdf")]
                folder_dir = folder_file.rsplit("/", 1)[0]
                self.assertNotEqual(file_path.casefold(), folder_dir.casefold())  # Datei ≠ Ordner
                for p in paths.values():
                    self.assertEqual(cm.path_problems(p), [])

    def test_unsichere_pfade_werden_erkannt(self) -> None:
        for bad in (".", "..", "a/../b", "a/./b", "/abs", "a//b", " a", "a.", "a\x01b", "a‮b", "a\\b", "a:b",
                    "x" * 121, "Übung"):  # das letzte ist NFD
            with self.subTest(path=bad):
                self.assertTrue(cm.path_problems(bad), bad)
        self.assertEqual(cm.path_problems("Woche 1 - Einführung/VL01.pdf"), [])


class FixtureSafetyTest(unittest.TestCase):
    BASE = "http://localhost:8360"

    def test_erlaubte_adressen(self) -> None:
        ok = (self.BASE, self.BASE + "/webservice/pluginfile.php/1/x.pdf", "https://download.moodle.org/mobile",
              "https://www.example.org/skript.pdf", "https://example.com/")
        bad = (self.BASE + "0/x", "http://localhost:83600/x", "https://evil.example/x", "https://example.org.evil.com/",
               "https://evil-example.org/", "https://moodle.example-uni.de/x")
        for url in ok:
            with self.subTest(url=url):
                self.assertTrue(rf.url_ok(url, self.BASE))
        for url in bad:
            with self.subTest(url=url):
                self.assertFalse(rf.url_ok(url, self.BASE))

    def test_geheimnisse_ersetzen(self) -> None:
        secret = "geheimes-token-123"
        text = (f'{{"a": "{secret}", "u": "http://localhost:8360/x?sesskey=Abc123&id=1", '
                '"c": "MoodleSessionXyz=s3cr3t; path=/", "t": "file.php?token=deadbeef", "p": "x?privatekey=k"}')
        out = rf.redact(text, {secret})
        self.assertFalse(rf.leftover(out, {secret}))
        for gone in (secret, "Abc123", "s3cr3t", "deadbeef", "privatekey=k"):
            self.assertNotIn(gone, out)
        self.assertIn("id=1", out)  # anderes bleibt

    def test_reste_werden_erkannt(self) -> None:
        self.assertTrue(rf.leftover("x sesskey=Abc", set()))
        self.assertTrue(rf.leftover("x " + "0123456789abcdef" * 2, set()))  # unbekannter langer Hex-Wert
        self.assertTrue(rf.leftover("bekannt", {"bekannt"}))
        self.assertFalse(rf.leftover("sesskey=<redacted> token=<redacted>", set()))


if __name__ == "__main__":
    unittest.main()
