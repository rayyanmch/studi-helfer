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
        for bad in ("../x", "/abs", "a//b", "a/./b", " a", "a.", "a\\b", "a:b", "U\u0308bung", "a\u202eb"):
            with self.subTest(bad=bad):
                self.assertFalse(files.rel_ok(bad))

    def test_kaputter_stand_wird_ignoriert(self) -> None:
        d = tmpdir(self)
        (d / "s.json").write_text(json.dumps({"version": 1, "course": 3, "sections": {"1": "../x", "2": "Gut"},
                                              "files": [{"cmid": 1, "filepath": "/", "filename": "a", "path": "../../etc/a"},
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
        calls = {"n": 0}

        def cancelled() -> bool:
            calls["n"] += 1
            return calls["n"] > 3

        r = self.run_sync(cancelled=cancelled)
        self.assertTrue(r["cancelled"])
        self.assertEqual(len(r["added"]), 3)
        r2 = self.run_sync()  # danach holt der nächste Lauf den Rest
        self.assertEqual(len(r2["added"]), len(self.c["files"]) - 3)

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


if __name__ == "__main__":
    unittest.main()
