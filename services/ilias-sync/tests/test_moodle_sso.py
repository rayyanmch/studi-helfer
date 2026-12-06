import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

"""Anmeldung über die Seite der Hochschule (SSO, M4): Umleitung prüfen (ohne Moodle) und der ganze Ablauf gegen das
Test-Moodle mit `typeoflogin = 2` (wird unter der Sperre allein kurz umgestellt und immer zurückgestellt; bricht der
Test hart ab, heilt die Markierung den nächsten Lauf). Den Browser im Fenster stellt hier eine requests-Sitzung nach:
Anmeldeformular des Test-Moodles mit dem Dummy-Konto, danach `launch.php` ohne Weiterleitung, die `moodlemobile://`-
Adresse aus dem Location-Header (so leitet Moodle Nicht-iOS-Browser um)."""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

import requests

from studi_sync.common import AppError
from studi_sync.moodle import sso

USER, PASSWORD = "student1", "ordo-test-PW-1"  # Dummy-Konto des Test-Moodles (README „Test-Moodle“)
WWW = "https://moodle.example.org"
PASSPORT = "0123456789abcdef0123456789abcdef"
SITEID = hashlib.md5((WWW + PASSPORT).encode()).hexdigest()
HERE = Path(__file__).resolve().parent


def redirect(payload: str, scheme: str = "moodlemobile") -> str:
    return f"{scheme}://token=" + base64.b64encode(payload.encode()).decode()


class UmleitungTest(unittest.TestCase):
    def code(self, url: Any, www: str = WWW, passport: str = PASSPORT) -> str:
        with self.assertRaises(AppError) as cm:
            sso.parse_redirect(url, www, passport)
        self.assertNotIn("a" * 32, cm.exception.message)  # das Token steht nie im Text
        return cm.exception.code

    def test_gueltig(self) -> None:
        self.assertEqual(sso.parse_redirect(redirect(f"{SITEID}:::{'a' * 32}"), WWW, PASSPORT), ("a" * 32, None))
        self.assertEqual(sso.parse_redirect(redirect(f"{SITEID}:::{'a' * 32}:::{'P' * 64}"), WWW, PASSPORT),
                         ("a" * 32, "P" * 64))

    def test_schreibweisen_der_browser(self) -> None:
        good = redirect(f"{SITEID}:::{'a' * 32}")
        b64 = good.split("token=", 1)[1]
        for variant in (good.replace("moodlemobile", "MoodleMobile"), good + "/", good.rstrip("="),
                        "moodlemobile://token=" + b64.replace("=", "%3D")):
            with self.subTest(variant=variant[:30]):
                self.assertEqual(sso.parse_redirect(variant, WWW, PASSPORT)[0], "a" * 32)

    def test_falsche_umleitungen(self) -> None:
        token = "a" * 32
        cases = {
            "andere Seite": redirect(f"{hashlib.md5((WWW + 'x' + PASSPORT).encode()).hexdigest()}:::{token}"),
            "anderer Passport": redirect(f"{hashlib.md5((WWW + 'f' * 32).encode()).hexdigest()}:::{token}"),
            "anderes Schema": redirect(f"{SITEID}:::{token}", scheme="ordo"),
            "ohne token=": "moodlemobile://code=" + base64.b64encode(f"{SITEID}:::{token}".encode()).decode(),
            "kein base64": "moodlemobile://token=%%%",
            "zu viele Teile": redirect(f"{SITEID}:::{token}:::{'P' * 64}:::x"),
            "nur siteid": redirect(SITEID),
            "Zeichen im Token": redirect(f"{SITEID}:::{token}&x=1"),
            "leeres Token": redirect(f"{SITEID}:::"),
            "Großbuchstaben siteid": redirect(f"{SITEID.upper()}:::{token}"),
            "keine Adresse": None,
            "http-Adresse": "https://moodle.example.org/?token=" + token,
        }
        for name, url in cases.items():
            with self.subTest(name):
                self.assertEqual(self.code(url), "sso_failed")

    def test_startadresse(self) -> None:
        url = sso.launch_url("https://moodle.example.org/lms", PASSPORT)
        self.assertEqual(url, "https://moodle.example.org/lms/admin/tool/mobile/launch.php?service=moodle_mobile_app"
                              f"&passport={PASSPORT}&urlscheme=moodlemobile")
        self.assertRegex(sso.new_passport(), r"^[0-9a-f]{32}$")
        self.assertNotEqual(sso.new_passport(), sso.new_passport())
        self.assertTrue(sso.is_redirect("MOODLEMOBILE://token=x"))
        self.assertFalse(sso.is_redirect("https://moodlemobile.example.org/"))
        self.assertFalse(sso.is_redirect(None))

    def test_finish_prueft_vor_dem_netz(self) -> None:
        """Ungültige Adresse oder Passport: Fehler ohne Anfrage an Moodle (die Netzsperre des Gerüsts fiele sonst auf)."""
        for url, passport, code in ((None, PASSPORT, "invalid"), ("ftp://x", PASSPORT, "invalid"),
                                    (WWW, "kurz", "sso_failed"), (WWW, PASSPORT.upper(), "sso_failed")):
            with self.subTest(url=url, passport=passport), self.assertRaises(AppError) as cm:
                sso.finish(url, passport, redirect(f"{SITEID}:::{'a' * 32}"))
            self.assertEqual(cm.exception.code, code)
        with self.assertRaises(AppError) as cm:
            sso.finish(WWW, PASSPORT, redirect(f"{'0' * 32}:::{'a' * 32}"))
        self.assertEqual(cm.exception.code, "sso_failed")


