"""Prüft das Testgerüst selbst: Datenordner, Zuhause, Schlüsselbund, Netzsperre, Pflicht-Import, Syntax bis 3.13."""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import ast
import json
import os
import shutil
import socket
import subprocess
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import keyring

from studi_sync import common

ROOT = Path(__file__).resolve().parents[1]  # services/ilias-sync
PY313 = shutil.which("python3.13") or "/opt/homebrew/bin/python3.13"


class Blocked:
    """Erwartete Sperren: zählen nicht als unerwartete Zugriffe am Ende des Laufs."""

    def __enter__(self) -> None:
        self.start = len(tests.BLOCKED)

    def __exit__(self, *exc: object) -> None:
        del tests.BLOCKED[self.start:]


class HarnessTest(unittest.TestCase):
    def test_datenordner_und_zuhause_sind_temp(self) -> None:
        root = str(tests.TEST_ROOT.resolve())
        self.assertTrue(str(common.DATA_DIR.resolve()).startswith(root))
        self.assertNotEqual(common.DATA_DIR.resolve(), tests.REAL_DATA.resolve())
        self.assertTrue(str(Path.home().resolve()).startswith(root))
        from studi_sync.appapi import store
        self.assertTrue(str(store.DEFAULT_TARGET.resolve()).startswith(root))  # nie ~/Uni
        cfg = json.loads((common.DATA_DIR / "config.json").read_text())
        self.assertFalse(cfg["schedule"]["enabled"])
        self.assertFalse(cfg["notifications"])
        self.assertNotIn("username", cfg)
        self.assertTrue((common.DATA_DIR / "schedule-set").exists())

    def test_schluesselbund_im_speicher(self) -> None:
        self.assertIsInstance(keyring.get_keyring(), tests.MemoryKeyring)
        keyring.set_password("Ordo Moodle", "student1@localhost", "dummy")
        self.assertEqual(tests.KEYRING.items[("Ordo Moodle", "student1@localhost")], "dummy")
        keyring.delete_password("Ordo Moodle", "student1@localhost")
        self.assertIsNone(keyring.get_password(common.KEYCHAIN_SERVICE, "irgendwer"))

    def test_netz_gesperrt(self) -> None:
        with Blocked():
            with self.assertRaises(tests.NetworkBlocked):
                socket.create_connection(("192.0.2.1", 443), timeout=1)  # TEST-NET-1
            with self.assertRaises(tests.NetworkBlocked):
                socket.getaddrinfo("example.org", 443)
            with self.assertRaises(tests.NetworkBlocked):
                socket.gethostbyname("example.org")
            with self.assertRaises(tests.NetworkBlocked):
                socket.gethostbyname_ex("example.org")
            with self.assertRaises(tests.NetworkBlocked):
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("192.0.2.1", 53))
            with self.assertRaises(tests.NetworkBlocked):
                socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).connect(str(Path.home() / "docker.sock"))

    def test_proxy_fuehrt_ins_leere(self) -> None:
        """HTTP-Clients gehen über den toten Proxy 127.0.0.1:9 (auch ein lokaler/macOS-Proxy würde so umgangen)."""
        with self.assertRaises((urllib.error.URLError, OSError)):
            urllib.request.urlopen("https://example.org/", timeout=2)
        import requests
        with self.assertRaises(requests.exceptions.RequestException):
            requests.get("https://example.org/", timeout=2)

    def test_sperre_wird_nicht_verschluckt(self) -> None:
        with Blocked():
            caught_by_except_exception = False
            try:
                try:
                    socket.getaddrinfo("example.org", 443)
                except Exception:  # noqa: BLE001 – so fängt der Helfer Fehler oft ab
                    caught_by_except_exception = True
            except tests.NetworkBlocked:
                pass
            self.assertFalse(caught_by_except_exception)

    def test_localhost_erlaubt(self) -> None:
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(8)  # mit 1 wurde die zweite Verbindung ohne accept() manchmal zurückgesetzt (wackelte)
        port = server.getsockname()[1]
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            socket.create_connection(("localhost", port), timeout=1).close()
        finally:
            server.close()

    def test_verschluckte_sperre_laesst_den_lauf_scheitern(self) -> None:
        """Fängt Code einen gesperrten Zugriff doch ab (except BaseException), endet der Lauf trotzdem mit Exit 1."""
        code = ("import tests, socket\ntry:\n    socket.getaddrinfo('example.org', 80)\nexcept BaseException:\n    pass\n")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(ROOT),
                           env=tests.subprocess_env(), timeout=60)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("unerwartete gesperrte Netzzugriffe", r.stderr)

    def test_unterprozesse_erben_den_schutz(self) -> None:
        code = ("import os, json, pathlib, keyring; print(json.dumps({'data': os.environ.get('STUDI_DATA_DIR'), "
                "'home': str(pathlib.Path.home()), 'proxy': os.environ.get('HTTPS_PROXY'), "
                "'keyring': type(keyring.get_keyring()).__module__}))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=tests.subprocess_env(), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        root = str(tests.TEST_ROOT)
        self.assertTrue(got["data"].startswith(root))
        self.assertTrue(got["home"].startswith(root))
        self.assertEqual(got["proxy"], tests.DEAD_PROXY)
        self.assertEqual(got["keyring"], "keyring.backends.null")

    def test_jedes_testmodul_laedt_zuerst_das_geruest(self) -> None:
        """Sonst liefe ein Modul, das vor den anderen geladen wird, ohne Schutz (discover lädt alphabetisch)."""
        for f in sorted((ROOT / "tests").glob("test_*.py")):
            tree = ast.parse(f.read_text())
            body = [n for n in tree.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
            first = body[0] if body else None
            with self.subTest(f=f.name):
                self.assertTrue(isinstance(first, ast.Import) and [a.name for a in first.names] == ["tests"],
                                "erste Anweisung muss `import tests` sein")

    def test_syntax_python_313(self) -> None:
        """Actions baut den Helfer mit Python 3.13: mit einem echten 3.13 übersetzen (ast mit feature_version reicht
        nicht, es lässt z. B. `lazy import` aus 3.15 durch)."""
        self.assertTrue(Path(PY313).exists(), "python3.13 fehlt: brew install python@3.13")
        files = sorted({*ROOT.glob("tests/**/*.py"), *ROOT.glob("dev/moodle/**/*.py"), *ROOT.glob("studi_sync/**/*.py")})
        code = ("import sys\nbad = []\nfor p in sys.argv[1:]:\n    try:\n        compile(open(p, encoding='utf-8').read(), p, 'exec')\n"
                "    except SyntaxError as e:\n        bad.append(f'{p}:{e.lineno}: {e.msg}')\nprint('\\n'.join(bad))\nsys.exit(1 if bad else 0)")
        r = subprocess.run([PY313, "-I", "-c", code, *map(str, files)], capture_output=True, text=True, timeout=120,
                           env=tests.subprocess_env())
        self.assertEqual(r.returncode, 0, f"Syntax nicht 3.13-tauglich:\n{r.stdout}{r.stderr}")
        self.assertGreater(len(files), 30)


if __name__ == "__main__":
    unittest.main()
