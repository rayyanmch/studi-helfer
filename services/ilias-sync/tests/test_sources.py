"""Schalter und Quellen (studi_sync/sources.py und desktop/lib/sources.js, docs/moodle/README.md „Schalter und Quellen“).

Regeln einzeln, Abgleich mit den vorhandenen Regeln (moodle/client.py normalize_url, moodle/run.py moodle_id), dann
beide Fassungen gegeneinander (Node), dann rückwärtskompatibel mit Rayyans echter config.json aus der Momentaufnahme
(nur gelesen).
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import os
import shutil
import subprocess
import unicodedata
import unittest
from pathlib import Path
from typing import Any

from studi_sync import sources
from studi_sync.common import AppError

REPO = Path(__file__).resolve().parents[3]
SOURCES_JS = REPO / "desktop" / "lib" / "sources.js"
SNAPSHOT_CONFIG = tests.DEV_DIR / "data-snapshot" / "config.json"

ILIAS_A = {"id": "crs-101", "kind": "crs", "refId": "101", "title": "Kurs A", "folder": "Kurs A", "selected": True}
ILIAS_B = {"id": "grp-202", "kind": "grp", "refId": "202", "title": "Gruppe", "folder": "Gruppe", "selected": False}
MOODLE_A = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "Analysis", "folder": "Analysis",
            "selected": True}
MOODLE_B = {"id": "mdl-90", "source": "moodle", "kind": "crs", "refId": "90", "title": "Statistik", "selected": False}
ACCOUNT = {"enabled": True, "url": "https://moodle.example.org", "username": "student1", "login": "password"}

GOOD_URLS = ["https://moodle.example.org", "https://moodle.example.org/lms", "https://moodle.example.org:8443",
             "https://moodle.example.org/a-b/c_d.e~f%20g+h", "https://xn--mdle-0ra.example.org",
             "https://" + ".".join(["a" * 63] * 3) + "." + "b" * 61,  # genau 253 Zeichen Host
             "https://10.0.0.5:8443", "http://localhost:8360", "http://127.0.0.1", "http://[::1]:8360/moodle",
             "https://moodle.example.org/my-lms", "https://a.b-c.d"]
BAD_URLS = ["http://moodle.example.org", "https://moodle.example.org/?a=1", "https://moodle.example.org#x",
            "https://user:pw@moodle.example.org", "https://moodle.example.org/a@b", "https://moodle.example.org/a;b",
            "https://moodle.example.org/x:y", "https://moodle.example.org/(x)", "https://moodle..example.org",
            "https://a.-b.example.org", "https://" + "a" * 64 + ".example.org", "https://moodle.example.org:99999",
            "https://moodle.example.org:443", "http://localhost:80", "https://Moodle.Example.org",
            "https://moodle.example.org/", "https://moodle.example.org/login/index.php", "https://moodle.example.org/my",
            "https://moodle.example.org/lms/index.php", "https://moodle.example.org//x", "ftp://moodle.example.org",
            "https://möodle.example.org", "https://-x.example.org", "https://moodle.example.org/ a",
            "http://localhost.evil.org", "ftp://x/https://moodle.example.org", "https://", "moodle.example.org",
            " https://moodle.example.org", "https://moodle.example.org\n", "https://moodle.example.org:0",
            "https://" + ".".join(["a" * 63] * 4) + ".org",  # Host länger als 253 (client.py lehnt ab)
            "https://[2001:db8::1]", "https://[:]", "https://[1:2]", "https://[::::]", "https://[::ffff:1.2.3.4]",
            5, None]
BAD_TEXT = ["", " student1", "student1 ", "stu dent", "stu\tdent", "stu\x7fdent", "stu\x85dent", "stu dent",
            "stu‮dent", " student", "stu​dent", "\ud800", None, 7]


class RulesTest(unittest.TestCase):
    def test_schalter_standardmaessig_aus(self) -> None:
        for cfg in ({}, {"courses": [MOODLE_A]}, {"moodle": {}}, {"moodle": {"enabled": "true"}},
                    {"moodle": {"enabled": 1}}, {"moodle": None}, {"moodle": ["enabled"]}, [], None):
            with self.subTest(cfg=cfg):
                self.assertFalse(sources.moodle_switch(cfg, {}))
        self.assertTrue(sources.moodle_switch({"moodle": {"enabled": True}}, {}))

    def test_umgebung_gewinnt(self) -> None:
        on, off = {"moodle": {"enabled": True}}, {"moodle": {"enabled": False}}
        self.assertTrue(sources.moodle_switch(off, {"ORDO_MOODLE": "1"}))
        self.assertTrue(sources.moodle_switch({}, {"ORDO_MOODLE": "1"}))
        self.assertFalse(sources.moodle_switch(on, {"ORDO_MOODLE": "0"}))
        for other in ("", "true", "yes", " 1", "2"):  # nur genau „1“/„0“ zählen, sonst gilt die Konfiguration
            with self.subTest(value=other):
                self.assertTrue(sources.moodle_switch(on, {"ORDO_MOODLE": other}))
                self.assertFalse(sources.moodle_switch(off, {"ORDO_MOODLE": other}))

    def test_quelle_aus_der_id(self) -> None:
        cases = [(ILIAS_A, "ilias"), (ILIAS_B, "ilias"), (MOODLE_A, "moodle"),
                 ({"id": "mdl-86", "refId": "86"}, "moodle"),  # ohne source: aus der Id
                 ({"id": "crs-1", "refId": "1", "source": "ilias"}, "ilias"),
                 ({"id": "crs-1", "refId": "1", "source": None}, "ilias"),
                 ({"id": "crs-1", "refId": "1", "source": "moodle"}, None),  # widersprüchlich: ungültig, nie raten
                 ({"id": "mdl-1", "refId": "1", "source": "ilias"}, None),
                 ({"id": "mdl-1", "refId": "1", "source": "MOODLE"}, None),
                 ({"id": "mdl-1", "refId": "1", "source": ""}, None), ({"id": "mdl-1", "refId": "1", "source": False}, None),
                 ({"id": "mdl-1", "refId": "1", "source": 0}, None),
                 ({"id": "mdl-86"}, None), ({"id": "mdl-86", "refId": 86}, None),  # refId fehlt / nicht als Text
                 ({"id": "mdl-5", "refId": "6"}, None), ({"id": "crs-5", "refId": "6"}, None),  # passt nicht
                 ({"id": "mdl-086", "refId": "086"}, None), ({"id": "mdl-0", "refId": "0"}, None),  # wie moodle_id
                 ({"id": "mdl-" + "9" * 19, "refId": "9" * 19}, None),
                 ({"id": "mdl-", "refId": ""}, None), ({"id": "mdl-1a", "refId": "1a"}, None),
                 ({"id": "mdl-١", "refId": "١"}, None),  # arabische Ziffer
                 ({"id": "xcrs-1", "refId": "1"}, None), ({"id": "crs-1\n", "refId": "1"}, None),
                 ({"id": "lm-5", "refId": "5"}, None), ({"id": 86, "refId": "86"}, None), ({}, None), ("crs-1", None),
                 (None, None)]
        for course, want in cases:
            with self.subTest(course=course):
                self.assertEqual(sources.course_source(course), want)

    def test_moodle_id_nimmt_jeden_gueltigen_eintrag(self) -> None:
        """Jeder Eintrag, den sources als Moodle-Kurs anerkennt, geht durch moodle/run.py moodle_id (nie „broken“)."""
        from studi_sync.moodle.run import moodle_id

        for n in ("1", "86", "9" * 18):
            course = {"id": f"mdl-{n}", "refId": n}
            self.assertEqual(sources.course_source(course), "moodle")
            self.assertEqual(moodle_id(course), int(n))

    def test_kurse_einer_quelle(self) -> None:
        cfg = {"courses": [ILIAS_A, MOODLE_A, ILIAS_B, MOODLE_B, {"id": "kaputt", "selected": True}, "x"],
               "moodle": {"enabled": True}}
        self.assertEqual(sources.courses_of(cfg, "ilias", {}), [ILIAS_A])
        self.assertEqual(sources.courses_of(cfg, "moodle", {}), [MOODLE_A])
        self.assertEqual(sources.courses_of(cfg, "ilias", {}, selected_only=False), [ILIAS_A, ILIAS_B])
        self.assertEqual(sources.courses_of(cfg, "moodle", {"ORDO_MOODLE": "0"}), [])  # Schalter aus: keine
        self.assertEqual(sources.courses_of({**cfg, "moodle": {}}, "moodle", {}), [])
        self.assertEqual(sources.courses_of({"courses": "x"}, "ilias", {}), [])
        self.assertEqual(sources.courses_of({"courses": [{**ILIAS_A, "selected": 1}]}, "ilias", {}), [])  # nur true
        with self.assertRaises(ValueError):
            sources.courses_of(cfg, "stud.ip", {})

    def test_speichern_laesst_die_andere_quelle_stehen(self) -> None:
        old = [MOODLE_A, ILIAS_A, {"id": "kaputt"}, MOODLE_B, "x", None, {"id": "mdl-007", "refId": "007"}]
        # ILIAS speichern: die gültigen Moodle-Kurse bleiben (saveSetup stellt die neuen ILIAS-Kurse davor)
        self.assertEqual(sources.kept_on_save(old, "ilias"), [MOODLE_A, MOODLE_B])
        # Moodle speichern: alles, was sich nicht als Moodle-Kurs ausgibt, bleibt – ILIAS so locker wie im Abruf
        self.assertEqual(sources.kept_on_save(old, "moodle"), [ILIAS_A, {"id": "kaputt"}])
        lenient = {"id": "crs-007", "refId": "007", "selected": True}  # für course_source ungültig, PFERD nimmt ihn
        self.assertEqual(sources.kept_on_save([lenient, {**ILIAS_A, "source": "moodle"}], "moodle"), [lenient])
        # heute (nur ILIAS): nichts bleibt, saveSetup schreibt genau seine Liste
        self.assertEqual(sources.kept_on_save([ILIAS_A, ILIAS_B, {"id": "x"}], "ilias"), [])
        self.assertEqual(sources.kept_on_save(None, "moodle"), [])
        self.assertEqual(sources.kept_on_save({"courses": [ILIAS_A]}, "ilias"), [])
        with self.assertRaises(ValueError):
            sources.kept_on_save([], "stud.ip")
        for course, claims in ((MOODLE_A, True), ({"id": "mdl-x"}, True), ({"id": "crs-1", "source": "moodle"}, True),
                               (ILIAS_A, False), ({"id": "MDL-1"}, False), ({"source": "Moodle"}, False), ("mdl-1", False),
                               (None, False), ([], False)):
            with self.subTest(course=course):
                self.assertIs(sources.claims_moodle(course), claims)

    def test_ordner_ueber_quellen(self) -> None:
        """Ordner der anderen Quelle (Vergleichsform wie APFS: ohne Groß/klein, NFC = NFD) meidet saveSetup."""
        nfd = {**MOODLE_B, "folder": "Übung"}  # „Übung“ zerlegt
        courses = [ILIAS_A, MOODLE_A, nfd, {"id": "kaputt", "folder": "X"}, {**ILIAS_B, "folder": ""}]
        self.assertEqual(sources.folders_in_use(courses, "ilias"), ["analysis", "übung"])
        # beim Speichern von Moodle zählen alle bleibenden Einträge, auch lockere/kaputte (Prüfer R28)
        self.assertEqual(sources.folders_in_use(courses, "moodle"), ["kurs a", "x"])
        lenient = {"id": "crs-007", "refId": "007", "folder": "Mathe I/Lecture", "selected": True}
        self.assertEqual(sources.folders_in_use([lenient, MOODLE_A], "moodle"), ["mathe i/lecture"])
        self.assertEqual(sources.folders_in_use([lenient, MOODLE_A], "ilias"), ["analysis"])
        self.assertEqual(sources.folder_key("ÜBUNG"), sources.folder_key("übung"))
        for a, b in (("Straße", "STRASSE"), ("ας", "ασ"), ("ſtat", "Stat"), ("U\u0308bung", "ÜBUNG"), ("ǅ", "ǆ")):
            with self.subTest(a=a, b=b):  # auf APFS jeweils derselbe Ordner (Skeptiker R24)
                self.assertEqual(sources.folder_key(a), sources.folder_key(b))
        self.assertNotEqual(sources.folder_key("Kurs A"), sources.folder_key("Kurs B"))
        self.assertEqual(sources.folders_in_use(None, "ilias"), [])
        # auf, in oder über einem fremden Ordner (nie zwei Kurse in einem Baum), Nachbarn mit gleichem Anfang nicht
        keys = sources.folders_in_use([{**MOODLE_A, "folder": "Mathe I/Lecture"}], "ilias")
        for name, clash in (("Mathe I/Lecture", True), ("MATHE I/LECTURE", True), ("Mathe I", True),
                            ("Mathe I/Lecture/Alt", True), ("Mathe I (5)", False), ("Mathe", False),
                            ("Mathe I/Lectures", False), ("Mathe I/Exercises", False)):
            with self.subTest(name=name):
                self.assertIs(sources.folder_clash(name, keys), clash)
        self.assertFalse(sources.folder_clash("Mathe I", []))

    def test_titel_saeubern(self) -> None:
        for raw, clean in (("Kurs\x00A", "Kurs A"), ("Kurs\u202eA", "KursA"), ("  Kurs\n\tA  ", "Kurs A"),
                           ("Kurs\u200bA", "KursA"), ("Kurs A", "Kurs A"), ("Kurs\u00a0A", "Kurs\u00a0A"),
                           ("\x85", ""), ("", "")):
            with self.subTest(raw=raw):
                self.assertEqual(sources.clean_title(raw), clean)

    def test_moodle_konto(self) -> None:
        self.assertEqual(sources.moodle_account({"moodle": ACCOUNT}),
                         {"url": "https://moodle.example.org", "username": "student1", "login": "password"})
        for url in GOOD_URLS:
            with self.subTest(url=url):
                self.assertIsNotNone(sources.moodle_account({"moodle": {**ACCOUNT, "url": url}}))
        for url in BAD_URLS:
            with self.subTest(url=url):
                self.assertIsNone(sources.moodle_account({"moodle": {**ACCOUNT, "url": url}}))
        for username in BAD_TEXT:
            with self.subTest(username=username):
                self.assertIsNone(sources.moodle_account({"moodle": {**ACCOUNT, "username": username}}))
        for login in ("token", "", None, "SSO"):
            with self.subTest(login=login):
                self.assertIsNone(sources.moodle_account({"moodle": {**ACCOUNT, "login": login}}))
        for key in ("token", "privatetoken", "password", "wstoken"):  # Geheimnisse gehören in den Schlüsselbund
            with self.subTest(key=key):
                self.assertIsNone(sources.moodle_account({"moodle": {**ACCOUNT, key: ""}}))
        # unabhängig vom Schalter: das Konto bleibt gültig, der Schalter entscheidet über die Nutzung
        self.assertEqual(sources.moodle_account({"moodle": {**ACCOUNT, "login": "sso", "enabled": False}})["login"], "sso")
        self.assertIsNone(sources.moodle_account({}))
        self.assertIsNone(sources.moodle_account({"moodle": "https://moodle.example.org"}))

    def test_adresse_wie_normalize_url(self) -> None:
        """Was sources gelten lässt, gibt normalize_url (moodle/client.py) unverändert zurück; was normalize_url aus
        typischen Eingaben macht, lässt sources gelten. So landet nie eine Adresse in config.json, mit der der Client
        anders umgeht."""
        from studi_sync.moodle.client import normalize_url

        for url in GOOD_URLS + [u for u in BAD_URLS if isinstance(u, str)]:
            if sources.moodle_url_ok(url):
                with self.subTest(url=url):
                    self.assertEqual(normalize_url(url), url)
        for typed in ("moodle.example.org", "https://Moodle.Example.org/", "moodle.example.org/my/",
                      "https://moodle.example.org/login/index.php?x=1", "https://moodle.example.org:443/lms/",
                      "http://localhost:8360/", "http://127.0.0.1:80/moodle/index.php"):
            with self.subTest(typed=typed):
                self.assertTrue(sources.moodle_url_ok(normalize_url(typed)), normalize_url(typed))
        for url in [u for u in BAD_URLS if isinstance(u, str)]:  # was normalize_url ablehnt, lehnt sources auch ab
            try:
                normalize_url(url)
            except AppError:
                with self.subTest(abgelehnt=url):
                    self.assertFalse(sources.moodle_url_ok(url))

    def test_ilias_konto(self) -> None:
        self.assertEqual(sources.ilias_account({"username": "mmuster1"}), "mmuster1")
        for value in BAD_TEXT:
            with self.subTest(value=value):
                self.assertIsNone(sources.ilias_account({"username": value}))
        for cfg in ({}, None, []):
            self.assertIsNone(sources.ilias_account(cfg))


def js_results(cases: list[dict[str, Any]]) -> list[Any]:
    script = """
