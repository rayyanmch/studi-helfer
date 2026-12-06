"""Datei-Abruf aus Moodle (studi_sync/moodle/files.py).

- Offline: Liste und Pfade aus den aufgenommenen Fixtures = Manifest; Abruf mit einer nachgebauten requests-Sitzung,
  die die Fixtures für die Schnittstelle und ausgedachte Bytes für die Dateien liefert (kleine Größen, damit die
  Tests schnell bleiben); Sicherheitsfälle.
- Live gegen das Test-Moodle: erster Lauf = Manifest auf der Platte, zweiter Lauf lädt nichts, lokal gelöschte
  Datei kommt wieder, Token nirgends im Log.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import contextlib
import copy
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unicodedata
import unittest
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from studi_sync.common import AppError
from studi_sync.moodle import files
from studi_sync.moodle.client import MoodleClient, MoodleSite, MoodleToken

FIX = Path(__file__).resolve().parent / "fixtures" / "moodle"
MANIFEST = json.loads((FIX / "manifest.json").read_text())
BASE = MANIFEST["wwwroot"].rstrip("/")
DUMMY_TOKEN = "abcdef0123456789abcdef0123456789"  # erkennbar ausgedacht, nur für Leck-Prüfungen


def fixture(name: str) -> Any:
    return json.loads((FIX / f"{name}.json").read_text())["response"]


def expected_paths(course: dict[str, Any]) -> dict[tuple[int, str, str], str]:
    """Erwartung aus dem Manifest (unabhängig vom Code)."""
    return {(f["cmid"], f["filepath"], f["filename"]): f["path"] for f in course["files"]}


class FixtureClient:
    """Nur `call`: liefert die Fixtures eines Kurses (für list_remote)."""

    def __init__(self, key: str):
        self.key = key

    def call(self, function: str, **params: Any) -> Any:
        if function == "core_course_get_contents":
            return fixture(f"contents_{self.key}")
        if function == "mod_assign_get_assignments":
            return fixture("assignments")
        raise AssertionError(function)


def tmpdir(test: unittest.TestCase) -> Path:
    d = Path(tempfile.mkdtemp(dir=tests.TEST_ROOT))
    test.addCleanup(shutil.rmtree, d, ignore_errors=True)
    return d


def walk(root: Path) -> dict[str, int]:
    """Alle sichtbaren Dateien unter root (wie listFiles in backend.js: ohne Namen mit Punkt vorn) → Größe."""
    out: dict[str, int] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if not name.startswith("."):
                p = Path(dirpath) / name
                out[p.relative_to(root).as_posix()] = p.stat().st_size
    return out


class ListAndPathsTest(unittest.TestCase):
    def test_pfade_aus_fixtures_gleich_manifest(self) -> None:
        for course in MANIFEST["courses"]:
            with self.subTest(course=course["key"]):
                remote, problems = files.list_remote(FixtureClient(course["key"]), course["id"])  # type: ignore[arg-type]
                self.assertEqual(problems, [])
                state = files.load_state(Path("/nicht/da.json"), course["id"])
                paths, path_problems = files.assign_paths(remote, state)
                self.assertEqual(path_problems, [])
                self.assertEqual(paths, expected_paths(course))  # nichts aus hiddenFiles, nichts doppelt
                sizes = {f.key: f.filesize for f in remote}
                for f in course["files"]:
                    self.assertEqual(sizes[(f["cmid"], f["filepath"], f["filename"])], f["size"])
                hidden = {h["filename"] for h in course.get("hiddenFiles", [])}
                self.assertFalse(hidden & {f.filename for f in remote})

    def remote(self, cmid: int, name: str, section: int = 1, section_name: str = "Woche 1", filepath: str = "/",
               modname: str = "resource", module: str = "Aktivität") -> files.RemoteFile:
        return files.RemoteFile(cmid, modname, section, section_name, module, filepath, name, 10, 1,
                                f"{BASE}/webservice/pluginfile.php/1/x/{name}")

    def test_gemerkte_pfade_bleiben(self) -> None:
        """Später kommt eine Datei dazu, die in der Reihenfolge vorn stünde (kleinere Id, nur Groß/Klein anders):
        die schon geladene behält ihren Namen, die neue bekommt einen Zusatz."""
        state = files.load_state(Path("/nicht/da.json"), 1)
        first, _ = files.assign_paths([self.remote(20, "notizen.pdf")], state)
        self.assertEqual(first[(20, "/", "notizen.pdf")], "Woche 1/notizen.pdf")
        both, _ = files.assign_paths([self.remote(10, "Notizen.pdf"), self.remote(20, "notizen.pdf")], state)
        self.assertEqual(both[(20, "/", "notizen.pdf")], "Woche 1/notizen.pdf")
        self.assertEqual(both[(10, "/", "Notizen.pdf")], "Woche 1/Notizen (10).pdf")
        # dagegen ohne Gedächtnis (leerer Ordner): die kleinere Id bekäme den Namen
        fresh, _ = files.assign_paths([self.remote(10, "Notizen.pdf"), self.remote(20, "notizen.pdf")],
                                      files.load_state(Path("/nicht/da.json"), 1))
        self.assertEqual(fresh[(10, "/", "Notizen.pdf")], "Woche 1/Notizen.pdf")

    def test_umbenannter_abschnitt_behaelt_ordner(self) -> None:
        state = files.load_state(Path("/nicht/da.json"), 1)
        files.assign_paths([self.remote(1, "a.pdf", section_name="12. Oktober - 18. Oktober")], state)
        paths, _ = files.assign_paths([self.remote(1, "a.pdf", section_name="October 12 - October 18"),
                                       self.remote(2, "b.pdf", section_name="October 12 - October 18")], state)
        self.assertEqual(paths[(2, "/", "b.pdf")], "12. Oktober - 18. Oktober/b.pdf")

    def test_entfernte_datei_bleibt_belegt(self) -> None:
        """Eine in Moodle gelöschte Datei liegt lokal weiter; eine neue gleichen Namens überschreibt sie nicht."""
        state = files.load_state(Path("/nicht/da.json"), 1)
        files.assign_paths([self.remote(5, "Blatt.pdf")], state)
        paths, _ = files.assign_paths([self.remote(6, "Blatt.pdf")], state)
        self.assertEqual(paths[(6, "/", "Blatt.pdf")], "Woche 1/Blatt (6).pdf")

    def test_umbenanntes_verzeichnis_behaelt_ordner(self) -> None:
        state = files.load_state(Path("/nicht/da.json"), 1)
        files.assign_paths([self.remote(3, "Blatt1.pdf", modname="folder", module="Übungsblätter")], state)
        paths, _ = files.assign_paths([self.remote(3, "Blatt1.pdf", modname="folder", module="Exercise sheets"),
                                       self.remote(3, "Blatt2.pdf", modname="folder", module="Exercise sheets")], state)
        self.assertEqual(paths[(3, "/", "Blatt2.pdf")], "Woche 1/Übungsblätter/Blatt2.pdf")
        d = tmpdir(self)
        files.save_state(d / "s.json", state)  # auch über das Speichern hinweg
        again = files.load_state(d / "s.json", 1)
        paths, _ = files.assign_paths([self.remote(3, "Blatt3.pdf", modname="folder", module="Sheets")], again)
        self.assertEqual(paths[(3, "/", "Blatt3.pdf")], "Woche 1/Übungsblätter/Blatt3.pdf")

    def test_kaputter_name_vom_server(self) -> None:
        """Ein Dateiname mit einzelnem Ersatzzeichen (Moodle liefert so etwas nicht) lässt nur diese Datei aus."""
        res = copy.deepcopy(fixture("contents_ads"))
        res[0]["modules"][0]["contents"][0]["filename"] = "Orga\ud800.pdf"

        class C(FixtureClient):
            def call(self, function: str, **params: Any) -> Any:
                return res if function == "core_course_get_contents" else super().call(function, **params)

        remote, _ = files.list_remote(C("ads"), course("ads")["id"])  # type: ignore[arg-type]
        state = files.load_state(Path("/nicht/da.json"), 1)
        paths, problems = files.assign_paths(remote, state)
        self.assertEqual(problems, [])
        self.assertEqual(len(paths), len(course("ads")["files"]) - 1)

    def test_aufgabe_ohne_abschnitt(self) -> None:
        state = files.load_state(Path("/nicht/da.json"), 1)
        paths, _ = files.assign_paths([files.RemoteFile(7, "assign", None, "", "Blatt 7: Graphen", "/", "b7.pdf", 1, 1,
                                                        f"{BASE}/webservice/pluginfile.php/1/b7.pdf")], state)
        self.assertEqual(paths[(7, "/", "b7.pdf")], "Blatt 7 - Graphen/b7.pdf")

    def test_regel(self) -> None:
        cases = [
            (("Märkte &amp; Preise", True, False), "Märkte & Preise"),
            (("../../Ausbruch", True, False), "- .. - Ausbruch"),
            (("Blatt\u202efdp.command", False, True), "Blattfdp.command"),
            (("e\u200b\u0301", False, False), "é"),  # nach dem Entfernen wieder NFC
            (("   ", False, False), "Untitled"),
            (("x" * 200 + ".pdf", False, True), "x" * 116 + ".pdf"),
            (("a\u2028b\u00a0 c", False, False), "a b c"),
            (("Blatt\ud800.pdf", False, True), "Blatt.pdf"),  # einzelnes Ersatzzeichen (nur ein fremder Server)
        ]
        for (text, is_html, is_file), want in cases:
            with self.subTest(text=text[:20]):
                got = files.safe_part(text, is_html, is_file)
                self.assertEqual(got, want)
                self.assertTrue(files.rel_ok(got))
        self.assertEqual(files.safe_part("Code &amp;lt;b&amp;gt;", is_html=True), "Code &lt;b&gt;")  # genau einmal
        for bad in ("../x", "/abs", "a//b", "a/./b", " a", "a.", "a\\b", "a:b", "U\u0308bung", "a\u202eb", "a\ud800b"):
            with self.subTest(bad=bad):
                self.assertFalse(files.rel_ok(bad))

    def test_plattenform_der_pfade(self) -> None:
        """HFS+ oder Netzlaufwerk speichern Namen zerlegt (NFD): gemeldet wird der Name, wie readdir ihn liefert.
        Nachgestellt auf APFS, das die geschriebene Form behält (Prüfer R14)."""
        d = tmpdir(self)
        nfd_dir, nfd_file = unicodedata.normalize("NFD", "Übungen"), unicodedata.normalize("NFD", "Lösung.pdf")
        (d / nfd_dir).mkdir()
        (d / nfd_dir / nfd_file).write_bytes(b"x")
        self.assertEqual(files.disk_form(d, "Übungen/Lösung.pdf"), f"{nfd_dir}/{nfd_file}")
        (d / "Neu.pdf").write_bytes(b"x")
        self.assertEqual(files.disk_form(d, "Neu.pdf"), "Neu.pdf")
        self.assertEqual(files.disk_form(d, "Fehlt/x.pdf"), "Fehlt/x.pdf")

    def test_kaputter_stand_wird_ignoriert(self) -> None:
        d = tmpdir(self)
        (d / "s.json").write_text(json.dumps({"version": 1, "course": 3, "sections": {"1": "../x", "2": "Gut"},
                                              "files": [{"cmid": 1, "filepath": "/", "filename": "a", "path": "../../etc/a"},
                                                        {"cmid": 3, "filepath": "/", "filename": "c", "path": "Gut/c\ud800"},
                                                        {"cmid": 2, "filepath": "/", "filename": "b", "path": "Gut/b"}]}))
        state = files.load_state(d / "s.json", 3)
        self.assertEqual(state["sections"], {"2": "Gut"})
        self.assertEqual(list(state["files"]), [(2, "/", "b")])
        self.assertEqual(files.load_state(d / "s.json", 4)["files"], {})  # Stand eines anderen Kurses


class FileUrlTest(unittest.TestCase):
    def test_erlaubt_und_verboten(self) -> None:
        ok = {
            f"{BASE}/webservice/pluginfile.php/837/mod_folder/content/0/A.pdf?forcedownload=1":
                f"{BASE}/webservice/pluginfile.php/837/mod_folder/content/0/A.pdf?forcedownload=1",
            f"{BASE}/pluginfile.php/837/mod_resource/content/1/A.pdf":
                f"{BASE}/webservice/pluginfile.php/837/mod_resource/content/1/A.pdf",
            f"{BASE}/webservice/pluginfile.php/1/a.pdf?token=geheim&forcedownload=1":
                f"{BASE}/webservice/pluginfile.php/1/a.pdf?forcedownload=1",
            # Seite mit ausgeschalteten „slash arguments“
            f"{BASE}/webservice/pluginfile.php?forcedownload=1&file=%2F837%2Fmod_resource%2Fcontent%2F1%2FA.pdf":
                f"{BASE}/webservice/pluginfile.php?forcedownload=1&file=%2F837%2Fmod_resource%2Fcontent%2F1%2FA.pdf",
            f"{BASE}/pluginfile.php?file=/837/mod_resource/content/1/A.pdf":
                f"{BASE}/webservice/pluginfile.php?file=%2F837%2Fmod_resource%2Fcontent%2F1%2FA.pdf",
        }
        ok_default_port = {"https://m.example.org:443/webservice/pluginfile.php/1/a.pdf":
                           "https://m.example.org/webservice/pluginfile.php/1/a.pdf"}
        for url, want in ok_default_port.items():  # wwwroot mit „:443“: Ordo merkt sich die Adresse ohne Port
            self.assertEqual(files.file_url("https://m.example.org", url), want)
        for url, want in ok.items():
            with self.subTest(url=url):
                self.assertEqual(files.file_url(BASE, url), want)
        bad = ("https://localhost:8360/webservice/pluginfile.php/1/a.pdf",   # anderes Schema
               "http://localhost:8361/webservice/pluginfile.php/1/a.pdf",    # anderer Port
               "http://evil.example/webservice/pluginfile.php/1/a.pdf",
               "http://user@localhost:8360/webservice/pluginfile.php/1/a.pdf",
               f"{BASE}/login/token.php?x=1", f"{BASE}/webservice/pluginfile.php/../../login/token.php",
            f"{BASE}/webservice/pluginfile.php/%2e%2e/login/token.php", f"{BASE}/webservice/pluginfile.php",
            f"{BASE}/webservice/pluginfile.php?file=../x", f"{BASE}/webservice/pluginfile.php?file=/1/../../x",
            f"{BASE}/webservice/pluginfile.php?file=/a&file=/b",
               "https://www.example.org/skript.pdf", "", "nichts")
        for url in bad:
            with self.subTest(url=url):
                with self.assertRaises(AppError):
                    files.file_url(BASE, url)
        self.assertEqual(files.file_url("https://m.example.org/moodle",
                                        "https://m.example.org/moodle/pluginfile.php/1/a.pdf"),
                         "https://m.example.org/moodle/webservice/pluginfile.php/1/a.pdf")
        with self.assertRaises(AppError):  # Pfad außerhalb des Moodle-Unterordners
            files.file_url("https://m.example.org/moodle", "https://m.example.org/other/webservice/pluginfile.php/1/a")


# ------------------------------------------------------------------ nachgebaute Sitzung für den Abruf

class Resp:
    def __init__(self, status: int, body: bytes, ctype: str, chunks: Optional[list[bytes]] = None):
        self.status_code, self._body, self.headers = status, body, {"Content-Type": ctype}
        self._chunks = chunks

    def json(self) -> Any:
        return json.loads(self._body.decode())

    def iter_content(self, size: int) -> Any:
        if self._chunks is not None:
            yield from self._chunks
            return
        for i in range(0, len(self._body), size):
            yield self._body[i:i + size]

    def close(self) -> None:
        pass


class FileSession:
    """Schnittstelle aus den Fixtures (Kurs `key`), Dateien als ausgedachte Bytes `<Pfad>|v<Fassung>`.
    `version` je Dateipfad und `bump_time` steuern Änderungen; `override` liefert für einen Pfad eine eigene Antwort."""

    def __init__(self, key: str, token: str = DUMMY_TOKEN):
        self.key, self.token = key, token
        self.headers: dict[str, str] = {}
        self.version: dict[str, int] = {}
        self.bump_time: dict[str, int] = {}
        self.override: dict[str, Resp] = {}
        self.downloads: list[str] = []
        self.ws: list[str] = []

    def body(self, path: str) -> bytes:
        return f"{path}|v{self.version.get(path, 1)}".encode()

    def _patch(self, f: dict[str, Any]) -> None:
        path = urlsplit(f["fileurl"]).path
        f["filesize"] = len(self.body(path))
        f["timemodified"] = f.get("timemodified", 0) + self.bump_time.get(path, 0)

    def post(self, url: str, data: Optional[dict[str, Any]] = None, timeout: Any = None,
             allow_redirects: bool = True, stream: bool = False, **_: Any) -> Resp:
        assert allow_redirects is False
        assert url.startswith(BASE + "/"), url
        data = dict(data or {})
        u = urlsplit(url)
        if u.path == "/webservice/rest/server.php":
            fn = data["wsfunction"]
            self.ws.append(fn)
            assert data["wstoken"] == self.token
            if fn == "core_course_get_contents":
                res = copy.deepcopy(fixture(f"contents_{self.key}"))
                for sec in res:
                    for mod in sec["modules"]:
                        for f in mod.get("contents") or []:
                            if f.get("type") == "file":
                                self._patch(f)
            elif fn == "mod_assign_get_assignments":
                res = copy.deepcopy(fixture("assignments"))
                for c in res["courses"]:
                    for a in c["assignments"]:
                        for f in a.get("introattachments") or []:
                            self._patch(f)
            else:
                raise AssertionError(fn)
            return Resp(200, json.dumps(res).encode(), "application/json")
        assert u.path.startswith("/webservice/pluginfile.php/"), url
        assert "token" not in u.query
        assert data == {"token": self.token}, "Token nur im Körper"
        self.downloads.append(u.path)
        if u.path in self.override:
            return self.override[u.path]
        return Resp(200, self.body(u.path), "application/pdf")

    def close(self) -> None:
        pass


def course(key: str) -> dict[str, Any]:
    return next(c for c in MANIFEST["courses"] if c["key"] == key)


class SyncOfflineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tmpdir(self)
        self.dir = self.root / "Uni" / "ADS"
        self.state, self.versions = self.root / "state", self.root / "versions"
        self.session = FileSession("ads")
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]
        self.c = course("ads")
        self.err = io.StringIO()

    def run_sync(self, **kw: Any) -> dict[str, Any]:
        with contextlib.redirect_stderr(self.err):
            return files.sync_course(self.client, self.c["id"], self.dir, state_dir=self.state,
                                     versions=self.versions, **kw)

    def mtimes(self) -> dict[str, int]:
        """timemodified je Datei-Adresse aus den Fixtures (ohne Verschiebung)."""
        out: dict[str, int] = {}
        for sec in fixture("contents_ads"):
            for mod in sec["modules"]:
                for x in mod.get("contents") or []:
                    if x.get("type") == "file":
                        out[urlsplit(x["fileurl"]).path] = x["timemodified"]
        for c in fixture("assignments")["courses"]:
            for a in c["assignments"]:
                for x in a.get("introattachments") or []:
                    out[urlsplit(x["fileurl"]).path] = x["timemodified"]
        return out

    def url_path(self, rel: str) -> str:
        f = next(f for f in self.c["files"] if f["path"] == rel)
        for sec in fixture("contents_ads"):
            for mod in sec["modules"]:
                if mod["id"] == f["cmid"]:
                    for x in mod.get("contents") or []:
                        if x.get("filename") == f["filename"] and x.get("filepath") == f["filepath"]:
                            return urlsplit(x["fileurl"]).path
        for c in fixture("assignments")["courses"]:
            for a in c["assignments"]:
                if a["cmid"] == f["cmid"]:
                    return urlsplit(a["introattachments"][0]["fileurl"]).path
        raise AssertionError(rel)

    def test_ablauf(self) -> None:
        want = {f["path"] for f in self.c["files"]}
        r1 = self.run_sync()
        self.assertEqual((sorted(r1["added"]), r1["changed"], r1["problems"]), (sorted(want), [], []))
        self.assertEqual(set(walk(self.dir)), want)
        mtimes = self.mtimes()
        umask = os.umask(0)
        os.umask(umask)
        for rel in want:
            st = (self.dir / rel).stat()
            self.assertEqual((self.dir / rel).read_bytes(), self.session.body(self.url_path(rel)))
            self.assertTrue(unicodedata.is_normalized("NFC", rel))
            self.assertEqual(int(st.st_mtime), mtimes[self.url_path(rel)], rel)  # Datum aus Moodle (wie PFERD)
            self.assertEqual(st.st_mode & 0o777, 0o666 & ~umask, rel)  # übliche Rechte wie PFERD, nicht 0600
        self.assertEqual(list(self.dir.rglob(".*")), [])  # keine Temp-Dateien übrig

        # zweiter Lauf: nichts geladen
        r2 = self.run_sync()
        self.assertEqual((r2["added"], r2["changed"], r2["downloads"]), ([], [], 0))

        # Zeit in Moodle anders, gleiche Bytes: geladen, aber nichts gemeldet und nichts gesichert
        rel = "12. Oktober - 18. Oktober/Übungsblatt_2.pdf"
        self.session.bump_time[self.url_path(rel)] = 60
        r3 = self.run_sync()
        self.assertEqual((r3["added"], r3["changed"], r3["downloads"]), ([], [], 1))
        self.assertFalse(self.versions.exists())
        self.assertEqual(int((self.dir / rel).stat().st_mtime), self.mtimes()[self.url_path(rel)] + 60)

        # neue Fassung: Sicherung der alten, dann ersetzt
        old = (self.dir / rel).read_bytes()
        self.session.version[self.url_path(rel)] = 2
        self.session.bump_time[self.url_path(rel)] = 120
        r4 = self.run_sync()
        self.assertEqual([c["path"] for c in r4["changed"]], [rel])
        prev = Path(r4["changed"][0]["previous"])
        self.assertEqual(prev.read_bytes(), old)
        self.assertTrue(prev.is_relative_to(self.versions / "ADS" / "12. Oktober - 18. Oktober"))
        self.assertTrue(prev.name.startswith("Übungsblatt_2@") and prev.name.endswith(".pdf"))
        self.assertEqual((self.dir / rel).read_bytes(), self.session.body(self.url_path(rel)))

        # lokal gelöscht → kommt als neu wieder (wie PFERD)
        (self.dir / rel).unlink()
        r5 = self.run_sync()
        self.assertEqual((r5["added"], r5["changed"], r5["downloads"]), ([rel], [], 1))

        # das Token steht in keinem Log und in keiner Datei des Abrufs
        self.assertNotIn(DUMMY_TOKEN, self.err.getvalue())
        for p in [*self.root.rglob("*")]:
            if p.is_file():
                self.assertNotIn(DUMMY_TOKEN.encode(), p.read_bytes(), p)

    def test_fehler_json_mit_http_200(self) -> None:
        rel = "Allgemeines/Orga_ADS.pdf"
        err = json.dumps(fixture("error_file_without_token")).encode()
        self.session.override[self.url_path(rel)] = Resp(200, err, "application/json")
        r = self.run_sync()
        self.assertNotIn(rel, r["added"])
        self.assertIn(f"Moodle: couldn't download {rel} (moodle_error)", r["problems"])
        self.assertFalse((self.dir / rel).exists())
        self.assertEqual(len(r["added"]), len(self.c["files"]) - 1)
        self.assertEqual(list(self.dir.rglob(".*")), [])
        # beim nächsten Lauf wird sie nachgeholt
        del self.session.override[self.url_path(rel)]
        self.assertEqual(self.run_sync()["added"], [rel])

    def test_abgelaufenes_token_bricht_ab(self) -> None:
        rel = "Allgemeines/Orga_ADS.pdf"
        # Form der aufgenommenen Antwort von webservice/pluginfile.php (ohne „exception“), nur der Code getauscht;
        # die echte Antwort auf ein falsches Token prüft LiveTest.test_falsches_token_beim_laden
        body = json.dumps({**fixture("error_file_without_token"), "errorcode": "invalidtoken"}).encode()
        self.session.override[self.url_path(rel)] = Resp(200, body, "application/json; charset=utf-8")
        with self.assertRaises(AppError) as cm:
            self.run_sync()
        self.assertEqual(cm.exception.code, "token_invalid")
        self.assertFalse((self.dir / rel).exists())

    def test_abgebrochene_und_falsche_antworten(self) -> None:
        rels = ["Allgemeines/Orga_ADS.pdf", "5. Oktober - 11. Oktober/Folien.pdf", "12. Oktober - 18. Oktober/Folien.pdf"]
        self.session.override[self.url_path(rels[0])] = Resp(200, b"zu kurz", "application/pdf")
        self.session.override[self.url_path(rels[1])] = Resp(303, b"", "text/html")
        self.session.override[self.url_path(rels[2])] = Resp(404, b"", "text/html")
        r = self.run_sync()
        for rel in rels:
            self.assertFalse((self.dir / rel).exists(), rel)
            self.assertIn(f"Moodle: couldn't download {rel} (moodle_error)", r["problems"])
        self.assertEqual(list(self.dir.rglob(".*")), [])

    def test_fremder_host_bekommt_kein_token(self) -> None:
        class Foreign(FileSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                resp = super().post(url, data, **kw)
                if (data or {}).get("wsfunction") == "core_course_get_contents":
                    res = json.loads(resp._body)
                    res[0]["modules"][0]["contents"][0]["fileurl"] = "http://evil.example/webservice/pluginfile.php/1/x.pdf"
                    resp = Resp(200, json.dumps(res).encode(), "application/json")
                return resp

        self.session = Foreign("ads")
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]
        r = self.run_sync()  # FileSession prüft selbst, dass nichts an einen anderen Host geht
        self.assertIn("Moodle: couldn't download Allgemeines/Orga_ADS.pdf (moodle_error)", r["problems"])
        self.assertEqual(len(r["added"]), len(self.c["files"]) - 1)

    def test_symlink_ausbruch(self) -> None:
        outside = tmpdir(self)
        self.dir.mkdir(parents=True)
        (self.dir / "Allgemeines").symlink_to(outside, target_is_directory=True)
        r = self.run_sync()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertIn("Moodle: skipped Allgemeines/Orga_ADS.pdf (unsafe or too long path)", r["problems"])

    def test_sicherung_scheitert_lokale_datei_bleibt(self) -> None:
        rel = "12. Oktober - 18. Oktober/Übungsblatt_2.pdf"
        self.run_sync()
        self.versions.write_text("keine Ordner hier")  # Sichern unmöglich
        self.session.version[self.url_path(rel)] = 2
        self.session.bump_time[self.url_path(rel)] = 120
        r = self.run_sync()
        self.assertEqual(r["changed"], [])
        self.assertIn(f"Moodle: kept your copy of {rel} (couldn't back it up)", r["problems"])
        self.assertEqual((self.dir / rel).read_bytes(), f"{self.url_path(rel)}|v1".encode())
        self.assertEqual(list(self.dir.rglob(".*")), [])

    def test_abbrechen(self) -> None:
        """Abbruch nach zwei übernommenen Dateien (Flag im aufrufenden Thread gesetzt): genau die bleiben, nichts
        Halbes, der nächste Lauf holt genau den Rest (geändert R13: vorher nur zwischen zwei Dateien geprüft; Flag aus
        dem Download-Thread wackelte unter Last, Prüfer R13)."""
        flag = threading.Event()
        applied: list[tuple[str, str]] = []

        def on_applied(kind: str, rel: str, previous: Optional[str]) -> None:
            applied.append((kind, rel))
            if len(applied) == 2:
                flag.set()

        r = self.run_sync(cancelled=flag.is_set, on_applied=on_applied)
        self.assertTrue(r["cancelled"])
        self.assertEqual(sorted(r["added"]), sorted(rel for _, rel in applied))
        self.assertEqual(len(r["added"]), 2)
        self.assertEqual(set(walk(self.dir)), set(r["added"]))  # auf der Platte genau das Gemeldete
        self.assertEqual(list(self.dir.rglob(".*")), [])
        r2 = self.run_sync()  # danach holt der nächste Lauf genau den Rest
        self.assertFalse(set(r["added"]) & set(r2["added"]))
        self.assertEqual(set(r["added"]) | set(r2["added"]), {f["path"] for f in self.c["files"]})
        self.assertEqual(r2["downloads"], len(self.c["files"]) - 2)

    def test_abbrechen_mitten_in_einer_datei(self) -> None:
        """Abbruch während eine große Datei lädt: sie hält am nächsten Block an, keine Temp-Datei bleibt."""
        flag = threading.Event()
        rel = "26. Oktober - 1. November/Messdaten_gross.csv"
        path = self.url_path(rel)
        body = self.session.body(path)
        seen: list[int] = []

        class Slow(Resp):
            def iter_content(self, size: int) -> Any:
                for i in range(0, len(body), 4):
                    seen.append(i)
                    if i >= 8:
                        flag.set()  # nach zwei Blöcken abbrechen
                    yield body[i:i + 4]

        self.session.override[path] = Slow(200, body, "application/csv")
        r = self.run_sync(cancelled=flag.is_set, workers=1)
        self.assertTrue(r["cancelled"])
        self.assertNotIn(rel, r["added"])
        self.assertFalse((self.dir / rel).exists())
        self.assertLess(len(seen), len(body) // 4)  # wirklich mittendrin angehalten
        self.assertEqual(list(self.dir.rglob(".*")), [])

    def test_ausnahme_im_aufrufenden_thread(self) -> None:
        """Eine Ausnahme im aufrufenden Thread (hier aus `on_applied`, wie ein Fehler in der Einbindung), während ein
        anderer Download mitten in seiner Datei ist: Der Download hält an, kein Thread bleibt, keine Temp-Datei,
        das Übernommene kam schon über `on_applied`, und der nächste Lauf lädt es nicht noch einmal."""
        class Stop(Exception):
            pass

        rel_slow = "26. Oktober - 1. November/Messdaten_gross.csv"
        path = self.url_path(rel_slow)
        body = self.session.body(path)
        served: list[int] = []

        class Slow(Resp):
            def iter_content(self, size: int) -> Any:
                for i in range(0, len(body), 2):
                    served.append(i)
                    time.sleep(0.02)
                    yield body[i:i + 2]

        self.session.override[path] = Slow(200, body, "text/csv")
        applied: list[str] = []

        def on_applied(kind: str, rel: str, previous: Optional[str]) -> None:
            applied.append(rel)
            if served:  # der langsame Download ist gerade mittendrin
                raise Stop()

        with self.assertRaises(Stop):
            self.run_sync(on_applied=on_applied)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and any(th.name.startswith("ordo-moodle-download") for th in threading.enumerate()):
            time.sleep(0.05)
        self.assertFalse([th for th in threading.enumerate() if th.name.startswith("ordo-moodle-download")])
        n = len(served)
        time.sleep(0.2)
        self.assertEqual(len(served), n)  # der langsame Download liefert nichts mehr
        self.assertLess(n, len(body) // 2)
        self.assertEqual(list(self.dir.rglob(".*")), [])
        have = set(walk(self.dir))
        self.assertEqual(have, set(applied))
        del self.session.override[path]
        r2 = self.run_sync()
        self.assertFalse(have & set(r2["added"]))
        self.assertEqual(have | set(r2["added"]), {f["path"] for f in self.c["files"]})

    def test_zwei_downloads_gleichzeitig(self) -> None:
        """Zwei Downloads laufen wirklich gleichzeitig (Schranke für zwei); mit einem einzigen Thread nicht."""
        barrier = threading.Barrier(2, timeout=5)
        rels = ["Allgemeines/Orga_ADS.pdf", "5. Oktober - 11. Oktober/Folien.pdf"]
        paths = [self.url_path(rel) for rel in rels]
        session = self.session

        class Meet(Resp):
            def iter_content(self, size: int) -> Any:
                barrier.wait()  # wartet, bis der zweite Download auch hier ist
                yield from super().iter_content(size)

        for path in paths:
            session.override[path] = Meet(200, session.body(path), "application/pdf")
        r = self.run_sync()
        self.assertEqual(r["problems"], [])
        self.assertTrue(set(rels) <= set(r["added"]))
        self.assertFalse(barrier.broken)

    def test_fortschritt(self) -> None:
        seen: list[dict[str, int]] = []
        threads: set[int] = set()

        def progress(p: dict[str, int]) -> None:
            seen.append(p)
            threads.add(threading.get_ident())

        r = self.run_sync(progress=progress)
        total = sum(len(self.session.body(self.url_path(f["path"]))) for f in self.c["files"])
        self.assertEqual(seen[0], {"files": 0, "total": len(self.c["files"]), "bytes": 0, "totalBytes": total})
        self.assertEqual(seen[-1], {"files": len(self.c["files"]), "total": len(self.c["files"]), "bytes": total,
                                    "totalBytes": total})
        self.assertEqual(r["bytes"], total)
        self.assertIsInstance(r["seconds"], float)
        for a, b in zip(seen, seen[1:]):  # nur vorwärts, nie doppelt
            self.assertNotEqual(a, b)
            self.assertLessEqual(a["files"], b["files"])
            self.assertLessEqual(a["bytes"], b["bytes"])
        self.assertEqual(threads, {threading.get_ident()})  # nur aus dem aufrufenden Thread (Lauf mit Downloads)

    def test_fortschritt_gedrosselt(self) -> None:
        """Höchstens etwa alle 0,25 s eine Meldung, auch wenn viele kleine Downloads fertig werden."""
        session = self.session
        for f in self.c["files"]:
            path = self.url_path(f["path"])
            body = session.body(path)

            class Slowish(Resp):
                def iter_content(self, size: int, _b: bytes = body) -> Any:
                    time.sleep(0.08)
                    yield _b

            session.override[path] = Slowish(200, body, "application/pdf")
        calls: list[float] = []
        t0 = time.monotonic()
        r = self.run_sync(progress=lambda p: calls.append(time.monotonic()))
        took = time.monotonic() - t0
        self.assertEqual(len(r["added"]), len(self.c["files"]))
        self.assertLessEqual(len(calls), 2 + int(took / files.PROGRESS_EVERY) + 1, (len(calls), took))

    def test_uebernehmen_nur_im_aufrufenden_thread(self) -> None:
        main = threading.get_ident()
        orig_save, orig_replace = files.save_state, files.os.replace
        where: set[int] = set()

        def save(*a: Any, **k: Any) -> None:
            where.add(threading.get_ident())
            orig_save(*a, **k)

        files.save_state = save  # type: ignore[assignment]
        self.addCleanup(setattr, files, "save_state", orig_save)
        r = self.run_sync()
        self.assertEqual(len(r["added"]), len(self.c["files"]))
        self.assertEqual(where, {main})
        self.assertIs(files.os.replace, orig_replace)

    def test_waehrend_des_laufs_zurueckgelegt(self) -> None:
        """Lokal gelöschte Datei steht als neu im Plan; während sie lädt, legt der Studi seine Fassung zurück (z. B.
        aus dem Papierkorb): sie wird gesichert statt überschrieben (Prüfer R13)."""
        rel = "9. November - 15. November/Blatt04.pdf"
        self.run_sync()
        (self.dir / rel).unlink()
        path = self.url_path(rel)
        body = self.session.body(path)
        target = self.dir / rel

        class Restore(Resp):
            def iter_content(self, size: int) -> Any:
                target.write_bytes(b"meine Notizen")
                yield body

        self.session.override[path] = Restore(200, body, "application/pdf")
        r = self.run_sync()
        self.assertEqual([c["path"] for c in r["changed"]], [rel])
        self.assertEqual(Path(r["changed"][0]["previous"]).read_bytes(), b"meine Notizen")
        self.assertEqual(target.read_bytes(), body)

    def test_alte_temp_dateien_werden_geloescht(self) -> None:
        stale = self.dir / "Allgemeines" / ".0123456789abcdef.ordo-part"
        keep = self.dir / "Allgemeines" / ".eigene-notiz"
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b"halb")
        keep.write_bytes(b"bleibt")
        self.run_sync()
        self.assertFalse(stale.exists())
        self.assertTrue(keep.exists())

    def test_unbekannte_groesse(self) -> None:
        """Moodle lässt `filesize` weg: die Datei wird geladen, `bytes` bleibt nie über `totalBytes`."""
        rel = "Allgemeines/Orga_ADS.pdf"
        path = self.url_path(rel)

        class NoSize(FileSession):
            def _patch(self, f: dict[str, Any]) -> None:
                super()._patch(f)
                if urlsplit(f["fileurl"]).path == path:
                    f.pop("filesize")

        self.session = NoSize("ads")
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]
        seen: list[dict[str, int]] = []
        r = self.run_sync(progress=seen.append)
        self.assertIn(rel, r["added"])
        for p in seen:
            self.assertLessEqual(p["bytes"], p["totalBytes"], p)
        self.assertEqual(seen[-1]["bytes"], seen[-1]["totalBytes"])

    def test_in_moodle_geloescht_bleibt_lokal(self) -> None:
        self.run_sync()
        rel = "Allgemeines/Orga_ADS.pdf"
        cmid = next(f["cmid"] for f in self.c["files"] if f["path"] == rel)

        class Gone(FileSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                resp = super().post(url, data, **kw)
                if (data or {}).get("wsfunction") == "core_course_get_contents":
                    res = json.loads(resp._body)
                    for sec in res:
                        sec["modules"] = [m for m in sec["modules"] if m["id"] != cmid]
                    resp = Resp(200, json.dumps(res).encode(), "application/json")
                return resp

        self.session = Gone("ads")
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]
        r = self.run_sync()
        self.assertEqual((r["added"], r["changed"], r["downloads"]), ([], [], 0))
        self.assertTrue((self.dir / rel).is_file())  # nicht gelöscht (wie PFERD mit no-delete)
        state = json.loads((self.state / f"mdl-{self.c['id']}.json").read_text())
        self.assertIn(rel, [e["path"] for e in state["files"]])  # Name bleibt belegt

    def test_netzfehler_ohne_adresse_im_log(self) -> None:
        import requests

        class Broken(FileSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                if "pluginfile.php" in url:
                    raise requests.ConnectionError(f"Max retries exceeded with url: {urlsplit(url).path}")
                return super().post(url, data, **kw)

        self.session = Broken("ads")
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]
        r = self.run_sync()
        self.assertEqual(r["added"], [])
        self.assertIn("Moodle: couldn't download Allgemeines/Orga_ADS.pdf (unreachable)", r["problems"])
        log = self.err.getvalue()
        self.assertIn("ConnectionError", log)
        self.assertNotIn("pluginfile.php", log)

    def test_zu_lange_pfade(self) -> None:
        """Kursordner so tief, dass nur kurze Pfade unter 1023 Byte bleiben: lange werden übersprungen, nichts halb."""
        deep = self.root
        while len(os.fsencode(str(deep))) < 1023 - 60:
            deep = deep / ("x" * min(200, 1023 - 60 - len(os.fsencode(str(deep)))))
        self.dir = deep / "K"
        r = self.run_sync()
        temp = len(".0123456789abcdef.ordo-part")  # die Temp-Datei neben dem Ziel muss auch passen
        real = self.dir.resolve()  # macOS zählt nach dem Auflösen von Symlinks (/var → /private/var)
        short = [f["path"] for f in self.c["files"] if len(os.fsencode(str(real / f["path"]))) <= 1023
                 and len(os.fsencode(str((real / f["path"]).parent))) + 1 + temp <= 1023]
        long_ = [f["path"] for f in self.c["files"] if f["path"] not in short]
        self.assertTrue(short and long_)
        self.assertEqual(sorted(r["added"]), sorted(short))
        for rel in long_:
            self.assertIn(f"Moodle: skipped {rel} (unsafe or too long path)", r["problems"])
        self.assertEqual(len(r["problems"]), len(long_))  # nicht „couldn't save“ für knappe Fälle

    def test_gesperrte_aufgabe_ohne_blatt(self) -> None:
        """Moodle filtert gesperrte Aufgaben selbst; Ordo lädt das Blatt zusätzlich nur, wenn die Aktivität sichtbar ist."""
        rel = "2. November - 8. November/Blatt03.pdf"
        cmid = next(f["cmid"] for f in self.c["files"] if f["path"] == rel)

        class Locked(FileSession):
            def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
                resp = super().post(url, data, **kw)
                if (data or {}).get("wsfunction") == "core_course_get_contents":
                    res = json.loads(resp._body)
                    for sec in res:
                        for m in sec["modules"]:
                            if m["id"] == cmid:
                                m["uservisible"] = False
                    resp = Resp(200, json.dumps(res).encode(), "application/json")
                return resp

        self.session = Locked("ads")
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=self.session)  # type: ignore[arg-type]
        r = self.run_sync()
        self.assertNotIn(rel, r["added"])
        self.assertEqual(len(r["added"]), len(self.c["files"]) - 1)

    def test_vorhandene_datei_ohne_stand(self) -> None:
        """Stand verloren, Dateien liegen da: gleiche Bytes → nichts melden; andere → sichern und ersetzen."""
        self.run_sync()
        shutil.rmtree(self.state)
        rel = "Allgemeines/Orga_ADS.pdf"
        (self.dir / rel).write_bytes(b"eigene Notizen")
        r = self.run_sync()
        self.assertEqual(r["added"], [])
        self.assertEqual([c["path"] for c in r["changed"]], [rel])
        self.assertEqual(Path(r["changed"][0]["previous"]).read_bytes(), b"eigene Notizen")


class Patched(FileSession):
    """FileSession, deren Inhalte (nach dem Anpassen der Größen) noch verändert werden: `edit(res)`."""

    edit = staticmethod(lambda res: None)

    def post(self, url: str, data: Optional[dict[str, Any]] = None, **kw: Any) -> Resp:
        resp = super().post(url, data, **kw)
        if (data or {}).get("wsfunction") == "core_course_get_contents":
            res = json.loads(resp._body)
            type(self).edit(res)
            resp = Resp(200, json.dumps(res).encode(), "application/json")
        return resp


class GapTest(unittest.TestCase):
    """Lücken aus dem Test der Tests in Prüfrunde 12 (vorgeschlagen vom Agenten, jeder mit seinem Fehler rot)."""

    def setUp(self) -> None:
        self.root = tmpdir(self)
        self.dir = self.root / "Uni" / "ADS"
        self.cid = course("ads")["id"]
        self.use(FileSession("ads"))
        self.err = io.StringIO()

    def use(self, session: FileSession) -> None:
        self.session = session
        self.client = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=session)  # type: ignore[arg-type]

    def use_edit(self, edit: Any) -> None:
        class S(Patched):
            pass
        S.edit = staticmethod(edit)
        self.use(S("ads"))

    def run_sync(self) -> dict[str, Any]:
        with contextlib.redirect_stderr(self.err):
            return files.sync_course(self.client, self.cid, self.dir, state_dir=self.root / "state",
                                     versions=self.root / "versions")

    def remote_of(self, filename: str) -> files.RemoteFile:
        remote, _ = files.list_remote(self.client, self.cid)
        return next(f for f in remote if f.filename == filename)

    def test_geloeschte_datei_bleibt_belegt_ueber_drei_laeufe(self) -> None:
        """Lauf 1: Blatt.pdf; Lauf 2: in Moodle gelöscht; Lauf 3: neue Aktivität mit gleichem Namen → Zusatz."""
        d = tmpdir(self)
        state = files.load_state(d / "s.json", 1)
        files.assign_paths([files.RemoteFile(5, "resource", 1, "Woche 1", "A", "/", "Blatt.pdf", 10, 1, "")], state)
        files.save_state(d / "s.json", state)
        state = files.load_state(d / "s.json", 1)
        files.assign_paths([], state)
        files.save_state(d / "s.json", state)
        state = files.load_state(d / "s.json", 1)
        paths, _ = files.assign_paths([files.RemoteFile(6, "resource", 1, "Woche 1", "A", "/", "Blatt.pdf", 10, 1, "")],
                                      state)
        self.assertEqual(paths[(6, "/", "Blatt.pdf")], "Woche 1/Blatt (6).pdf")

    def test_geloeschte_datei_abruf_drei_laeufe(self) -> None:
        """Lauf 2: Aktivität „Übungsblatt 2“ in Moodle gelöscht; Lauf 3: neue Aktivität mit gleichem Dateinamen im
        selben Abschnitt → eigener Name, die lokale alte Datei bleibt, nichts als geändert gemeldet."""
        rel = "12. Oktober - 18. Oktober/Übungsblatt_2.pdf"
        old_cmid = next(f["cmid"] for f in course("ads")["files"] if f["path"] == rel)
        section = next(f["sectionId"] for f in course("ads")["files"] if f["path"] == rel)
        mode = {"n": 0}

        def edit(res: Any) -> None:
            for sec in res:
                if sec["id"] == section:
                    sec["modules"] = [m for m in sec["modules"] if m["id"] != old_cmid or mode["n"] == 0]
                    if mode["n"] == 2:
                        url = f"{BASE}/webservice/pluginfile.php/999/mod_resource/content/1/Übungsblatt_2.pdf"
                        sec["modules"].append({"id": 9999, "modname": "resource", "name": "Blatt 2 neu",
                                               "uservisible": True,
                                               "contents": [{"type": "file", "filename": "Übungsblatt_2.pdf",
                                                             "filepath": "/",
                                                             "filesize": len((urlsplit(url).path + "|v1").encode()),
                                                             "timemodified": 1800000000, "fileurl": url}]})

        self.use_edit(edit)
        self.run_sync()
        old = (self.dir / rel).read_bytes()
        mode["n"] = 1
        self.run_sync()
        mode["n"] = 2
        r = self.run_sync()
        self.assertEqual(r["changed"], [])
        self.assertEqual(r["added"], ["12. Oktober - 18. Oktober/Übungsblatt_2 (9999).pdf"])
        self.assertEqual((self.dir / rel).read_bytes(), old)

    def test_temp_datei_ist_versteckt(self) -> None:
        """Während des Ladens und als Ergebnis von download() nur Namen mit Punkt vorn."""
        seen: list[list[str]] = []
        folder = tmpdir(self)

        class Peek(Resp):
            def iter_content(self, size: int) -> Any:
                for chunk in super().iter_content(size):
                    seen.append(sorted(os.listdir(folder)))
                    yield chunk

        f = self.remote_of("Orga_ADS.pdf")
        path = urlsplit(f.fileurl).path
        self.session.override[path] = Peek(200, self.session.body(path), "application/pdf")
        tmp = files.download(self.client, f, folder)
        self.assertTrue(tmp.name.startswith("."), tmp.name)
        self.assertTrue(seen)
        for names in seen:
            self.assertTrue(all(n.startswith(".") for n in names), names)
        tmp.unlink()

    def test_aenderungsdatum_bei_geaenderter_datei(self) -> None:
        self.run_sync()
        path = urlsplit(self.remote_of("Übungsblatt_2.pdf").fileurl).path
        self.session.version[path] = 2
        self.session.bump_time[path] = 3600
        r = self.run_sync()
        rel = "12. Oktober - 18. Oktober/Übungsblatt_2.pdf"
        self.assertEqual([c["path"] for c in r["changed"]], [rel])
        self.assertEqual(int((self.dir / rel).stat().st_mtime), self.remote_of("Übungsblatt_2.pdf").timemodified)

    def test_nur_groesse_anders(self) -> None:
        """Moodle meldet gleiche Zeit, aber andere Größe → laden und als geändert melden."""
        self.run_sync()
        self.session.version[urlsplit(self.remote_of("Übungsblatt_2.pdf").fileurl).path] = 10  # ein Byte länger
        r = self.run_sync()
        self.assertEqual([c["path"] for c in r["changed"]], ["12. Oktober - 18. Oktober/Übungsblatt_2.pdf"])

    def test_reihenfolge_egal(self) -> None:
        """Neue Dateien in umgekehrter Reihenfolge gemeldet: die kleinere Aktivitäts-Id bekommt den Namen."""
        mk = lambda cmid, name: files.RemoteFile(cmid, "resource", 1, "Woche 1", "A", "/", name, 10, 1, "")  # noqa: E731
        paths, _ = files.assign_paths([mk(20, "notizen.pdf"), mk(10, "Notizen.pdf")],
                                      files.load_state(Path("/nicht/da.json"), 1))
        self.assertEqual(paths[(10, "/", "Notizen.pdf")], "Woche 1/Notizen.pdf")
        self.assertEqual(paths[(20, "/", "notizen.pdf")], "Woche 1/notizen (20).pdf")

    def test_modul_nicht_sichtbar_trotz_inhalt(self) -> None:
        """Modul mit uservisible false, aber Inhalt in der Antwort (fremder oder älterer Server): nicht laden."""
        cmid = next(f["cmid"] for f in course("ads")["files"] if f["path"] == "5. Oktober - 11. Oktober/Folien.pdf")

        def edit(res: Any) -> None:
            for sec in res:
                for mod in sec["modules"]:
                    if mod["id"] == cmid:
                        mod["uservisible"] = False

        self.use_edit(edit)
        remote, _ = files.list_remote(self.client, self.cid)
        self.assertNotIn(cmid, {f.cmid for f in remote})
        self.assertIn("Orga_ADS.pdf", {f.filename for f in remote})

    def test_abschnitt_nicht_sichtbar(self) -> None:
        rels = ("12. Oktober - 18. Oktober/Folien.pdf", "12. Oktober - 18. Oktober/Übungsblatt_2.pdf")
        info = [f for f in course("ads")["files"] if f["path"] in rels]
        section = info[0]["sectionId"]

        def edit(res: Any) -> None:
            for sec in res:
                if sec["id"] == section:
                    sec["uservisible"] = False

        self.use_edit(edit)
        remote, _ = files.list_remote(self.client, self.cid)
        self.assertFalse({f["cmid"] for f in info} & {f.cmid for f in remote})

    def test_zu_langer_pfad_einer_datei(self) -> None:
        """Ein Moodle-Pfad über 1023 Byte: übersprungen mit Meldung, Rest läuft, nichts übrig."""
        deep = "/" + "/".join(["Ä" * 110] * 6) + "/"
        cmid = next(f["cmid"] for f in course("ads")["files"] if f["modname"] == "folder")

        def edit(res: Any) -> None:
            for sec in res:
                for mod in sec["modules"]:
                    if mod["id"] == cmid:
                        url = f"{BASE}/webservice/pluginfile.php/999/mod_folder/content/0/deep/x.pdf"
                        mod["contents"].append({"type": "file", "filename": "x.pdf", "filepath": deep,
                                                "filesize": len((urlsplit(url).path + "|v1").encode()),
                                                "timemodified": 1700000000, "fileurl": url})

        self.use_edit(edit)
        r = self.run_sync()
        long = [p for p in r["problems"] if "x.pdf" in p]
        self.assertEqual(len(long), 1)
        self.assertTrue(long[0].startswith("Moodle: skipped "), long)
        self.assertEqual(len(r["added"]), len(course("ads")["files"]))
        self.assertEqual(list(self.dir.rglob(".*")), [])


class HangingServerTest(unittest.TestCase):
    """Echter lokaler Server (echtes requests): Der Download schickt Kopf und einen Block, dann nichts mehr.
    Ein Abbruch kommt trotzdem sofort zurück, statt 30 s auf das Lese-Timeout zu warten (Prüfer R13)."""

    def test_abbruch_trotz_haengender_verbindung(self) -> None:
        for protocol in ("HTTP/1.0", "HTTP/1.1"):  # Server schließt nach der Antwort / Keep-alive (echte Moodles)
            with self.subTest(protocol=protocol):
                self.hanging(protocol)

    def hanging(self, protocol: str) -> None:
        import http.server
        import socketserver

        release = threading.Event()
        self.addCleanup(release.set)
        state: dict[str, Any] = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = protocol

            def log_message(self, *a: Any) -> None:
                pass

            def do_POST(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                base = state["base"]
                if self.path.startswith("/webservice/rest/server.php"):
                    body = json.dumps([{"id": 1, "name": "Woche 1", "uservisible": True, "modules": [
                        {"id": 7, "modname": "resource", "name": "Folien", "uservisible": True, "contents": [
                            {"type": "file", "filename": "Folien.pdf", "filepath": "/", "filesize": 10_000_000,
                             "timemodified": 1700000000,
                             "fileurl": f"{base}/webservice/pluginfile.php/1/mod_resource/content/1/Folien.pdf"}]}]}])
                    if "mod_assign" in state.get("last", ""):
                        body = json.dumps({"courses": []})
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body.encode())
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Length", "10000000")
                self.end_headers()
                self.wfile.write(b"x" * 1000)
                self.wfile.flush()
                state["hanging"] = time.monotonic()
                release.wait(20)  # schickt nichts mehr

        class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        server = Server(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        state["base"] = f"http://127.0.0.1:{server.server_address[1]}"

        class Tracking(MoodleClient):
            def call(self, function: str, **params: Any) -> Any:
                state["last"] = function
                return super().call(function, **params)

        client = Tracking(state["base"], MoodleToken(DUMMY_TOKEN))
        self.addCleanup(client.close)
        root = tmpdir(self)

        def cancelled() -> bool:
            return "hanging" in state and time.monotonic() - state["hanging"] > 0.5

        t0 = time.monotonic()
        with contextlib.redirect_stderr(io.StringIO()):
            r = files.sync_course(client, 1, root / "K", cancelled=cancelled, state_dir=root / "state",
                                  versions=root / "versions")
        took = time.monotonic() - t0
        self.assertTrue(r["cancelled"])
        self.assertEqual(r["added"], [])
        self.assertLess(took, 3.5, took)  # nicht 30 s Lese-Timeout und nicht erst nach STOP_WAIT (5 s)
        self.assertEqual(list((root / "K").rglob(".*")), [])


class LiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.url = tests.moodle_url(self)
        self.manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())

    def test_falsches_token_beim_laden(self) -> None:
        """webservice/pluginfile.php antwortet auf ein falsches Token mit HTTP 200 + JSON: erkannt, nichts gespeichert."""
        site = MoodleSite(self.url)
        good = MoodleClient(site.url, site.login_password("student1", "ordo-test-PW-1"))
        bad = MoodleClient(site.url, MoodleToken("falsches-token-0000"))
        folder = tmpdir(self)
        try:
            c = next(c for c in self.manifest["courses"] if c["files"])
            remote, _ = files.list_remote(good, c["id"])
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(AppError) as cm:
                    files.download(bad, remote[0], folder)
            self.assertEqual(cm.exception.code, "token_invalid")
            self.assertEqual(list(folder.iterdir()), [])
            tmp = files.download(good, remote[0], folder)  # mit gültigem Token geht es
            self.assertEqual(tmp.stat().st_size, remote[0].filesize)
            tmp.unlink()
        finally:
            for x in (good, bad, site):
                x.close()

    def test_abruf_gleich_manifest(self) -> None:
        site = MoodleSite(self.url)
        token = site.login_password("student1", "ordo-test-PW-1")
        mc = MoodleClient(site.url, token)
        root = tmpdir(self)
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                for c in self.manifest["courses"]:
                    with self.subTest(course=c["key"]):
                        cdir = root / "Uni" / c["key"]
                        kw = {"state_dir": root / "state", "versions": root / "versions"}
                        r1 = files.sync_course(mc, c["id"], cdir, **kw)
                        want = {f["path"]: f["size"] for f in c["files"]}
                        self.assertEqual(r1["problems"], [])
                        self.assertEqual(sorted(r1["added"]), sorted(want))
                        self.assertEqual(walk(cdir), want)  # Pfade und Größen = Manifest, nichts Verstecktes
                        r2 = files.sync_course(mc, c["id"], cdir, **kw)
                        self.assertEqual((r2["added"], r2["changed"], r2["downloads"], r2["problems"]), ([], [], 0, []))
                        if want:
                            gone = sorted(want)[0]
                            (cdir / gone).unlink()
                            r3 = files.sync_course(mc, c["id"], cdir, **kw)
                            self.assertEqual((r3["added"], r3["downloads"]), ([gone], 1))
                        self.assertEqual(list(cdir.rglob(".*")), [])
        finally:
            mc.close()
            site.close()
        self.assertNotIn(token.token, err.getvalue())
        for p in root.rglob("*"):
            if p.is_file() and p.stat().st_size < 1_000_000:
                self.assertNotIn(token.token.encode(), p.read_bytes(), p)



class LiveChangeTest(unittest.TestCase):
    """Die Lehrkraft lädt eine neue Fassung hoch: Der PHP-Helfer `dev/moodle/php/replace_file.php` ersetzt im
    Test-Moodle eine Datei und stellt sie danach zurück. Schutz gegen Zwischenstände (R16, nach Prüfung): Sperre des
    Test-Moodles allein; SIGTERM/SIGHUP werden zu einer normalen Ausnahme (das `finally` stellt zurück); vor dem
    Ersetzen eine Markierung, nach dem Zurückstellen gelöscht – bricht der Test hart ab (SIGKILL, Zeitlimit), heilt
    der nächste Live-Test (`tests.lock_test_moodle`) und `check_manifest.py` meldet es."""

    # die Datei über Aktivität und Namen finden, nicht über den Pfad: Abschnittsnamen im Wochenformat hängen an der
    # Woche, in der die Testdaten entstanden (Skeptiker R18)
    MODULE, FILENAME = "Übungsblatt 2", "Übungsblatt_2.pdf"
    NEW = b"%PDF-1.4 neue Fassung von Blatt 2 (Ordo-Test)"

    @classmethod
    def find(cls, manifest: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        course = next(c for c in manifest["courses"] if c["key"] == "ads")
        return course, next(f for f in course["files"] if (f["module"], f["filename"]) == (cls.MODULE, cls.FILENAME))

    def setUp(self) -> None:
        import signal

        self.url = tests.moodle_url(self, exclusive=True)
        self.ml = tests.moodlelock()
        manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())
        self.course, self.file = self.find(manifest)
        self.REL = self.file["path"]

        def interrupt(*_: Any) -> None:
            raise KeyboardInterrupt()

        for sig in (signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.signal(sig, interrupt))
        self.php("restore")  # zur Sicherheit (Sicherung ohne Markierung)

    def php(self, action: str, content: Optional[bytes] = None) -> dict[str, Any]:
        """PHP-Helfer aufrufen; SIGTERM/SIGHUP solange zurückhalten (sonst liefe das PHP im Container weiter, während
        das `finally` schon zurückstellt; Skeptiker R18). Das Signal kommt danach an und bricht dann sauber ab."""
        import base64
        import signal

        b64 = base64.b64encode(content).decode() if content is not None else None
        old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGHUP})
        try:
            return self.ml.replace_file(action, self.file["cmid"], self.file["filepath"], self.file["filename"], b64,
                                        env=tests.docker_env())
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, old)

    def test_geaenderte_datei_live(self) -> None:
        before = self.php("status")
        self.assertEqual((before["size"], before["replaced"]), (self.file["size"], False))
        site = MoodleSite(self.url)
        client = MoodleClient(site.url, site.login_password("student1", "ordo-test-PW-1"))
        root = tmpdir(self)
        cdir = root / "Uni" / "ads"
        kw = {"state_dir": root / "state", "versions": root / "versions"}
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                r1 = files.sync_course(client, self.course["id"], cdir, **kw)
                self.assertIn(self.REL, r1["added"])
                original = (cdir / self.REL).read_bytes()
                self.assertEqual(len(original), self.file["size"])
                self.assertEqual(int((cdir / self.REL).stat().st_mtime), before["timemodified"])
                self.ml.write_marker({"cmid": self.file["cmid"], "filepath": self.file["filepath"],
                                      "filename": self.file["filename"]})
                try:
                    info = self.php("replace", self.NEW)
                    self.assertEqual((info["size"], info["replaced"]), (len(self.NEW), True))
                    self.assertGreater(info["timemodified"], before["timemodified"])
                    r2 = files.sync_course(client, self.course["id"], cdir, **kw)
                    mtime2 = int((cdir / self.REL).stat().st_mtime)
                finally:
                    back = self.php("restore")  # immer zurückstellen: Manifest und andere Tests erwarten das Original
                    if not back["replaced"]:
                        self.ml.clear_marker()
                # das Original ist in Moodle wieder genau da: Größe, Zeiten (nicht aus dem eigenen Stand gelesen)
                self.assertEqual({k: back[k] for k in ("size", "timecreated", "timemodified", "replaced")},
                                 {k: before[k] for k in ("size", "timecreated", "timemodified", "replaced")})
                self.assertIsNone(self.ml.read_marker())
                r3 = files.sync_course(client, self.course["id"], cdir, **kw)
        finally:
            client.close()
            site.close()
        # zweiter Lauf: genau diese Datei geändert, alte Fassung gesichert, neue mit dem Datum aus Moodle
        self.assertEqual((r2["added"], r2["downloads"], r2["problems"]), ([], 1, []))
        self.assertEqual([c["path"] for c in r2["changed"]], [self.REL])
        self.assertEqual(Path(r2["changed"][0]["previous"]).read_bytes(), original)
        self.assertTrue(Path(r2["changed"][0]["previous"]).is_relative_to(root / "versions" / "ads"))
        self.assertEqual(mtime2, info["timemodified"])
        # dritter Lauf (nach dem Zurückstellen): wieder geändert, die Datei ist wieder das Original mit altem Datum
        self.assertEqual((r3["added"], r3["downloads"], r3["problems"]), ([], 1, []))
        self.assertEqual([c["path"] for c in r3["changed"]], [self.REL])
        self.assertEqual(Path(r3["changed"][0]["previous"]).read_bytes(), self.NEW)
        self.assertEqual((cdir / self.REL).read_bytes(), original)
        self.assertEqual(int((cdir / self.REL).stat().st_mtime), before["timemodified"])
        self.assertEqual(list(cdir.rglob(".*")), [])
        self.assertNotIn(client.token.token, err.getvalue())


class LiveHealTest(unittest.TestCase):
    """Ein früherer Lauf brach nach dem Ersetzen hart ab (nachgestellt: ersetzen und Markierung stehen lassen). Der
    nächste lesende Live-Test heilt beim Holen der Sperre; danach ist alles wie im Manifest. Die Sperren laufen hier
    über eigene Hilfs-Testfälle, damit dieser Test sie zwischendurch freigeben kann (flock gilt je geöffneter Datei,
    auch im selben Prozess)."""

    def test_heilung_nach_hartem_abbruch(self) -> None:
        manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())
        _course, f = LiveChangeTest.find(manifest)
        ml = tests.moodlelock()

        def php(action: str, content: Optional[bytes] = None) -> dict[str, Any]:
            import base64
            b64 = base64.b64encode(content).decode() if content is not None else None
            return ml.replace_file(action, f["cmid"], f["filepath"], f["filename"], b64, env=tests.docker_env())

        writer = unittest.TestCase()
        tests.moodle_url(writer, exclusive=True)  # Abbruch des „früheren Laufs“ nachstellen
        try:
            ml.write_marker({"cmid": f["cmid"], "filepath": f["filepath"], "filename": f["filename"]})
            php("replace", b"Rest eines abgebrochenen Laufs")
        finally:
            writer.doCleanups()  # Sperre frei, Markierung und Ersetzung bleiben (wie nach SIGKILL)
        try:
            reader = unittest.TestCase()
            tests.lock_test_moodle(reader)  # wie jeder lesende Live-Test: kurz allein → geheilt
            try:
                self.assertIsNone(ml.read_marker())
                status = php("status")
                self.assertEqual((status["size"], status["replaced"]), (f["size"], False))
            finally:
                reader.doCleanups()
        finally:  # falls die Heilung scheitert, Test-Moodle trotzdem zurückstellen
            if ml.read_marker() is not None:
                with ml.Lock(exclusive=True):
                    ml.heal(env=tests.docker_env())


if __name__ == "__main__":
    unittest.main()
