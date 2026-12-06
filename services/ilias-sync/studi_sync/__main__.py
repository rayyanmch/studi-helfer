"""Kommandozeile des Hintergrundteils. Jede Ausgabe ist eine JSON-Zeile.

    login --username KENNUNG     Passwort kommt als erste Zeile über stdin, nie als Argument.
                                 Prüft den Login bei ILIAS und legt das Passwort im Schlüsselbund ab.
    logout --username KENNUNG    Entfernt den Schlüsselbund-Eintrag.
    has-credentials --username K Gibt es einen Schlüsselbund-Eintrag?
    courses [--dump]             Meldet sich an und listet die eigenen Kurse und Gruppen.
    deadlines                    Fristen/Termine aus dem ILIAS-Kalender holen (→ deadlines.json),
                                 danach Übungsblätter per Regeln auswerten (→ sheet-deadlines.json).
    sheet-deadlines              Nur Übungsblätter per Regeln auswerten (lokal, ohne Netz).
    calendars                    Zusätzliche Kalender (iCal-Links aus config.json) laden.
    orga                         Stundenplan aus Orga-Folien/ersten Vorlesungen per Regeln (→ orga-events.json).
    calendar-test --url URL      Prüft einen iCal-Link (Anzahl Termine, Beispiele), speichert nichts.
    sync [--auto]                Ein Sync-Lauf (--auto: von launchd, mit Zufallsverzögerung,
                                 Netz-Wartezeit, Wiederholungen und Mitteilungen).
    mail-check                   Uni-Postfach (IMAP) mit dem ILIAS-Passwort prüfen.
    mail-list                    Uni-Mails holen; stdin: {"known": [Ids]} (bekannte nur mit Ordner/gelesen).
    mail-modify                  stdin: {"id", "unread"?, "archive"?}
    mail-send                    stdin: {"to", "subject", "body", "inReplyTo"?}
    mail-attachment              stdin: {"id", "index"} → {"name", "data" (Base64)}
    vpn-connect                  Uni-VPN: Cisco im Hintergrund „Connect“ drücken (Bedienungshilfen), Anmeldung macht der
                                 Student im Browser; danach den Anmelde-Tab schließen. stdin: {"server"}.
                                 Zwischenstände als {"type": "progress", "stage"}.
    vpn-disconnect               Uni-VPN trennen; Ciscos Abmeldeseite im Browser abfangen und schließen.
    vpn-trusted                  Darf der Helfer die Bedienungshilfen nutzen? stdin: {"prompt"?} (macOS fragt nach).
    vpn-inspect                  Fehlersuche: Aufbau der Cisco-Fenster (ohne Feldinhalte).
    file-text                    Text einer Kursdatei mit Seitenmarken (Lernbereich); stdin: {"path", "maxChars"?}
    text-index                   Volltext + Themenwörter aller PDFs für die Graph-Ansicht (→ text-index.json,
                                 text-topics.json); nur neue/geänderte Dateien. Zwischenstände {"type": "progress"}.
    moodle-check                 Moodle-Seite prüfen (öffentliche Konfiguration, ohne Anmeldung). stdin: {"url"}
                                 → {"url" (wwwroot), "login": "password"|"sso", "siteName", "providers"}.
    moodle-login                 Passwort-Anmeldung bei Moodle. stdin: {"url", "username", "password"}; Token (und für
                                 die stille Neuanmeldung das Passwort) nur in den Schlüsselbund „Ordo Moodle“.
                                 → {"url", "username", "login"}; config.json schreibt weiter Electron.
    moodle-courses               Moodle-Kursliste (Form wie `courses`, Ids „mdl-…“); Konto aus config.json („moodle“).
    moodle-logout                Moodle-Schlüssel entfernen. stdin optional {"url", "username"}, sonst aus config.json.
    pferd-run --config DATEI     Intern: PFERD mit Köln-Korrekturen starten.

Ergebnis: {"type": "result", ...} oder {"type": "error", "code": ..., "message": ...} (Exit 1).
"""

import argparse
import sys

import keyring
import keyring.errors

from .common import KEYCHAIN_SERVICE, AppError, emit, load_config, log_detail


def _password_for(username: str) -> str:
    try:
        password = keyring.get_password(KEYCHAIN_SERVICE, username)
    except keyring.errors.KeyringError as e:
        log_detail("keychain", e)
        raise AppError("keychain", "Could not read your saved password. Please sign in again.") from None
    if not password:
        raise AppError("not_logged_in", "Your saved password is missing. Please sign in again.")
    return password


