"""Quellen (ILIAS, Moodle) und der Moodle-Schalter: reine Regeln ohne Nebenwirkungen.

Dieselben Regeln stehen in desktop/lib/sources.js; tests/test_sources.py vergleicht beide Fassungen. Nur
Standardbibliothek und kein Import aus studi_sync.moodle: Das Modul darf überall geladen werden (fertige App, iPad).
Beschreibung und Beispiel: docs/moodle/README.md, Abschnitt „Schalter und Quellen“.

- Schalter: Umgebungsvariable ORDO_MOODLE („1“ an, „0“ aus) vor dem Feld `moodle.enabled` in config.json (nur `true`
  schaltet ein). Ohne beides ist Moodle aus.
- Quelle eines Kurses aus der Id: `crs-<n>`/`grp-<n>` = ILIAS, `mdl-<n>` = Moodle, `refId` als Text gleich `<n>` (wie
  saveSetup und moodle/run.py `moodle_id`); ein Feld `source`, das nicht dazu passt, macht den Eintrag ungültig (nie
  raten). Alte Einträge ohne `source` sind damit ILIAS wie heute.
- Moodle-Konto im Block `moodle` (`url` in der Form von moodle/client.py `normalize_url`, `username`, `login` =
  password|sso); das ILIAS-Konto bleibt `username`.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any, Optional

ILIAS = "ilias"
MOODLE = "moodle"
SOURCES = (ILIAS, MOODLE)  # Reihenfolge in der Kursliste: erst ILIAS, dann Moodle
SWITCH_ENV = "ORDO_MOODLE"
LOGINS = ("password", "sso")
SECRET_KEYS = ("token", "privatetoken", "password", "wstoken")  # gehören in den Schlüsselbund, nie in config.json

_ID = re.compile(r"(crs|grp|mdl)-([1-9][0-9]{0,17})")
# Adresse in der Form, die moodle/client.py normalize_url ausgibt, nur strenger: https mit kleingeschriebenem
# ASCII-Host (Namensteile 1–63 Zeichen, nicht mit „-“ am Rand, zusammen höchstens 253), http nur für den eigenen Rechner
# (localhost, 127.0.0.1, [::1]); keine anderen IP-v6-Adressen; Port nur, wenn nicht Standard; Pfad aus
# [A-Za-z0-9._~%+-] ohne leere Teile und ohne Schrägstrich am Ende.
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_URL = re.compile(r"(https)://(" + _LABEL + r"(?:\." + _LABEL + r")*)(?::([1-9][0-9]{0,4}))?"
                  r"((?:/[A-Za-z0-9._~%+-]+)*)"
                  r"|(http)://(localhost|127\.0\.0\.1|\[::1\])(?::([1-9][0-9]{0,4}))?((?:/[A-Za-z0-9._~%+-]+)*)")
_TAIL_PAGES = ("/login/index.php", "/my/courses.php", "/my/index.php", "/my", "/index.php")  # wie client.py


def moodle_switch(cfg: Any, env: Mapping[str, str]) -> bool:
    """Ist der Moodle-Weg an? ORDO_MOODLE=1/0 gewinnt (zum Entwickeln, nur im Vordergrund: der launchd-Abruf bekommt
    die Variable nicht), sonst `moodle.enabled is True`."""
    value = env.get(SWITCH_ENV)
    if value == "1":
        return True
    if value == "0":
        return False
    block = cfg.get("moodle") if isinstance(cfg, Mapping) else None
    return isinstance(block, Mapping) and block.get("enabled") is True


def course_source(course: Any) -> Optional[str]:
    """„ilias“, „moodle“ oder None (ungültiger Eintrag)."""
    if not isinstance(course, Mapping):
        return None
    cid = course.get("id")
    m = _ID.fullmatch(cid) if isinstance(cid, str) else None
    if m is None or course.get("refId") != m.group(2):  # refId nur als Text (so schreibt ihn saveSetup)
        return None
    source = MOODLE if m.group(1) == "mdl" else ILIAS
    declared = course.get("source")
    if declared is not None and declared != source:
        return None
    return source


def courses_of(cfg: Any, source: str, env: Mapping[str, str], selected_only: bool = True) -> list[Any]:
    """Kurse einer Quelle in der Reihenfolge der Konfiguration; Moodle-Kurse nur mit Schalter an."""
    if source not in SOURCES:
        raise ValueError(f"unbekannte Quelle: {source}")
    if source == MOODLE and not moodle_switch(cfg, env):
        return []
    courses = cfg.get("courses") if isinstance(cfg, Mapping) else None
    if not isinstance(courses, list):
        return []
    return [c for c in courses if course_source(c) == source and (not selected_only or c.get("selected") is True)]


def kept_on_save(existing: Any, source: str) -> list[Any]:
    """Einträge, die stehen bleiben, wenn die Einrichtung von `source` gespeichert wird (saveSetup) oder deren Konto
    wechselt (login): beim Speichern von ILIAS die gültigen Moodle-Kurse, beim Speichern von Moodle jeder Eintrag, der
    sich nicht als Moodle-Kurs ausgibt (`claims_moodle`). ILIAS bleibt dabei so locker wie in `ilias_pferd_courses`:
    Kein ILIAS-Kurs fällt durch die strengere Id-Regel von `course_source` still weg. Die neuen Kurse der Quelle stellt
    saveSetup davor (ILIAS) bzw. dahinter (Moodle), ILIAS steht also immer vorn. Nur ILIAS (heute): leer, saveSetup
    schreibt also genau seine Liste. Ordner der anderen Quelle vorher mit `folders_in_use` meiden."""
    if source not in SOURCES:
        raise ValueError(f"unbekannte Quelle: {source}")
    if not isinstance(existing, list):
        return []
    if source == ILIAS:
        return [c for c in existing if course_source(c) == MOODLE]
    return [c for c in existing if isinstance(c, Mapping) and not claims_moodle(c)]


def folder_key(name: str) -> str:
    """Vergleichsform eines Ordnernamens: APFS unterscheidet weder Groß/klein (auch „ß“/„SS“, „ς“/„σ“, „ſ“/„s“)
    noch NFC/NFD. Nachgebaut über groß → klein mit voller Abbildung, nicht über APFS' eigene Tabelle (kann in seltenen
    Zeichen abweichen; das Ziel ist nur, dass zwei Kurse nie im selben Ordner landen)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).upper().lower())