class StartTest(unittest.TestCase):
    """Prüfer R38: Startadresse und siteid aus der öffentlichen Konfiguration (Seite nachgebaut, ohne Netz)."""

    def start(self, cfg: dict[str, Any]) -> dict[str, Any]:
        from unittest import mock

        class Site:
            def __init__(self, url: str) -> None:
                self.url = "https://moodle.example.org"  # geprüfte Form, wie sie in config.json kommt
                self.config = cfg

            def check_ready(self) -> None:
                pass

            def close(self) -> None:
                pass

        with mock.patch("studi_sync.moodle.client.MoodleSite", Site):
            return sso.start("https://moodle.example.org")

    def test_roher_wwwroot_und_launchurl(self) -> None:
        """Moodle rechnet siteid mit `$CFG->wwwroot` roh („:443“, Großbuchstaben, „/“ am Ende); der umbenannte
        Admin-Ordner steckt in `launchurl`."""
        raw = "https://Moodle.Example.org:443"
        got = self.start({"typeoflogin": 2, "wwwroot": raw, "launchurl": raw + "/moodleadmin/tool/mobile/launch.php"})
        self.assertEqual((got["url"], got["siteRoot"]), ("https://moodle.example.org", raw))
        self.assertTrue(got["launchUrl"].startswith(raw + "/moodleadmin/tool/mobile/launch.php?service=moodle_mobile_app"))
        siteid = hashlib.md5((raw + got["passport"]).encode()).hexdigest()
        url = redirect(f"{siteid}:::{'a' * 32}")
        self.assertEqual(sso.parse_redirect(url, got["siteRoot"], got["passport"])[0], "a" * 32)
        with self.assertRaises(AppError):  # mit der geprüften Form passte es nicht
            sso.parse_redirect(url, got["url"], got["passport"])

    def test_finish_rechnet_mit_rohem_wwwroot(self) -> None:
        from unittest import mock

        from studi_sync.moodle import credentials

        raw, url = "https://Moodle.Example.org:443", "https://moodle.example.org"
        siteid = hashlib.md5((raw + PASSPORT).encode()).hexdigest()

        class Client:
            def __init__(self, *_a: Any, **_k: Any) -> None:
                pass

            def site_info(self) -> dict[str, Any]:
                return {"username": USER}

            def close(self) -> None:
                pass

        self.addCleanup(credentials.delete, url, USER)
        with mock.patch("studi_sync.moodle.client.MoodleClient", Client):
            got = sso.finish(url, PASSPORT, redirect(f"{siteid}:::{'a' * 32}"), site_root=raw)
            self.assertEqual(got, {"url": url, "username": USER, "login": "sso"})
            with self.assertRaises(AppError) as cm:  # ohne den Rohwert passt siteid nicht
                sso.finish(url, PASSPORT, redirect(f"{siteid}:::{'a' * 32}"))
            self.assertEqual(cm.exception.code, "sso_failed")
            with self.assertRaises(AppError):  # Rohwert einer anderen Seite wird nicht genommen
                sso.finish(url, PASSPORT, redirect(f"{hashlib.md5(('https://evil.example.org' + PASSPORT).encode()).hexdigest()}:::{'a' * 32}"),
                           site_root="https://evil.example.org")

    def test_finish_speichert_den_echten_kontonamen(self) -> None:
        """Skeptiker R39: gespeichert wird der Name, den Moodle für das Token meldet (nicht ein fester oder getippter);
        sonst passte der Schlüssel nie zur Konfiguration."""
        from unittest import mock

        from studi_sync.moodle import credentials

        url = "https://moodle.example.org"
        siteid = hashlib.md5((url + PASSPORT).encode()).hexdigest()

        class Client:
            def __init__(self, *_a: Any, **_k: Any) -> None:
                pass

            def site_info(self) -> dict[str, Any]:
                return {"username": "anna.b"}

            def close(self) -> None:
                pass

        self.addCleanup(credentials.delete, url, "anna.b")
        with mock.patch("studi_sync.moodle.client.MoodleClient", Client):
            got = sso.finish(url, PASSPORT, redirect(f"{siteid}:::{'a' * 32}"))
        self.assertEqual(got["username"], "anna.b")
        self.assertIsNotNone(credentials.load_token(url, "anna.b"))
        self.assertIsNone(credentials.load_token(url, USER))

    def test_fremde_angaben_nicht_uebernommen(self) -> None:
        got = self.start({"typeoflogin": 2, "wwwroot": "https://evil.example.org",
                          "launchurl": "https://evil.example.org/admin/tool/mobile/launch.php"})
        self.assertEqual(got["siteRoot"], "https://moodle.example.org")
        self.assertTrue(got["launchUrl"].startswith("https://moodle.example.org/admin/tool/mobile/launch.php?"))
        got = self.start({"typeoflogin": 2, "launchurl": "https://moodle.example.org/admin/tool/mobile/launch.php?x=1"})
        self.assertTrue(got["launchUrl"].startswith("https://moodle.example.org/admin/tool/mobile/launch.php?service="))
        self.assertFalse(sso.root_ok("https://moodle.example.org\n", "https://moodle.example.org"))
        self.assertFalse(sso.root_ok(None, "https://moodle.example.org"))

    def test_app_anmeldung_nicht_erlaubt(self) -> None:
        """launch.php lässt Apps bei `typeoflogin` 1 nur mit OAuth2 herein; sonst gleich ein verständlicher Fehler statt
        einer Moodle-Fehlerseite im Fenster."""
        with self.assertRaises(AppError) as cm:
            self.start({"typeoflogin": 1, "identityproviders": [{"name": "Uni", "url": "https://moodle.example.org/auth/saml2/login.php"}]})
        self.assertEqual(cm.exception.code, "sso_unavailable")
        oauth = {"typeoflogin": 1, "identityproviders": [{"name": "Uni", "url": "https://moodle.example.org/auth/oauth2/login.php?id=1"}]}
        self.assertEqual(self.start(oauth)["url"], "https://moodle.example.org")
        self.assertEqual(self.start({"typeoflogin": "3"})["url"], "https://moodle.example.org")