def cmd_login(args: argparse.Namespace) -> None:
    from .ilias import login

    username = args.username.strip()
    password = sys.stdin.readline().rstrip("\r\n")
    if not username or not password:
        raise AppError("wrong_password", "Enter your university ID and password.")
    login(username, password)
    try:
        keyring.set_password(KEYCHAIN_SERVICE, username, password)
    except keyring.errors.KeyringError as e:
        log_detail("keychain", e)
        raise AppError("keychain", "Could not save your password on this Mac. Please try again.") from None
    emit({"type": "result", "ok": True, "username": username})


def cmd_logout(args: argparse.Namespace) -> None:
    try:
        keyring.delete_password(KEYCHAIN_SERVICE, args.username)
    except keyring.errors.PasswordDeleteError:
        pass
    emit({"type": "result", "ok": True})


def cmd_has_credentials(args: argparse.Namespace) -> None:
    try:
        ok = bool(keyring.get_password(KEYCHAIN_SERVICE, args.username))
    except keyring.errors.KeyringError:
        ok = False
    emit({"type": "result", "ok": ok})


def cmd_courses(args: argparse.Namespace) -> None:
    from .ilias import list_courses, login

    username = load_config().get("username")
    if not username:
        raise AppError("not_logged_in", "You are not signed in. Please sign in again.")
    session = login(username, _password_for(username))
    emit({"type": "result", "courses": list_courses(session, dump=args.dump)})


def cmd_deadlines(args: argparse.Namespace) -> None:
    from .deadlines import refresh
    from .ilias import login

    username = load_config().get("username")
    if not username:
        raise AppError("not_logged_in", "You are not signed in. Please sign in again.")
    result = refresh(login(username, _password_for(username)))
    from .sheets import refresh as refresh_sheets

    sheets = refresh_sheets()
    from .calendars import refresh as refresh_calendars

    cals = refresh_calendars()
    from .orga import refresh as refresh_orga

    orga = refresh_orga()
    emit({"type": "result", "count": len(result["deadlines"]), "sheetCount": len(sheets["deadlines"]),
          "calendarCount": len(cals["events"]), "orgaCourses": len(orga["courses"]), "updatedAt": result["updatedAt"]})


def cmd_calendars(args: argparse.Namespace) -> None:
    from .calendars import refresh

    result = refresh()
    emit({"type": "result", "count": len(result["events"]), "calendars": result["calendars"]})


def cmd_calendar_test(args: argparse.Namespace) -> None:
    from .calendars import fetch, parse

    try:
        events = parse(fetch(args.url))
    except Exception as e:  # noqa: BLE001
        raise AppError("invalid", str(e) or "This link did not work.") from None
    emit({"type": "result", "count": len(events), "sample": [e["title"] for e in events[:5]]})


def cmd_orga(args: argparse.Namespace) -> None:
    from .orga import refresh

    result = refresh()
    emit({"type": "result", "courses": len(result["courses"]),
          "slots": sum(len(c["slots"]) for c in result["courses"].values()), "groups": result["myGroups"]})


def cmd_pdf_shapes(args: argparse.Namespace) -> None:
    from .pdfshape import refresh

    emit({"type": "result", **refresh()})


def cmd_text_index(args: argparse.Namespace) -> None:
    from .textindex import refresh

    emit({"type": "result", **refresh(progress=lambda done, total: emit({"type": "progress", "done": done, "total": total}))})


def cmd_sheet_deadlines(args: argparse.Namespace) -> None:
    from .sheets import refresh

    result = refresh()
    emit({"type": "result", "count": len(result["deadlines"]), "updatedAt": result["updatedAt"]})


def cmd_sync(args: argparse.Namespace) -> None:
    from .sync import sync

    record = sync(auto=args.auto)
    emit({"type": "result", "status": record["status"], "added": len(record["added"]),
          "changed": len(record["changed"]), "problems": record["problems"], "courses": record["courses"]})


def _moodle_text(value: object, limit: int = 200) -> str:
    """Name aus der öffentlichen Konfiguration für die Oberfläche: Text, ohne Steuerzeichen, gekürzt."""
    import html
    import unicodedata

    text = html.unescape(value) if isinstance(value, str) else ""
    # Steuerzeichen (Zeilenumbruch, Tab …) trennen Wörter → Leerzeichen; Format-/Bidi-Zeichen fallen weg
    text = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in text
                   if unicodedata.category(ch) == "Cc" or unicodedata.category(ch)[0] != "C")
    return " ".join(text.split())[:limit]


def _moodle_address_ok(wwwroot: str) -> None:
    """Nur Adressen, die Ordo in config.json speichern und wiederfinden kann (sources.moodle_url_ok; z. B. keine
    wwwroot auf „…/my“ oder unter einer IP-v6-Adresse): sonst passte das Schlüsselbund-Konto nicht zur Konfiguration."""
    from .sources import moodle_url_ok

    if not moodle_url_ok(wwwroot):
        raise AppError("unsupported_address", "Ordo can't use this Moodle address yet. Please contact Ordo support.")