def folders_in_use(existing: Any, except_source: str) -> list[str]:
    """Ordner (Vergleichsform, sortiert) der Einträge, die beim Speichern von `except_source` stehen bleiben
    (`kept_on_save`): beim Speichern von ILIAS die der gültigen Moodle-Kurse, beim Speichern von Moodle die aller
    übrigen Einträge, auch lockerer ILIAS-Einträge, die der Abruf weiter holt (Prüfer R28). saveSetup legt keinen
    Ordner auf, in oder über einen davon (`folder_clash`)."""
    keys = {folder_key(c["folder"]) for c in kept_on_save(existing, except_source)
            if isinstance(c.get("folder"), str) and c["folder"]}
    return sorted(keys)


def clean_title(value: str) -> str:
    """Kurstitel vom Server für Ordner und Anzeige: Steuerzeichen (Cc) werden Leerzeichen, Formatzeichen (Cf, z. B.
    Richtungswechsel U+202E) fallen weg, mehrere Leerzeichen werden eins, Rand ohne Leerzeichen. Ein Null-Byte im
    Ordnernamen ließe sonst jeden Abruf des Kurses scheitern (Prüfer R28)."""
    out = []
    for ch in value:
        cat = unicodedata.category(ch)
        if cat == "Cc":
            out.append(" ")
        elif cat != "Cf":
            out.append(ch)
    return re.sub(" {2,}", " ", "".join(out)).strip(" ")


def folder_clash(name: str, keys: Any) -> bool:
    """Liegt der Ordner `name` (relativ zum Uni-Ordner, Teile mit „/“) auf, in oder über einem der Ordner `keys`
    (Vergleichsform aus `folders_in_use`)? Dann lüden zwei Kurse in denselben Baum, und die Dateiliste des äußeren
    Kurses enthielte die Dateien des inneren."""
    key = folder_key(name)
    return any(key == k or key.startswith(k + "/") or k.startswith(key + "/") for k in keys)