class Browser:
    """Nachgestellter Browser im Anmeldefenster: folgt Weiterleitungen innerhalb der Seite selbst und hält an, sobald
    Moodle auf moodlemobile:// umleitet (wie will-redirect im Fenster)."""

    def __init__(self) -> None:
        self.s = requests.Session()

    def close(self) -> None:
        self.s.close()

    def walk(self, url: str, data: Any = None) -> tuple[str, requests.Response]:
        method = "POST" if data is not None else "GET"
        for _ in range(10):
            r = self.s.request(method, url, data=data, allow_redirects=False, timeout=60)
            loc = r.headers.get("Location")
            if r.status_code in (301, 302, 303, 307, 308) and loc:
                if sso.is_redirect(loc):
                    return loc, r
                url, method, data = requests.compat.urljoin(url, loc), "GET", None
                continue
            return url, r
        raise AssertionError("zu viele Weiterleitungen")

    def login_via(self, launch: str) -> str:
        url, r = self.walk(launch)
        if sso.is_redirect(url):
            return url  # schon angemeldet
        m = re.search(r'name="logintoken" value="([^"]+)"', r.text)
        assert m, f"kein Anmeldeformular auf {url}"
        got, _ = self.walk(requests.compat.urljoin(url, "/login/index.php"),
                           data={"username": USER, "password": PASSWORD, "logintoken": m.group(1), "anchor": ""})
        return got


