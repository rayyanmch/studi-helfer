"""Helfer-Befehle für Moodle (M3, Weiche Teil 2b, Runde 26): moodle-check, moodle-login, moodle-courses, moodle-logout.

Jeder Befehl läuft wie aus Electron als eigener Prozess (`python -m studi_sync <befehl>`, Eingabe als JSON über
stdin). Schlüsselbund im Unterprozess: dev/moodle/ordo_test_keyring.py (nur „Ordo Moodle“ für localhost, in einer
Datei im Temp-Ordner). Eigener Datenordner je Test. Die Live-Tests brauchen MOODLE_TEST_URL.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import json
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
SERVICE_DIR = HERE.parent
PASSWORD = "ordo-test-PW-1"  # Dummy-Passwort des Test-Moodles (README „Test-Moodle“)


class Helper:
    """Eigener Datenordner (config.json ohne echtes Konto, Zeitplan und Mitteilungen aus, schedule-set) und eigene
    Schlüsselbund-Datei; ruft Befehle als Unterprozess auf."""

    def __init__(self, name: str, moodle: Optional[dict[str, Any]] = None):
        self.root = tests.TEST_ROOT / f"cmd-{name}"
        self.data = self.root / "data"
        self.data.mkdir(parents=True)
        (self.data / "schedule-set").write_text("")
        cfg: dict[str, Any] = {"schedule": {"enabled": False}, "notifications": False,
                               "targetDir": str(self.root / "Uni"), "courses": []}
        if moodle is not None:
            cfg["moodle"] = moodle
        (self.data / "config.json").write_text(json.dumps(cfg))
        self.keyring_file = self.root / "keyring.json"

    def run(self, command: str, stdin: Any = None) -> tuple[int, dict[str, Any], str]:
        env = tests.subprocess_env() | {
            "STUDI_DATA_DIR": str(self.data), "PYTHON_KEYRING_BACKEND": "ordo_test_keyring.FileKeyring",
            "PYTHONPATH": str(SERVICE_DIR / "dev" / "moodle"), "ORDO_TEST_KEYRING_FILE": str(self.keyring_file),
            "PYTHONDONTWRITEBYTECODE": "1"}
        text = stdin if isinstance(stdin, str) else json.dumps(stdin if stdin is not None else {})
        r = subprocess.run([sys.executable, "-B", "-m", "studi_sync", command], cwd=str(SERVICE_DIR), env=env,
                           input=text, capture_output=True, text=True, timeout=120)
        lines = [line for line in r.stdout.splitlines() if line.startswith("{")]
        return r.returncode, json.loads(lines[-1]) if lines else {}, r.stdout + r.stderr

    def keyring(self) -> dict[str, str]:
        try:
            return json.loads(self.keyring_file.read_text())
        except (OSError, ValueError):
            return {}

    def all_text(self) -> str:
        return "\n".join(p.read_text(errors="replace") for p in self.data.rglob("*") if p.is_file())


class CommandOfflineTest(unittest.TestCase):
    """Eingaben, die ohne Moodle abgelehnt werden (kein Netz nötig)."""

    def test_check_ohne_adresse_und_unsicher(self) -> None:
        h = Helper("check-offline")
        cases = [({}, "invalid"), ({"url": ""}, "invalid"), ("{kaputt", "invalid"),
                 ({"url": "http://moodle.example.org"}, "insecure"), ({"url": "a b"}, "not_moodle"),
                 ({"url": "https://user@moodle.example.org"}, "not_moodle")]
        for stdin, code in cases:
            with self.subTest(stdin=stdin):
                rc, out, _ = h.run("moodle-check", stdin)
                self.assertEqual((rc, out.get("type"), out.get("code")), (1, "error", code))

    def test_login_eingaben(self) -> None:
        """Ungültige Eingaben fallen vor jeder Anfrage auf: Adresse ist ein toter Port, liefe der Befehl doch los,
        käme „unreachable“ statt des erwarteten Codes."""
        h = Helper("login-offline")
        dead = "http://localhost:8399"
        for stdin, code in (({"url": dead, "username": "student1"}, "wrong_password"),
                            ({"url": dead, "username": " ", "password": "x"}, "wrong_password"),
                            ({"url": dead, "username": "a", "password": "x\ny"}, "wrong_password"),
                            ({"url": dead, "username": "a", "password": "x\ry"}, "wrong_password"),
                            ({"username": "a", "password": "x"}, "invalid")):
            with self.subTest(stdin=stdin):
                rc, out, text = h.run("moodle-login", stdin)
                self.assertEqual((rc, out.get("code")), (1, code))
                self.assertNotIn('"x', text)
        self.assertEqual(h.keyring(), {})

    def test_kursliste_ohne_konto(self) -> None:
        """Nie angemeldet (kein Block „moodle“): „not_logged_in“ wie bei ILIAS, nicht „Sign-in expired“."""
        rc, out, _ = Helper("courses-ohne-konto").run("moodle-courses")
        self.assertEqual((rc, out.get("code")), (1, "not_logged_in"))

    def test_abmelden_ohne_konto(self) -> None:
        rc, out, _ = Helper("logout-ohne-konto").run("moodle-logout")
        self.assertEqual((rc, out), (0, {"type": "result", "ok": True}))


class CommandRulesTest(unittest.TestCase):
    """Regeln ohne Moodle (im Prozess): Import nur im Befehl, Adressen, Schlüsselbund-Fehler."""

    def test_moodle_nur_im_befehl_importiert(self) -> None:
        """Regel 10: kein Moodle-Import oben in __main__.py oder sync.py (ein Import-Fehler legte sonst in der fertigen
        App alle Befehle lahm); nach dem Laden von __main__ ist kein Moodle-Modul geladen (eigener Prozess)."""
        import ast

        for name in ("__main__.py", "sync.py"):
            tree = ast.parse((SERVICE_DIR / "studi_sync" / name).read_text())
            top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
            mods = [(n.module or "") if isinstance(n, ast.ImportFrom) else ",".join(a.name for a in n.names) for n in top]
            names = [a.name for n in top for a in n.names]
            self.assertFalse([m for m in mods + names if "moodle" in m], name)
        r = subprocess.run([sys.executable, "-B", "-c", "import sys, studi_sync.__main__, studi_sync.sync; "
                            "print([m for m in sys.modules if 'moodle' in m])"],
                           cwd=str(SERVICE_DIR), env=tests.subprocess_env(), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), "[]", r.stderr)

    def test_adresse_muss_speicherbar_sein(self) -> None:
        from studi_sync.common import AppError
        from studi_sync.moodle.account import address_ok as _moodle_address_ok  # seit R29 dort (Helfer und iPad)

        _moodle_address_ok("https://moodle.example.org/lms")
        for url in ("https://moodle.example.org/my", "https://[2001:db8::1]", "https://moodle.example.org/index.php"):
            with self.subTest(url=url):
                with self.assertRaises(AppError) as cm:
                    _moodle_address_ok(url)
                self.assertEqual(cm.exception.code, "unsupported_address")

    def test_schluesselbund_verweigert(self) -> None:
        """Verweigert der Schlüsselbund das Lesen, kommt „keychain“ (wie ILIAS), nicht „internal“."""
        from unittest import mock

        import keyring.errors

        from studi_sync.common import AppError
        from studi_sync.moodle import credentials
        from studi_sync.moodle.run import open_client

        cfg = {"moodle": {"enabled": True, "url": "https://moodle.example.org", "username": "student1",
                          "login": "password"}}

        def locked(*_a: Any) -> Any:
            raise keyring.errors.KeyringLocked("gesperrt")

        with mock.patch.object(credentials, "load_token", locked):
            with self.assertRaises(AppError) as cm:
                open_client(cfg)
        self.assertEqual(cm.exception.code, "keychain")


class FakeMoodle:
    """Schein-Moodle auf 127.0.0.1 (nur für Fälle, die das Test-Moodle nicht kann): öffentliche Konfiguration,
    login/token.php und core_webservice_get_site_info."""

    def __init__(self, wwwroot_path: str = "", **config: Any):
        import http.server
        import threading

        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_a: Any) -> None:
                pass

            def do_POST(self) -> None:  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = self.path.split("?")[0]
                if path.endswith("/lib/ajax/service-nologin.php"):
                    body: Any = [{"error": False, "data": {
                        "wwwroot": owner.url + wwwroot_path, "enablemobilewebservice": 1, "maintenanceenabled": 0,
                        "typeoflogin": 1, "sitename": "Schein-Moodle", **config}}]
                elif path.endswith("/login/token.php"):
                    body = {"token": "f" * 32}
                elif path.endswith("/webservice/rest/server.php"):
                    body = {"userid": 5, "username": "u1"}
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class FakeServerTest(unittest.TestCase):
    """Befehle gegen ein Schein-Moodle (Skeptiker R27: Aufrufstellen der Adressprüfung, Anbieter-Liste, Steuerzeichen,
    Schlüsselbund verweigert das Speichern)."""

    def server(self, wwwroot_path: str = "", **config: Any) -> FakeMoodle:
        fake = FakeMoodle(wwwroot_path, **config)
        self.addCleanup(fake.close)
        return fake

    def test_check_und_login_lehnen_nicht_speicherbare_adresse_ab(self) -> None:
        fake = self.server("/my")  # wwwroot auf „…/my“: Ordo fände den Schlüssel später nicht wieder
        h = Helper("fake-adresse")
        rc, out, _ = h.run("moodle-check", {"url": fake.url})
        self.assertEqual((rc, out.get("code")), (1, "unsupported_address"))
        rc, out, _ = h.run("moodle-login", {"url": fake.url, "username": "u1", "password": "pw-fake"})
        self.assertEqual((rc, out.get("code")), (1, "unsupported_address"))
        self.assertEqual(h.keyring(), {})

    def test_check_robust_und_ohne_steuerzeichen(self) -> None:
        fake = self.server(identityproviders=5, sitename="Ordo\u0007 Test\nMoodle")
        rc, out, _ = Helper("fake-check").run("moodle-check", {"url": fake.url})
        self.assertEqual(rc, 0, out)
        self.assertEqual((out["providers"], out["siteName"]), ([], "Ordo Test Moodle"))
        fake2 = self.server(identityproviders=[{"name": "Uni\u202eSSO"}, {"name": ""}, "x", {"url": "y"}])
        rc, out, _ = Helper("fake-check-2").run("moodle-check", {"url": fake2.url})
        self.assertEqual(out["providers"], ["UniSSO"])

    def test_login_schluesselbund_verweigert(self) -> None:
        """Der Test-Schlüsselbund speichert nur Konten auf „localhost“; 127.0.0.1 lehnt er ab → „keychain“ (wie ILIAS)."""
        fake = self.server()
        h = Helper("fake-keychain")
        rc, out, text = h.run("moodle-login", {"url": fake.url, "username": "u1", "password": "pw-fake"})
        self.assertEqual((rc, out.get("code")), (1, "keychain"), out)
        self.assertNotIn("pw-fake", text)
        self.assertNotIn("f" * 32, text)


class CommandLiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.url = tests.moodle_url(self)
        self.manifest = json.loads((tests.DEV_DIR / "testdata" / "manifest.json").read_text())

    def test_pruefen_anmelden_kurse_abmelden(self) -> None:
        h = Helper("live", moodle={"enabled": True, "url": self.url, "username": "student1", "login": "password"})
        rc, out, _ = h.run("moodle-check", {"url": self.url + "/login/index.php"})
        self.assertEqual(rc, 0, out)
        self.assertEqual((out["url"], out["login"], out["providers"]), (self.url, "password", []))
        self.assertTrue(out["siteName"])

        rc, out, text = h.run("moodle-login", {"url": self.url + "/my/", "username": "student1", "password": PASSWORD})
        self.assertEqual((rc, out), (0, {"type": "result", "ok": True, "url": self.url, "username": "student1",
                                        "login": "password"}))
        stored = json.loads(h.keyring()["student1@localhost:8360"])
        self.assertEqual(sorted(stored), ["password", "token"])  # Passwort nur für die stille Neuanmeldung
        for secret in (stored["token"], PASSWORD):
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, h.all_text())  # nichts im Datenordner (auch nicht in config.json)

        rc, out, text = h.run("moodle-courses")
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(c["id"] for c in out["courses"]),
                         sorted(f"mdl-{c['id']}" for c in self.manifest["courses"]))
        by_id = {c["id"]: c for c in out["courses"]}
        for c in self.manifest["courses"]:
            got = by_id[f"mdl-{c['id']}"]
            self.assertEqual((got["title"], got["refId"], got["semester"]), (c["title"], str(c["id"]), c["semester"]))
        self.assertNotIn(stored["token"], text)

        rc, out, _ = h.run("moodle-logout")
        self.assertEqual((rc, out), (0, {"type": "result", "ok": True}))
        self.assertEqual(h.keyring(), {})
        rc, out, _ = h.run("moodle-courses")
        self.assertEqual((rc, out.get("code")), (1, "token_invalid"))

    def test_echter_kontoname_und_config_unveraendert(self) -> None:
        """Moodle bereinigt den Namen selbst (Großbuchstaben, Leerzeichen): gespeichert und gemeldet wird der echte
        Kontoname aus Moodle, sonst passte der Schlüssel nie zur Konfiguration (Prüfer R26). config.json bleibt."""
        h = Helper("live-name")
        before = (h.data / "config.json").read_bytes()
        rc, out, _ = h.run("moodle-login", {"url": self.url, "username": "STUDENT1", "password": PASSWORD})
        self.assertEqual((rc, out.get("username")), (0, "student1"), out)
        self.assertEqual(sorted(h.keyring()), ["student1@localhost:8360"])
        self.assertEqual((h.data / "config.json").read_bytes(), before)

    def test_abmelden_mit_ungueltigen_angaben_nimmt_config(self) -> None:
        h = Helper("live-logout-ungueltig", moodle={"enabled": True, "url": self.url, "username": "student1",
                                                    "login": "password"})
        for stdin in ({"url": "", "username": ""}, {"url": "x y", "username": " "}):
            with self.subTest(stdin=stdin):  # je Fall neu anmelden, sonst prüfte der zweite nichts (Skeptiker R27)
                self.assertEqual(h.run("moodle-login", {"url": self.url, "username": "student1",
                                                        "password": PASSWORD})[0], 0)
                self.assertTrue(h.keyring())
                rc, out, _ = h.run("moodle-logout", stdin)
                self.assertEqual((rc, out, h.keyring()), (0, {"type": "result", "ok": True}, {}))

    def test_falsches_passwort(self) -> None:
        h = Helper("live-falsch")
        rc, out, text = h.run("moodle-login", {"url": self.url, "username": "student1", "password": "falsch-test"})
        self.assertEqual((rc, out.get("code")), (1, "wrong_password"))
        self.assertEqual(h.keyring(), {})
        self.assertNotIn("falsch-test", text)

    def test_abmelden_mit_angaben(self) -> None:
        h = Helper("live-logout")
        self.assertEqual(h.run("moodle-login", {"url": self.url, "username": "student1", "password": PASSWORD})[0], 0)
        rc, out, _ = h.run("moodle-logout", {"url": self.url, "username": "student1"})
        self.assertEqual((rc, out, h.keyring()), (0, {"type": "result", "ok": True}, {}))


if __name__ == "__main__":
    unittest.main()