def cmd_moodle_check(args: argparse.Namespace) -> None:
    from .moodle.client import MoodleSite

    url = _stdin_json().get("url")
    if not isinstance(url, str) or not url.strip():
        raise AppError("invalid", "Enter your university's Moodle address.")
    site = MoodleSite(url)
    try:
        site.check_ready()
        _moodle_address_ok(site.url)
        kind = site.login_kind()
        cfg = site.config or {}
        raw = cfg.get("identityproviders")
        providers = [_moodle_text(p.get("name")) for p in (raw if isinstance(raw, list) else [])
                     if isinstance(p, dict) and _moodle_text(p.get("name"))]
        emit({"type": "result", "url": site.url, "login": kind, "siteName": _moodle_text(cfg.get("sitename")),
              "providers": providers[:10]})
    finally:
        site.close()


def cmd_moodle_login(args: argparse.Namespace) -> None:
    from .moodle import credentials
    from .moodle.client import MoodleSite

    data = _stdin_json()
    url, username, password = data.get("url"), data.get("username"), data.get("password")
    username = username.strip() if isinstance(username, str) else ""
    if not isinstance(url, str) or not url.strip():
        raise AppError("invalid", "Enter your university's Moodle address.")
    if not username or not isinstance(password, str) or not password or "\n" in password or "\r" in password:
        raise AppError("wrong_password", "Enter your Moodle username and password.")
    from .moodle.client import MoodleClient
    from .sources import _text_ok

    site = MoodleSite(url)
    try:
        token = site.login_password(username, password)
        wwwroot = site.url
    finally:
        site.close()
    _moodle_address_ok(wwwroot)
    # Moodle bereinigt den Namen beim Anmelden selbst („student 1“ → „student1“, Großbuchstaben) und meldet trotzdem
    # Erfolg: gespeichert und gemeldet wird der echte Kontoname, sonst passte der Schlüssel nie zur Konfiguration
    client = MoodleClient(wwwroot, token)
    try:
        real = client.site_info().get("username")
    finally:
        client.close()
    if not _text_ok(real):
        raise AppError("moodle_error", "Moodle reported a problem. Try again later.")
    username = real
    try:
        credentials.save(wwwroot, username, token, password)
    except keyring.errors.KeyringError as e:
        log_detail("moodle-keychain", e)
        raise AppError("keychain", "Could not save your Moodle sign-in on this Mac. Please try again.") from None
    emit({"type": "result", "ok": True, "url": wwwroot, "username": username, "login": "password"})


def cmd_moodle_courses(args: argparse.Namespace) -> None:
    from .moodle import courses
    from .moodle.run import open_client
    from .sources import moodle_account

    cfg = load_config()
    if moodle_account(cfg) is None:
        raise AppError("not_logged_in", "You are not signed in to Moodle.")
    client = open_client(cfg)
    try:
        emit({"type": "result", "courses": courses.list_courses(client)})
    finally:
        client.close()


def cmd_moodle_logout(args: argparse.Namespace) -> None:
    from .moodle import credentials
    from .sources import moodle_account

    data = _stdin_json()
    candidates = []
    if isinstance(data.get("url"), str) and isinstance(data.get("username"), str):
        candidates.append((data["url"], data["username"]))
    account = moodle_account(load_config())
    if account is not None:
        candidates.append((account["url"], account["username"]))
    for url, username in candidates:  # beide versuchen: ungültige Angaben über stdin lassen keinen Schlüssel liegen
        try:
            credentials.delete(url, username)
        except (ValueError, AppError):
            pass  # zu ungültigen Angaben gibt es keinen Eintrag
    emit({"type": "result", "ok": True})


def _mail_login() -> tuple[str, str]:
    username = load_config().get("username")
    if not username:
        raise AppError("not_logged_in", "You are not signed in. Please sign in again.")
    return username, _password_for(username)


def _stdin_json() -> dict:
    import json

    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        raise AppError("invalid", "Invalid input.") from None
    return data if isinstance(data, dict) else {}


def cmd_mail_check(args: argparse.Namespace) -> None:
    from . import unimail

    emit(unimail.check(*_mail_login()))


def cmd_mail_list(args: argparse.Namespace) -> None:
    from . import unimail

    known = {str(k) for k in _stdin_json().get("known", []) if isinstance(k, str)}
    emit(unimail.list_mails(*_mail_login(), known))


def cmd_mail_modify(args: argparse.Namespace) -> None:
    from . import unimail

    data = _stdin_json()
    unread = data.get("unread")
    emit(unimail.modify(*_mail_login(), str(data.get("id", "")), unread if isinstance(unread, bool) else None, data.get("archive") is True))