class SsoLiveTest(unittest.TestCase):
    """Ganzer Ablauf gegen das Test-Moodle mit `typeoflogin = 2` (nur SSO), frische und schon angemeldete Sitzung."""

    def setUp(self) -> None:
        self.url = tests.moodle_url(self, exclusive=True)
        ml = tests.moodlelock()
        here = Path(ml.__file__).resolve().parent

        def setting(value: str) -> None:
            r = subprocess.run(["bash", str(here / "moodle.sh"), "php", str(here / "php" / "setting.php"),
                                "ORDO_SETTING=typeoflogin", f"ORDO_VALUE={value}"], capture_output=True, text=True,
                               timeout=180, env=tests.docker_env())
            self.assertEqual(r.returncode, 0, r.stderr[-500:])

        ml.write_marker({"scenario": "sso_live"})  # harter Abbruch: der nächste Lauf stellt zurück (heal)

        def restore() -> None:
            setting("1")
            ml.clear_marker()

        self.addCleanup(restore)
        setting("2")

    def test_ablauf(self) -> None:
        from studi_sync.moodle import account, credentials
        from studi_sync.moodle.client import MoodleClient

        self.assertEqual(account.check(self.url)["login"], "sso")
        with self.assertRaises(AppError) as cm:
            account.login(self.url, USER, PASSWORD)
        self.assertEqual(cm.exception.code, "sso_required")  # Passwort-Weg sagt: über die Hochschule

        started = sso.start(self.url)
        self.assertEqual(started["url"], self.url)
        browser = Browser()
        self.addCleanup(browser.close)
        got = browser.login_via(started["launchUrl"])
        self.assertTrue(sso.is_redirect(got), got[:40])
        self.addCleanup(credentials.delete, self.url, USER)
        res = sso.finish(self.url, started["passport"], got, site_root=started["siteRoot"])
        self.assertEqual(res, {"url": self.url, "username": USER, "login": "sso"})
        token = credentials.load_token(self.url, USER)
        self.assertIsNotNone(token)
        self.assertIsNone(credentials.load_password(self.url, USER))  # bei SSO kein Passwort im Schlüsselbund
        self.assertIsNone(token.privatetoken)  # http (Test-Moodle): Moodle gibt kein privates Token
        client = MoodleClient(self.url, token)
        self.addCleanup(client.close)
        self.assertEqual(client.site_info()["username"], USER)

        # schon angemeldet (zweites Öffnen des Fensters): neue Umleitung ohne Formular, neuer Passport
        again = sso.start(self.url)
        got2, _ = browser.walk(again["launchUrl"])
        self.assertTrue(sso.is_redirect(got2))
        self.assertEqual(sso.finish(self.url, again["passport"], got2)["username"], USER)
        # die Umleitung der ersten Anmeldung gehört nicht zum zweiten Passport
        with self.assertRaises(AppError) as cm:
            sso.finish(self.url, again["passport"], got)
        self.assertEqual(cm.exception.code, "sso_failed")

    def test_helfer_befehle(self) -> None:
        """moodle-sso-start und moodle-sso-finish über den Helfer-Prozess (Token nur über stdin, Schlüsselbund als
        Datei des Testgerüsts)."""
        env = tests.subprocess_env() | {
            "PYTHON_KEYRING_BACKEND": "ordo_test_keyring.FileKeyring",
            "ORDO_TEST_KEYRING_FILE": str(tests.TEST_ROOT / "sso-keyring.json"),
            "PYTHONPATH": str(HERE.parent / "dev" / "moodle"),
        }

        def helper(cmd: str, payload: dict[str, Any]) -> dict[str, Any]:
            r = subprocess.run([sys.executable, "-m", "studi_sync", cmd], input=json.dumps(payload), cwd=str(HERE.parent),
                               capture_output=True, text=True, timeout=120, env=env)
            line = [x for x in r.stdout.splitlines() if x.startswith("{")][-1]
            return json.loads(line)

        started = helper("moodle-sso-start", {"url": self.url + "/login/index.php"})
        self.assertEqual((started["type"], started["url"]), ("result", self.url))
        browser = Browser()
        self.addCleanup(browser.close)
        got = browser.login_via(started["launchUrl"])
        done = helper("moodle-sso-finish", {"url": started["url"], "siteRoot": started["siteRoot"],
                                            "passport": started["passport"], "redirect": got})
        self.assertEqual((done["type"], done["username"], done["login"]), ("result", USER, "sso"))
        stored = json.loads((tests.TEST_ROOT / "sso-keyring.json").read_text())
        self.assertEqual(list(stored), [f"{USER}@localhost:8360"])
        self.assertNotIn("password", json.loads(stored[f"{USER}@localhost:8360"]))
        bad = helper("moodle-sso-finish", {"url": started["url"], "passport": "f" * 32, "redirect": got})
        self.assertEqual((bad["type"], bad["code"]), ("error", "sso_failed"))
        self.assertNotIn(got.split("token=", 1)[1][:20], json.dumps(bad))
        os.unlink(tests.TEST_ROOT / "sso-keyring.json")