def claims_moodle(course: Any) -> bool:
    """Gibt sich der Eintrag als Moodle-Kurs aus (Id „mdl-…“ oder `source` „moodle“), egal ob gültig?"""
    return isinstance(course, Mapping) and (
        (isinstance(course.get("id"), str) and course["id"].startswith("mdl-")) or course.get("source") == MOODLE)


def active_courses(cfg: Any, env: Mapping[str, str]) -> list[Any]:
    """Kurse für die Auswertungen nach dem Abruf (`sheets.py`, `orga.py`, `pdfshape.py`, `textindex.py`), in der
    Reihenfolge der Konfiguration: ILIAS wie bisher (`selected` wahr, keine Id-Prüfung, wie `ilias_pferd_courses`),
    Moodle nur gültig, mit `selected` true und mit Schalter an (`courses_of`). Ohne Moodle-Einträge: genau die heutige
    Auswahl. Vorher lasen die Auswertungen auch einen von Hand eingetragenen Moodle-Ordner bei Schalter aus (R31)."""
    courses = cfg.get("courses") if isinstance(cfg, Mapping) else None
    if not isinstance(courses, list):
        return []
    moodle_on = moodle_switch(cfg, env)
    return [c for c in courses if isinstance(c, Mapping) and c.get("selected") and (
        not claims_moodle(c) or (moodle_on and course_source(c) == MOODLE and c.get("selected") is True))]


def ilias_pferd_courses(cfg: Any) -> list[Any]:
    """Kurse für den ILIAS-Abruf in sync.py (PFERD): gewählt wie heute (`selected` wahr) und nie ein Moodle-Eintrag.
    Bewusst nicht `courses_of`: Der ILIAS-Weg nimmt weiter jeden Eintrag, den er heute nimmt (keine stillen Ausfälle
    durch die strengere Regel); nur was sich als Moodle-Kurs ausgibt, ginge sonst als ILIAS-Objekt an PFERD
    (`mdl-86` → ILIAS-Objekt 86 im Moodle-Ordner). Nur in Python (sync.py läuft auf Mac und iPad in Python)."""
    courses = cfg.get("courses") if isinstance(cfg, Mapping) else None
    if not isinstance(courses, list):
        return []
    return [c for c in courses if isinstance(c, Mapping) and c.get("selected") and not claims_moodle(c)]


def _text_ok(value: Any) -> bool:
    """Nicht leer, keine Steuer-, Format-, Trenn- oder Leerzeichen (Unicode-Kategorien C* und Z*)."""
    return (isinstance(value, str) and value != ""
            and not any(unicodedata.category(ch)[0] in "CZ" for ch in value))


def moodle_url_ok(url: Any) -> bool:
    """Adresse in der Form von moodle/client.py normalize_url (siehe _URL); Standard-Port und Seiten wie
    „/login/index.php“ hätte normalize_url entfernt."""
    m = _URL.fullmatch(url) if isinstance(url, str) else None
    if m is None:
        return False
    if m.group(1) and len(m.group(2)) > 253:  # Gesamtlänge des Hosts wie client.py
        return False
    scheme, port, path = (m.group(1), m.group(3), m.group(4)) if m.group(1) else (m.group(5), m.group(7), m.group(8))
    if port is not None and (int(port) > 65535 or int(port) == (443 if scheme == "https" else 80)):
        return False
    return not any(path.endswith(tail) for tail in _TAIL_PAGES)


def moodle_account(cfg: Any) -> Optional[dict[str, str]]:
    """Gültiges Moodle-Konto aus dem Block `moodle` oder None, unabhängig vom Schalter. Prüft nur die Form; ein Block
    mit Token oder Passwort ist ungültig (die gehören in den Schlüsselbund, moodle/credentials.py)."""
    block = cfg.get("moodle") if isinstance(cfg, Mapping) else None
    if not isinstance(block, Mapping) or any(k in block for k in SECRET_KEYS):
        return None
    url, username, login = block.get("url"), block.get("username"), block.get("login")
    if not moodle_url_ok(url) or not _text_ok(username) or login not in LOGINS:
        return None
    return {"url": url, "username": username, "login": login}


def ilias_account(cfg: Any) -> Optional[str]:
    """ILIAS-Kennung (Feld `username` wie heute) oder None."""
    value = cfg.get("username") if isinstance(cfg, Mapping) else None
    return value if _text_ok(value) else None