const s = require(process.argv[1]);
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const fns = {moodleSwitch: s.moodleSwitch, courseSource: s.courseSource, coursesOf: s.coursesOf,
  keptOnSave: s.keptOnSave, claimsMoodle: s.claimsMoodle, foldersInUse: s.foldersInUse, folderClash: s.folderClash, cleanTitle: s.cleanTitle, folderKey: s.folderKey, moodleUrlOk: s.moodleUrlOk,
  moodleAccount: s.moodleAccount, iliasAccount: s.iliasAccount};
const out = cases.map(({fn, args}) => {
  try { return fns[fn](...args); } catch (e) { return {error: true}; }
});
process.stdout.write(JSON.stringify(out));
"""
    r = subprocess.run(["node", "-e", script, str(SOURCES_JS)], input=json.dumps(cases), capture_output=True,
                       text=True, timeout=60, check=True)
    return json.loads(r.stdout)


PY_FNS = {"moodleSwitch": sources.moodle_switch, "courseSource": sources.course_source, "coursesOf": sources.courses_of,
          "keptOnSave": sources.kept_on_save, "claimsMoodle": sources.claims_moodle, "foldersInUse": sources.folders_in_use,
          "folderClash": sources.folder_clash, "cleanTitle": sources.clean_title,
          "folderKey": sources.folder_key, "moodleUrlOk": sources.moodle_url_ok,
          "moodleAccount": sources.moodle_account, "iliasAccount": sources.ilias_account}


def py_result(fn: str, args: list[Any]) -> Any:
    try:
        return PY_FNS[fn](*args)
    except ValueError:
        return {"error": True}


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class ParityTest(unittest.TestCase):
    """Beide Fassungen rechnen gleich (viele Fälle in einem Node-Aufruf)."""

    def test_python_gleich_javascript(self) -> None:
        configs: list[Any] = [
            {}, None, [], "x", {"moodle": None}, {"moodle": {"enabled": True}}, {"moodle": {"enabled": False}},
            {"moodle": {"enabled": "true"}}, {"moodle": ACCOUNT}, {"moodle": {**ACCOUNT, "login": "sso"}},
            {"moodle": {**ACCOUNT, "token": None}}, {"moodle": {**ACCOUNT, "password": "x"}},
            {"courses": [ILIAS_A, MOODLE_A, ILIAS_B, MOODLE_B, {"id": "x"}, None, 5], "moodle": {"enabled": True},
             "username": "mmuster1"},
            {"courses": [ILIAS_A, {**MOODLE_A, "selected": "yes"}], "username": " x"},
            {"courses": "kaputt", "username": None},
        ]
        envs: list[dict[str, str]] = [{}, {"ORDO_MOODLE": "1"}, {"ORDO_MOODLE": "0"}, {"ORDO_MOODLE": "true"}]
        courses: list[Any] = [
            ILIAS_A, ILIAS_B, MOODLE_A, {"id": "mdl-1", "refId": "1", "source": None},
            {"id": "crs-1", "refId": "1", "source": "moodle"}, {"id": "mdl-1", "refId": "1", "source": ""},
            {"id": "mdl-1", "refId": "1", "source": False}, {"id": "mdl-1", "refId": "1", "source": 0},
            {"id": "mdl-86", "refId": 86}, {"id": "mdl-86", "refId": 86.0}, {"id": "mdl-86"}, {"id": "mdl-5", "refId": "6"},
            {"id": "mdl-086", "refId": "086"}, {"id": "mdl-0", "refId": "0"}, {"id": "mdl-١", "refId": "١"},
            {"id": "xcrs-1", "refId": "1"}, {"id": "crs-1x", "refId": "1"}, {"id": "crs-1\n", "refId": "1"},
            {"id": 5, "refId": "5"}, {}, [], None, "crs-1"]
        urls = GOOD_URLS + [u for u in BAD_URLS if isinstance(u, str)] + [
            "https://MOODLE.example.org", "https://moodle.example.org:65535", "https://moodle.example.org:65536",
            "http://[::1]:80", "https://moodle.example.org/%C3%BC", ""]
        usernames: list[Any] = ["student1", "ä😀", "mmuster1"] + BAD_TEXT
        folders = ["Kurs A", "KURS a", "Übung", "Übung", "STRASSE", "Straße", "İstanbul", "ΑΣ", "ǅ", "😀Ä", "a"]
        cases: list[dict[str, Any]] = []
        for cfg in configs:
            for env in envs:
                cases.append({"fn": "moodleSwitch", "args": [cfg, env]})
                for source in ("ilias", "moodle", "stud.ip"):
                    for selected_only in (True, False):
                        cases.append({"fn": "coursesOf", "args": [cfg, source, env, selected_only]})
            cases.append({"fn": "moodleAccount", "args": [cfg]})
            cases.append({"fn": "iliasAccount", "args": [cfg]})
        for course in courses:
            cases.append({"fn": "courseSource", "args": [course]})
        for url in urls:
            cases.append({"fn": "moodleUrlOk", "args": [url]})
            for username in usernames:
                cases.append({"fn": "moodleAccount", "args": [{"moodle": {"url": url, "username": username,
                                                                          "login": "password"}}]})
        for username in usernames:
            cases.append({"fn": "iliasAccount", "args": [{"username": username}]})
        for name in folders:
            cases.append({"fn": "folderKey", "args": [name]})
        with_folders = [{**c, "folder": f} for c, f in zip([ILIAS_A, MOODLE_A, MOODLE_B, ILIAS_B] * 3, folders)]
        for except_source in ("ilias", "moodle"):
            cases.append({"fn": "foldersInUse", "args": [with_folders, except_source]})
        for title in ["Kurs\x00A", "Kurs\u202eA\u2066B", "  a\n\r\tb  ", "\x7f\x9f", "ä😀\u00ad", "Kurs\u3000A", ""]:
            cases.append({"fn": "cleanTitle", "args": [title]})
        clash_keys = [[], ["mathe i"], ["mathe i/lecture", "straße"], ["kurs a (5)"]]
        for name in folders + ["Mathe I", "MATHE I/Lecture", "Mathe I/Lecture/Alt", "Mathe", "Mathe I (2)", "STRASSE/x",
                               "Kurs A (5)", "Mathe I/"]:
            for keys in clash_keys:
                cases.append({"fn": "folderClash", "args": [name, keys]})
        lists: list[Any] = [[], None, [ILIAS_A, MOODLE_A], [MOODLE_B, {"id": "x"}, ILIAS_B], [MOODLE_A, MOODLE_B],
                            courses, {"courses": [ILIAS_A]}]
        for old in lists:
            for source in ("ilias", "moodle", "stud.ip"):
                cases.append({"fn": "keptOnSave", "args": [old, source]})
        for course in courses + [{"id": "mdl-x"}, {"id": "MDL-1"}, {"source": "Moodle"}, {"id": None, "source": "moodle"}]:
            cases.append({"fn": "claimsMoodle", "args": [course]})
        got_js = js_results(cases)
        self.assertEqual(len(got_js), len(cases))
        diffs = [(c, py_result(c["fn"], c["args"]), j) for c, j in zip(cases, got_js) if py_result(c["fn"], c["args"]) != j]
        self.assertEqual(diffs, [], f"{len(diffs)} von {len(cases)} Fällen verschieden")
        self.assertEqual(len(cases), 1624)  # Zahl steht im README


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class TitleCategoriesTest(unittest.TestCase):
    def test_cc_und_cf_ueber_alle_zeichen_gleich(self) -> None:
        """clean_title hängt an den Unicode-Kategorien Cc/Cf; Python und Node müssen sie für jedes Zeichen gleich sehen."""
        script = """