class SsoTokenAblaufTest(unittest.TestCase):
    """Abgelaufenes oder widerrufenes Token bei SSO (M4): keine stille Neuanmeldung (es gibt kein Passwort), sondern
    Status `login` bzw. `moodleLogin` im Abruf, die App sagt „Your Moodle sign-in has expired. Please sign in again“.
    Bei Passwort-Konten holt `open_client` das Token still neu (test_gaps_r27 MoodleZugangTest, test_moodle_client)."""

    def test_sso_konto_ohne_neuanmeldung(self) -> None:
        from studi_sync.moodle import credentials
        from studi_sync.moodle import run as mrun
        from studi_sync.moodle.client import MoodleToken

        url = "http://localhost:8360"
        credentials.save(url, USER, MoodleToken("0" * 32))
        self.addCleanup(credentials.delete, url, USER)
        client = mrun.open_client({"moodle": {"url": url, "username": USER, "login": "sso"}})
        self.addCleanup(client.close)
        self.assertIsNone(client.relogin)

    def test_abgelaufen_live(self) -> None:
        from unittest import mock

        from studi_sync.moodle import credentials
        from studi_sync.moodle import run as mrun
        from studi_sync.moodle.client import MoodleToken

        url = tests.moodle_url(self)
        credentials.save(url, USER, MoodleToken("0" * 32))  # ungültiges Token wie nach Ablauf (Moodle löscht es dann)
        self.addCleanup(credentials.delete, url, USER)
        course = {"id": "mdl-98", "source": "moodle", "kind": "crs", "refId": "98", "title": "AlgoDat", "folder": "AlgoDat",
                  "selected": True}
        built: list[Any] = []
        with mock.patch.object(mrun, "MoodleSite", lambda *a, **k: built.append(a)):
            client = mrun.open_client({"moodle": {"url": url, "username": USER, "login": "sso"}})
            try:
                record = mrun.run_once(client, [course], tests.TEST_ROOT / "r38-sso-ablauf", write=False)
            finally:
                client.close()
        self.assertEqual(record["status"], "login")
        self.assertEqual(built, [])  # keine Anmeldung mit Passwort versucht
        from studi_sync import sync

        self.assertEqual(sync.run_notice("error", [], {"mdl-98": {"status": "error"}}, True),
                         "Your Moodle sign-in has expired. Please sign in again in Ordo.")


if __name__ == "__main__":
    unittest.main()
