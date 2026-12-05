"""Moodle-Verbindung: öffentliche Konfiguration, Anmeldung per Passwort, Aufrufe, Fehler (studi_sync/moodle/client.py).

Offline gegen die aufgenommenen Fixtures (eine nachgebaute requests-Sitzung liefert sie aus), dazu live gegen das
Test-Moodle (MOODLE_TEST_URL, Dummy-Zugang aus moodle.sh).
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import contextlib
import io
import json
import unittest
from pathlib import Path
from typing import Any, Optional

from studi_sync.common import AppError
from studi_sync.moodle import client, credentials
from studi_sync.moodle.client import MoodleClient, MoodleSite, MoodleToken

FIX = Path(__file__).resolve().parent / "fixtures" / "moodle"
BASE = json.loads((FIX / "manifest.json").read_text())["wwwroot"].rstrip("/")
DUMMY_TOKEN = "abcdef0123456789abcdef0123456789"  # erkennbar ausgedacht, nur für Leck-Prüfungen


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIX / f"{name}.json").read_text())


class FakeResponse:
    def __init__(self, fx: dict[str, Any]):
        self.status_code = fx["status"]
        self.headers = {"Content-Type": fx["contentType"]}
        self._response = fx["response"]

    def json(self) -> Any:
        if isinstance(self._response, dict) and "_raw_bytes" in self._response:
            raise ValueError("kein JSON")
        return self._response


class FakeSession:
    """Liefert Fixtures je Endpunkt. `scenario` wählt z. B. „scenario_mobile_disabled“; `tokens` zählt Aufrufe."""

    def __init__(self, scenario: Optional[str] = None, good_tokens: tuple[str, ...] = ("<redacted>", DUMMY_TOKEN)):
        self.scenario = scenario
        self.good_tokens = good_tokens
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.headers: dict[str, str] = {}

    def _name(self, base: str) -> str:
        return f"{self.scenario}_{base}" if self.scenario else base

    def post(self, url: str, data: Optional[dict[str, Any]] = None, json: Any = None, timeout: Any = None,
             allow_redirects: bool = True) -> FakeResponse:
        assert url.startswith(BASE + "/"), url
        assert allow_redirects is False, "POST mit Passwort/Token darf keiner Weiterleitung folgen"
        assert "moodlemobile" not in " ".join(self.headers.values()).lower()
        path = url[len(BASE) + 1:]
        self.calls.append((path, dict(data or {})))
        if path.startswith("lib/ajax/service-nologin.php"):
            return FakeResponse(fixture(self._name("public_config")))
        if path == "login/token.php":
            if (data or {}).get("password") == "falsch":
                return FakeResponse(fixture("token_wrong_password"))
            return FakeResponse(fixture(self._name("token") if self.scenario else "token_ok"))
        if path == "webservice/rest/server.php":
            assert "wstoken" in (data or {}) and "wstoken" not in url  # Token nur im Körper
            # fest hier, nicht aus client.WS_SETTINGS (sonst prüfte sich der Test selbst)
            for k, v in {"moodlewsrestformat": "json", "moodlewssettingfilter": "true", "moodlewssettingfileurl": "true"}.items():
                assert data.get(k) == v, f"{k} fehlt"  # JSON, Filter (multilang), Datei-Adressen
            if data["wstoken"] not in self.good_tokens:
                return FakeResponse(fixture("error_invalid_token"))
            if data["wsfunction"] == "core_webservice_get_site_info":
                return FakeResponse(fixture(self._name("site_info")))
        raise AssertionError(f"kein Fixture für {path} {data}")


class NormalizeTest(unittest.TestCase):
    def test_adressen(self) -> None:
        ok = {
            "moodle.example.org": "https://moodle.example.org",
            " https://moodle.example.org/ ": "https://moodle.example.org",
            "https://moodle.example.org/login/index.php": "https://moodle.example.org",
            "https://example.org/moodle/my/": "https://example.org/moodle",
            "https://example.org/moodle/?redirect=0": "https://example.org/moodle",
            "http://localhost:8360": "http://localhost:8360",
        }
        for text, want in ok.items():
            with self.subTest(text=text):
                self.assertEqual(client.normalize_url(text), want)
        # bekanntes IDNA-Beispiel: „bücher“ → „xn--bcher-kva“
        self.assertEqual(client.normalize_url("https://Bücher.example/moodle"), "https://xn--bcher-kva.example/moodle")
        self.assertEqual(client.normalize_url("https://MOODLE.Example.org:443/"), "https://moodle.example.org")
        self.assertEqual(client.normalize_url("https://moodle.example.org:8443"), "https://moodle.example.org:8443")
        self.assertEqual(client.normalize_url("http://[::1]:8360"), "http://[::1]:8360")
        for text, code in (("", "not_moodle"), ("ftp://moodle.example.org", "not_moodle"),
                           ("http://moodle.example.org", "insecure"), ("http://192.168.1.5/moodle", "insecure"),
                           ("http://evil.example\\@localhost:8360", "not_moodle"),       # Backslash-Trick
                           ("https://student1:geheim@moodle.example.org", "not_moodle"),  # Zugang in der Adresse
                           ("https://moodle.example.org\uff03@localhost", "not_moodle"),
                           ("[::1", "not_moodle"), ("javascript:alert(1)", "not_moodle"), ("https:///", "not_moodle"),
                           ("https://exa mple.org", "not_moodle"), ("https://-bad-.example", "not_moodle")):
            with self.subTest(text=text), self.assertRaises(AppError) as cm:
                client.normalize_url(text)
            self.assertEqual(cm.exception.code, code)

    def test_flatten(self) -> None:
        self.assertEqual(client.flatten({"courseids": [5, 7], "events": {"courseids": [5]}, "options": {"userevents": False},
                                         "classification": "past", "skip": None}),
                         {"courseids[0]": "5", "courseids[1]": "7", "events[courseids][0]": "5",
                          "options[userevents]": "0", "classification": "past"})


class OfflineTest(unittest.TestCase):
    def site(self, scenario: Optional[str] = None) -> MoodleSite:
        return MoodleSite(BASE, session=FakeSession(scenario))  # type: ignore[arg-type]

    def assertCode(self, code: str, fn: Any, *args: Any) -> None:
        with self.assertRaises(AppError) as cm:
            fn(*args)
        self.assertEqual(cm.exception.code, code)
        self.assertTrue(cm.exception.message and cm.exception.message.isascii())  # englischer Text für die Oberfläche

    def test_oeffentliche_konfiguration(self) -> None:
        site = self.site()
        cfg = site.public_config()
        self.assertEqual(site.url, BASE)
        self.assertEqual(cfg["enablemobilewebservice"], 1)
        self.assertEqual(site.login_kind(), "password")
        site.check_ready()

    def test_anmeldung(self) -> None:
        token = self.site().login_password("student1", "egal")
        self.assertEqual(token.token, "<redacted>")  # Fixture: Token ersetzt
        self.assertCode("wrong_password", self.site().login_password, "student1", "falsch")

    def test_app_dienst_aus(self) -> None:
        self.assertCode("mobile_disabled", self.site("scenario_mobile_disabled").check_ready)
        self.assertCode("mobile_disabled", self.site("scenario_mobile_disabled").login_password, "student1", "x")

    def test_wartung(self) -> None:
        self.assertCode("maintenance", self.site("scenario_maintenance_ui").check_ready)
        self.assertCode("maintenance", self.site("scenario_maintenance_cli").public_config)  # HTML mit 503

    def test_nur_sso(self) -> None:
        site = self.site("scenario_sso_only")
        site.public_config()
        self.assertEqual(site.login_kind(), "sso")
        self.assertCode("sso_required", site.login_password, "student1", "x")

    def test_aufruf(self) -> None:
        mc = MoodleClient(BASE, MoodleToken("<redacted>"), session=FakeSession())  # type: ignore[arg-type]
        info = mc.site_info()
        self.assertEqual(info["username"], "student1")

    def test_fehler_im_aufruf(self) -> None:
        mc = MoodleClient(BASE, MoodleToken("<redacted>"), session=FakeSession("scenario_maintenance_ui"))  # type: ignore[arg-type]
        self.assertCode("maintenance", mc.site_info)
        bad = MoodleClient(BASE, MoodleToken("schlecht"), session=FakeSession())  # type: ignore[arg-type]
        self.assertCode("token_invalid", bad.site_info)

    def test_neu_anmelden_genau_einmal(self) -> None:
        relogins: list[int] = []

        def relogin_ok() -> MoodleToken:
            relogins.append(1)
            return MoodleToken("<redacted>")

        session = FakeSession()
        mc = MoodleClient(BASE, MoodleToken("abgelaufen"), session=session, relogin=relogin_ok)  # type: ignore[arg-type]
        self.assertEqual(mc.site_info()["username"], "student1")
        self.assertEqual(len(relogins), 1)
        self.assertEqual(mc.token.token, "<redacted>")

        def relogin_still_bad() -> MoodleToken:
            relogins.append(1)
            return MoodleToken("immer-noch-schlecht")

        relogins.clear()
        mc = MoodleClient(BASE, MoodleToken("abgelaufen"), session=FakeSession(), relogin=relogin_still_bad)  # type: ignore[arg-type]
        self.assertCode("token_invalid", mc.site_info)
        self.assertEqual(len(relogins), 1)  # keine Schleife

    def test_accessexception_bei_ausgeschaltetem_dienst(self) -> None:
        """accessexception (Dienst aus) führt zu einem Neuanmeldeversuch; der meldet den wahren Grund."""
        site = self.site("scenario_mobile_disabled")
        mc = MoodleClient(BASE, MoodleToken("<redacted>"), session=FakeSession("scenario_mobile_disabled"),  # type: ignore[arg-type]
                          relogin=lambda: site.login_password("student1", "x"))
        self.assertCode("mobile_disabled", mc.site_info)

    def test_token_nie_in_ausgaben(self) -> None:
        token = MoodleToken(DUMMY_TOKEN, "privat-" + DUMMY_TOKEN)
        self.assertNotIn(DUMMY_TOKEN, repr(token) + str(token) + f"{token}")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cases = ((None, ()), ("scenario_maintenance_ui", (DUMMY_TOKEN,)), ("scenario_mobile_disabled", (DUMMY_TOKEN,)),
                     ("scenario_maintenance_cli", (DUMMY_TOKEN,)))
            for scenario, good in cases:
                mc = MoodleClient(BASE, MoodleToken(DUMMY_TOKEN), session=FakeSession(scenario, good_tokens=good))  # type: ignore[arg-type]
                with self.assertRaises(AppError) as cm:
                    mc.site_info()
                self.assertNotIn(DUMMY_TOKEN, cm.exception.message + repr(cm.exception))
            self.assertIn("errorcode", err.getvalue())  # die Szenarien liefen wirklich (Log mit Code)
        self.assertNotIn(DUMMY_TOKEN, err.getvalue())

    def test_unsichere_wwwroot(self) -> None:
        """Zeigt die öffentliche Konfiguration auf einen anderen Host (hier http), wird nicht angemeldet."""
        class HttpSession(FakeSession):
            def post(self, url: str, data: Any = None, json: Any = None, timeout: Any = None,
                     allow_redirects: bool = True) -> FakeResponse:
                resp = super().post(url, data, json, timeout, allow_redirects)
                if url.endswith("tool_mobile_get_public_config"):
                    body = [dict(resp._response[0], data=dict(resp._response[0]["data"], wwwroot="http://moodle.example.org"))]
                    resp._response = body
                return resp
        site = MoodleSite(BASE, session=HttpSession())  # type: ignore[arg-type]
        self.assertCode("wrong_address", site.public_config)


def transport(status: int) -> FakeResponse:
    """Transportfall ohne Moodle-Inhalt (Weiterleitung, Serverfehler, leere Antwort) – keine Moodle-Antwort."""
    return FakeResponse({"status": status, "contentType": "text/html", "response": {"_raw_bytes": 0}})


class HardeningTest(unittest.TestCase):
    def assertCode(self, code: str, fn: Any, *args: Any) -> None:
        with self.assertRaises(AppError) as cm:
            fn(*args)
        self.assertEqual(cm.exception.code, code)

    def site_with_wwwroot(self, entered: str, wwwroot: str) -> MoodleSite:
        class S(FakeSession):
            def post(self, url: str, data: Any = None, json: Any = None, timeout: Any = None,
                     allow_redirects: bool = True) -> FakeResponse:
                url = url.replace(entered, BASE, 1)
                resp = super().post(url, data, json, timeout, allow_redirects)
                if "tool_mobile_get_public_config" in url:
                    first = dict(resp._response[0])
                    first["data"] = dict(first["data"], wwwroot=wwwroot)
                    resp._response = [first]
                return resp
        return MoodleSite(entered, session=S())  # type: ignore[arg-type]

    def test_wwwroot_nur_derselbe_host(self) -> None:
        self.assertCode("wrong_address", self.site_with_wwwroot("https://moodle.example.org", "https://evil.example").public_config)
        self.assertCode("insecure", self.site_with_wwwroot("https://moodle.example.org", "http://moodle.example.org").public_config)
        # https eingetippt, wwwroot zeigt auf http://localhost: anderer Host → abgelehnt (nicht die localhost-Ausnahme)
        self.assertCode("wrong_address", self.site_with_wwwroot("https://moodle.example.org", "http://localhost").public_config)
        self.assertCode("not_moodle", self.site_with_wwwroot("https://moodle.example.org", "http://attacker.example\\@moodle.example.org").public_config)
        site = self.site_with_wwwroot("https://moodle.example.org", "https://moodle.example.org/moodle/")
        site.public_config()
        self.assertEqual(site.url, "https://moodle.example.org/moodle")  # anderer Pfad ist erlaubt

    def test_keine_weiterleitung_und_serverfehler(self) -> None:
        for status, code in ((307, "not_moodle"), (308, "not_moodle"), (302, "not_moodle"), (500, "moodle_down"),
                             (502, "moodle_down"), (403, "mobile_disabled"), (503, "maintenance"), (200, "moodle_down")):
            class S(FakeSession):
                def post(self, url: str, data: Any = None, json: Any = None, timeout: Any = None,
                         allow_redirects: bool = True) -> FakeResponse:
                    assert allow_redirects is False
                    return transport(status)
            with self.subTest(status=status):
                mc = MoodleClient(BASE, MoodleToken("x"), session=S())  # type: ignore[arg-type]
                self.assertCode(code, mc.site_info)
        class Empty(FakeSession):
            def post(self, *a: Any, **k: Any) -> FakeResponse:
                return transport(200)
        self.assertCode("not_moodle", MoodleSite(BASE, session=Empty()).public_config)  # type: ignore[arg-type]

    def test_neu_anmelden_hoechstens_einmal_je_client(self) -> None:
        attempts: list[int] = []

        def relogin_wrong_password() -> MoodleToken:
            attempts.append(1)
            raise AppError("wrong_password", client.MSG_WRONG_PASSWORD)

        mc = MoodleClient(BASE, MoodleToken("abgelaufen"), session=FakeSession(), relogin=relogin_wrong_password)  # type: ignore[arg-type]
        for _ in range(3):
            with self.assertRaises(AppError):
                mc.site_info()
        self.assertEqual(len(attempts), 1)  # keine weiteren Passwort-Versuche (Kontosperre)

    def test_accessexception_nach_neuanmeldung_ist_verweigert(self) -> None:
        """Dienst an, Neuanmeldung klappt, Aufruf bleibt verweigert → access_denied (nicht „Sign-in expired“)."""
        class Denied(FakeSession):
            def post(self, url: str, data: Any = None, json: Any = None, timeout: Any = None,
                     allow_redirects: bool = True) -> FakeResponse:
                if url.endswith("server.php"):
                    return FakeResponse(fixture("scenario_mobile_disabled_site_info"))  # aufgenommene accessexception
                return super().post(url, data, json, timeout, allow_redirects)  # öffentliche Konfiguration: Dienst an
        mc = MoodleClient(BASE, MoodleToken("x"), session=Denied(), relogin=lambda: MoodleToken("y"))  # type: ignore[arg-type]
        self.assertCode("access_denied", mc.site_info)
        sso = MoodleClient(BASE, MoodleToken("x"), session=Denied())  # type: ignore[arg-type]
        self.assertCode("token_invalid", sso.site_info)  # SSO ohne Neuanmeldung: Dienst an → Token abgelaufen

    def test_sso_ohne_neuanmeldung_bei_dienst_aus(self) -> None:
        mc = MoodleClient(BASE, MoodleToken("<redacted>"), session=FakeSession("scenario_mobile_disabled"))  # type: ignore[arg-type]
        self.assertCode("mobile_disabled", mc.site_info)

    def test_codes_die_eine_handlung_verlangen(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            for errorcode, code in (("passwordisexpired", "password_expired"), ("wsaccessuserexpired", "password_expired"),
                                    ("usernotconfirmed", "account_unconfirmed"), ("restoredaccountresetpassword", "password_reset_needed"),
                                    ("wsaccessusersuspended", "account_suspended"), ("sitepolicynotagreed", "policy_not_accepted"),
                                    ("noguest", "guest_not_allowed"), ("irgendwas", "moodle_error")):
                with self.subTest(errorcode=errorcode):
                    e = client._error(errorcode, "test")
                    self.assertEqual(e.code, code)
                    self.assertTrue(e.message.isascii())

    def test_ohne_anmeldeformular_ist_es_sso(self) -> None:
        site = MoodleSite(BASE, session=FakeSession())  # type: ignore[arg-type]
        site.public_config()
        site.config = dict(site.config, showloginform=0)
        self.assertEqual(site.login_kind(), "sso")

    def test_user_agent_ohne_moodlemobile(self) -> None:
        s = client._session(None)
        self.assertNotIn("moodlemobile", s.headers["User-Agent"].lower())
        s.close()


class CredentialsTest(unittest.TestCase):
    def test_eigener_dienst_im_speicher(self) -> None:
        url = "https://moodle.example.org"
        credentials.save(url, "Student1", MoodleToken(DUMMY_TOKEN, "p"), password="pw")
        self.assertIn(("Ordo Moodle", "student1@moodle.example.org"), tests.KEYRING.items)  # Name klein
        self.assertEqual(credentials.load_token(url, "student1"), MoodleToken(DUMMY_TOKEN, "p"))
        self.assertEqual(credentials.load_password(url, "student1"), "pw")
        credentials.save(url, "student1", MoodleToken(DUMMY_TOKEN))  # SSO: ohne Passwort
        self.assertIsNone(credentials.load_password(url, "student1"))
        credentials.delete(url, "student1")
        credentials.delete(url, "student1")  # zweimal ist kein Fehler
        self.assertIsNone(credentials.load_token(url, "student1"))
        self.assertFalse([k for k in tests.KEYRING.items if k[0] == "Studi-Helfer ILIAS"])

    def test_mehrere_seiten_auf_einem_host(self) -> None:
        credentials.save("https://moodle.uni.example/ws2324", "s", MoodleToken("alt"))
        credentials.save("https://moodle.uni.example/aktuell", "s", MoodleToken("neu"))
        credentials.save("https://moodle.uni.example:8443", "s", MoodleToken("port"))
        self.assertEqual(credentials.load_token("https://moodle.uni.example/ws2324/", "s"), MoodleToken("alt"))
        self.assertEqual(credentials.load_token("https://moodle.uni.example/aktuell", "s"), MoodleToken("neu"))
        self.assertEqual(credentials.load_token("https://moodle.uni.example:8443", "s"), MoodleToken("port"))
        for u in ("https://moodle.uni.example/ws2324", "https://moodle.uni.example/aktuell", "https://moodle.uni.example:8443"):
            credentials.delete(u, "s")


class LiveTest(unittest.TestCase):
    """Gegen das laufende Test-Moodle (nur localhost, Dummy-Zugang student1)."""

    def setUp(self) -> None:
        self.url = tests.moodle_url(self)

    def test_anmelden_und_konto(self) -> None:
        site = MoodleSite(self.url)
        site.public_config()
        self.assertEqual(site.url, self.url)
        token = site.login_password("student1", "ordo-test-PW-1")
        self.assertEqual(len(token.token), 32)
        self.assertIsNone(token.privatetoken)  # nur HTTP im Test-Moodle
        mc = MoodleClient(site.url, token)
        info = mc.site_info()
        mc.close()
        site.close()
        self.assertEqual(info["username"], "student1")
        self.assertIn("core_course_get_contents", {f["name"] for f in info["functions"]})

    def test_falsches_passwort_und_token(self) -> None:
        site = MoodleSite(self.url)
        with self.assertRaises(AppError) as cm:
            site.login_password("student1", "falsch")
        self.assertEqual(cm.exception.code, "wrong_password")
        mc = MoodleClient(site.url, MoodleToken("0" * 32))
        with self.assertRaises(AppError) as cm:
            mc.site_info()
        mc.close()
        site.close()
        self.assertEqual(cm.exception.code, "token_invalid")

    def test_nicht_erreichbar(self) -> None:
        site = MoodleSite("http://localhost:9")
        with self.assertRaises(AppError) as cm:
            site.public_config()
        site.close()
        self.assertEqual(cm.exception.code, "unreachable")


if __name__ == "__main__":
    unittest.main()