const out = {Cc: [], Cf: []};
for (let cp = 0; cp <= 0x10FFFF; cp++) {
  if (cp >= 0xD800 && cp <= 0xDFFF) continue;
  const ch = String.fromCodePoint(cp);
  if (/^\\p{Cc}$/u.test(ch)) out.Cc.push(cp); else if (/^\\p{Cf}$/u.test(ch)) out.Cf.push(cp);
}
process.stdout.write(JSON.stringify(out));
"""
        r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=120, check=True)
        js = json.loads(r.stdout)
        py: dict[str, list[int]] = {"Cc": [], "Cf": []}
        for cp in range(0x110000):
            if 0xD800 <= cp <= 0xDFFF:
                continue
            cat = unicodedata.category(chr(cp))
            if cat in py:
                py[cat].append(cp)
        self.assertEqual(js, py)
        self.assertGreater(len(py["Cf"]), 100)


class BackwardsTest(unittest.TestCase):
    """Ohne neue Felder verhält sich alles wie heute: Rayyans echte Konfiguration (Momentaufnahme, nur gelesen)."""

    def setUp(self) -> None:
        if not SNAPSHOT_CONFIG.is_file():
            if tests.DEV_DIR.is_dir():  # Rechner des Loops: die Momentaufnahme muss da sein, sonst prüft dies nichts
                self.fail(f"Momentaufnahme fehlt: {SNAPSHOT_CONFIG}")
            self.skipTest(f"keine Momentaufnahme unter {SNAPSHOT_CONFIG}")
        self.cfg = json.loads(SNAPSHOT_CONFIG.read_text(encoding="utf-8"))

    def test_echte_konfiguration_ist_ilias_wie_heute(self) -> None:
        cfg, env = self.cfg, {}
        self.assertNotIn("moodle", cfg)
        self.assertFalse(sources.moodle_switch(cfg, env))
        self.assertIsNone(sources.moodle_account(cfg))
        self.assertIsNotNone(sources.ilias_account(cfg))
        courses = cfg["courses"]
        self.assertTrue(courses)
        self.assertEqual([sources.course_source(c) for c in courses], ["ilias"] * len(courses))  # jeder Kurs ILIAS
        # dieselbe Auswahl, die sync.py heute nimmt (`selected` wahr)
        self.assertEqual(sources.courses_of(cfg, "ilias", env), [c for c in courses if c.get("selected")])
        self.assertEqual(sources.courses_of(cfg, "moodle", {"ORDO_MOODLE": "1"}), [])
        # Speichern der ILIAS-Einrichtung mit derselben Liste ändert nichts (nichts bleibt zusätzlich stehen, kein
        # Eintrag gibt sich als Moodle-Kurs aus); keine Moodle-Ordner im Weg
        self.assertEqual(sources.kept_on_save(courses, "ilias"), [])
        self.assertEqual(sources.kept_on_save(courses, "moodle"), courses)
        self.assertEqual(sources.folders_in_use(courses, "ilias"), [])

    def test_testumgebung_ohne_ordo_moodle(self) -> None:
        """Das Testgerüst entfernt ORDO_MOODLE (sonst liefen Golden-Test und App-Tests mit Schalter an)."""
        self.assertNotIn("ORDO_MOODLE", os.environ)


if __name__ == "__main__":
    unittest.main()
