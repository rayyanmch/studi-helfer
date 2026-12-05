"""Prüft die eingecheckten Moodle-Fixtures ohne Netz: keine Geheimnisse, passend zum Manifest, Pfad-Regel stimmt.

Die Fixtures entstehen nur über services/ilias-sync/dev/moodle/record_fixtures.py (gegen das Test-Moodle).
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "moodle"
SECRET_KEYS = {"token", "privatetoken", "userprivateaccesskey", "wstoken", "password", "sesskey"}

def _load_script(name: str):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(name, ROOT / "dev" / "moodle" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


check_manifest = _load_script("check_manifest")
record_fixtures = _load_script("record_fixtures")


def load(name: str) -> Any:
    return json.loads((FIX / f"{name}.json").read_text())


def walk(v: Any, path: str = ""):  # type: ignore[no-untyped-def]
    if isinstance(v, dict):
        for k, x in v.items():
            yield from walk(x, f"{path}.{k}")
            yield path, k, x
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from walk(x, f"{path}[{i}]")


class FixturesTest(unittest.TestCase):
    def test_vorhanden(self) -> None:
        names = {p.stem for p in FIX.glob("*.json")}
        for need in ("manifest", "CHECKSUMS", "public_config", "token_ok", "site_info", "assignments", "quizzes",
                     "timeline", "error_invalid_token", "error_file_without_token"):
            self.assertIn(need, names)

    def test_unveraendert_seit_aufnahme(self) -> None:
        """Fixtures entstehen nur über record_fixtures.py, das CHECKSUMS.json schreibt; Änderungen von Hand fallen auf."""
        sums = json.loads((FIX / "CHECKSUMS.json").read_text())
        files = {p.name for p in FIX.glob("*.json")} - {"CHECKSUMS.json"}
        self.assertEqual(set(sums), files)
        for name, digest in sums.items():
            with self.subTest(f=name):
                self.assertEqual(hashlib.sha256((FIX / name).read_bytes()).hexdigest(), digest)

    def test_keine_geheimnisse(self) -> None:
        base = load("manifest")["wwwroot"].rstrip("/")
        for f in FIX.glob("*.json"):
            if f.name == "CHECKSUMS.json":
                continue  # nur Prüfsummen (SHA-256), von test_unveraendert_seit_aufnahme abgedeckt
            text = f.read_text()
            with self.subTest(f=f.name):
                for _, key, value in walk(json.loads(text)):
                    if key in SECRET_KEYS and value is not None:
                        self.assertEqual(value, "<redacted>", f"{key} in {f.name}")
                for m in re.finditer(r"(token|sesskey|privatekey|MoodleSession[A-Za-z0-9]*)=([^\"&\s#]*)", text):
                    self.assertEqual(m.group(2), "<redacted>", f"{m.group(1)} in {f.name}")
                self.assertNotRegex(text, r"\b[0-9a-f]{32,}\b", "langer Hex-Wert (Token?)")
                self.assertNotIn("Studi-Helfer ILIAS", text)
                self.assertNotIn("ordo-test-PW-1", text)  # Dummy-Passwort steht nur in moodle.sh
                for url in re.findall(r"https?://[^\s\"]+", text):
                    self.assertTrue(record_fixtures.url_ok(url, base), f"fremde Adresse {url[:60]}")

    def test_fehler_kommen_mit_http_200(self) -> None:
        """Moodle antwortet auf Fehler mit Status 200 und JSON – der Abruf muss den Inhalt prüfen (README)."""
        for name, code in (("error_invalid_token", "invalidtoken"), ("error_file_without_token", "missingparam"),
                           ("token_wrong_password", "invalidlogin")):
            fx = load(name)
            with self.subTest(name=name):
                self.assertEqual(fx["status"], 200)
                self.assertEqual(fx["response"]["errorcode"], code)
                self.assertIsNone(fx["response"].get("debuginfo"))  # Test-Moodle ohne Debug, wie an Unis

    def test_pfade_aus_fixtures_wie_manifest(self) -> None:
        """Die Pfad-Regel (Python-Umsetzung aus check_manifest.py) ergibt aus den Fixtures genau die Manifest-Pfade."""
        manifest = load("manifest")
        assigns = {int(a["cmid"]): a for c in load("assignments")["response"]["courses"] for a in c["assignments"]}
        for mc in manifest["courses"]:
            entries = []
            sections = load(f"contents_{mc['key']}")["response"]
            loc = {}
            for sec in sections:
                for mod in sec.get("modules", []):
                    loc[int(mod["id"])] = (sec, mod)
                    if mod["modname"] in check_manifest.FILE_MODS:
                        for f in mod.get("contents") or []:
                            if f.get("type") == "file":
                                entries.append({"sectionName": sec["name"], "module": mod["name"], "modname": mod["modname"],
                                                "cmid": mod["id"], "filepath": f["filepath"], "filename": f["filename"]})
            for cmid, a in assigns.items():
                if cmid in loc:
                    sec, mod = loc[cmid]
                    for f in a.get("introattachments") or []:
                        entries.append({"sectionName": sec["name"], "module": mod["name"], "modname": "assign",
                                        "cmid": cmid, "filepath": f["filepath"], "filename": f["filename"]})
            got = check_manifest.assign_paths(entries)
            want = {(f["cmid"], f["filepath"], f["filename"]): f["path"] for f in mc["files"]}
            with self.subTest(course=mc["key"]):
                self.assertEqual(got, want)

    def test_fristen_aus_fixtures_wie_manifest(self) -> None:
        manifest = load("manifest")
        assigns = {int(a["cmid"]): a for c in load("assignments")["response"]["courses"] for a in c["assignments"]}
        quizzes = {int(q["coursemodule"]): q for q in load("quizzes")["response"]["quizzes"]}
        for mc in manifest["courses"]:
            for d in mc.get("deadlines", []):
                with self.subTest(deadline=d["name"]):
                    if not d["visible"]:
                        self.assertNotIn(d["cmid"], assigns if d["modname"] == "assign" else quizzes)
                        continue
                    if d["modname"] == "assign":
                        a = assigns[d["cmid"]]
                        last = load(f"submission_status_{mc['key']}_{record_fixtures.slug(a['name'])}")["response"].get("lastattempt") or {}
                        due = int(last.get("extensionduedate") or 0) or int(a["duedate"])
                        done = any((last.get(k) or {}).get("status") == "submitted" for k in ("submission", "teamsubmission"))
                        if not due:
                            self.assertEqual(d["expected"], "none")
                            continue
                        date, time = check_manifest.due_fields(due)
                        got = {"date": date, "time": time, "kind": "abgabe", "done": done}
                    else:
                        q = quizzes[d["cmid"]]
                        date, time = check_manifest.due_fields(int(q["timeclose"]))
                        got = {"date": date, "time": time, "done": False,
                               "kind": "klausur" if check_manifest.EXAM.search(q["name"]) else "abgabe"}
                    self.assertEqual(got, d["expected"])


if __name__ == "__main__":
    unittest.main()