def cmd_mail_send(args: argparse.Namespace) -> None:
    from . import unimail

    emit(unimail.send(*_mail_login(), _stdin_json()))


def cmd_file_text(args: argparse.Namespace) -> None:
    from .studytext import file_text

    data = _stdin_json()
    max_chars = int(data.get("maxChars") or 150_000)
    emit({"type": "result", **file_text(str(data.get("path") or ""), max(5_000, min(max_chars, 600_000)))})


def cmd_mail_attachment(args: argparse.Namespace) -> None:
    from . import unimail

    data = _stdin_json()
    try:
        index = int(data.get("index", -1))
    except (TypeError, ValueError):
        index = -1
    emit(unimail.attachment(*_mail_login(), str(data.get("id", "")), index))


def cmd_vpn_connect(args: argparse.Namespace) -> None:
    from . import vpnauto

    server = str(_stdin_json().get("server") or "vpngate.uni-koeln.de")
    emit(vpnauto.connect(server))


def cmd_vpn_disconnect(args: argparse.Namespace) -> None:
    from . import vpnauto

    emit(vpnauto.disconnect())


def cmd_vpn_trusted(args: argparse.Namespace) -> None:
    from . import vpnauto

    emit({"type": "result", "trusted": vpnauto.trusted(prompt=_stdin_json().get("prompt") is True)})


def cmd_vpn_inspect(args: argparse.Namespace) -> None:
    from . import vpnauto

    emit({"type": "result", **vpnauto.inspect()})


def cmd_pferd_run(args: argparse.Namespace) -> None:
    from .pferd_run import run

    run(args.config)


def main() -> int:
    parser = argparse.ArgumentParser(prog="studi-sync")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("login"); p.add_argument("--username", required=True); p.set_defaults(fn=cmd_login)
    p = sub.add_parser("logout"); p.add_argument("--username", required=True); p.set_defaults(fn=cmd_logout)
    p = sub.add_parser("has-credentials"); p.add_argument("--username", required=True)
    p.set_defaults(fn=cmd_has_credentials)
    p = sub.add_parser("courses"); p.add_argument("--dump", action="store_true"); p.set_defaults(fn=cmd_courses)
    p = sub.add_parser("deadlines"); p.set_defaults(fn=cmd_deadlines)
    p = sub.add_parser("sheet-deadlines"); p.set_defaults(fn=cmd_sheet_deadlines)
    p = sub.add_parser("calendars"); p.set_defaults(fn=cmd_calendars)
    p = sub.add_parser("orga"); p.set_defaults(fn=cmd_orga)
    p = sub.add_parser("pdf-shapes"); p.set_defaults(fn=cmd_pdf_shapes)
    p = sub.add_parser("text-index"); p.set_defaults(fn=cmd_text_index)
    p = sub.add_parser("calendar-test"); p.add_argument("--url", required=True); p.set_defaults(fn=cmd_calendar_test)
    p = sub.add_parser("sync"); p.add_argument("--auto", action="store_true"); p.set_defaults(fn=cmd_sync)
    for name, fn in (("mail-check", cmd_mail_check), ("mail-list", cmd_mail_list), ("mail-modify", cmd_mail_modify), ("mail-send", cmd_mail_send), ("mail-attachment", cmd_mail_attachment), ("file-text", cmd_file_text),
                     ("vpn-connect", cmd_vpn_connect), ("vpn-disconnect", cmd_vpn_disconnect), ("vpn-trusted", cmd_vpn_trusted),
                     ("vpn-inspect", cmd_vpn_inspect)):
        sub.add_parser(name).set_defaults(fn=fn)
    for name, fn in (("moodle-check", cmd_moodle_check), ("moodle-login", cmd_moodle_login),
                     ("moodle-courses", cmd_moodle_courses), ("moodle-logout", cmd_moodle_logout)):
        sub.add_parser(name).set_defaults(fn=fn)  # Moodle-Module erst im Befehl laden (fertige App, Regel 10)
    p = sub.add_parser("pferd-run"); p.add_argument("--config", required=True); p.set_defaults(fn=cmd_pferd_run)
    args = parser.parse_args()

    if args.command == "pferd-run":
        args.fn(args)
        return 0
    try:
        args.fn(args)
        return 0
    except AppError as e:
        emit({"type": "error", "code": e.code, "message": e.message})
        return 1
    except Exception as e:  # noqa: BLE001 – Oberfläche soll immer eine verständliche Antwort bekommen
        import traceback

        traceback.print_exc(file=sys.stderr)
        emit({"type": "error", "code": "internal", "message": "Something went wrong. Please try again."})
        return 1


if __name__ == "__main__":
    sys.exit(main())
