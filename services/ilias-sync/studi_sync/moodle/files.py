"""Datei-Abruf aus Moodle für einen Kurs (docs/moodle/README.md, „Datei-Abruf“ und „Pfade auf dem Mac“).

Ablauf je Kurs (`sync_course`):
1. Liste: `core_course_get_contents` (Aktivitäten „Datei“ und „Verzeichnis“, nur für den Studi sichtbare) und die
   Anhänge der Aufgaben aus `mod_assign_get_assignments` (meist das Übungsblatt; Abschnitt aus den Inhalten).
2. Pfade: gemerkt je Datei (Aktivitäts-Id, filepath, filename), je Abschnitt (Abschnitts-Id → Ordner) und je
   Verzeichnis bzw. Aufgabe ohne Abschnitt (Aktivitäts-Id → Ordner) in `<Datenordner>/moodle-state/mdl-<Kurs-Id>.json`. Nur neue Dateien bekommen einen Pfad nach der Regel, gemerkte
   zählen als belegt. So wechseln Namen nie, auch wenn Moodle Abschnitte umbenennt (Sprache, Wochenformat) oder
   eine Datei davor einsortiert.
3. Laden nur, wenn neu, lokal gelöscht oder `timemodified`/Größe anders: POST mit dem Token im Körper (nie in der
   Adresse), nur an `webservice/pluginfile.php` derselben Moodle-Seite, ohne Weiterleitungen, erst in eine
   versteckte Temp-Datei neben dem Ziel. Fehler kommen mit HTTP 200 als JSON und werden vor dem Speichern erkannt;
   eine Datei mit anderer Größe als in Moodle angegeben (abgebrochen) wird verworfen.
4. Gleiche Bytes → nur den Stand merken. Andere Bytes → alte Fassung nach `<Datenordner>/versions/<Kursordner>/…`
   (wie pferd_run.py), dann ersetzen; klappt das Sichern nicht, bleibt die lokale Datei. Wie PFERD bekommt jede
   geladene Datei das Änderungsdatum aus Moodle (`timemodified`; Ordos Wochen und Semester rechnen damit) und die
   üblichen Rechte (0666 ohne umask).
5. In Moodle entfernte Dateien bleiben lokal liegen (wie PFERD mit `on_conflict = no-delete`).

Geschrieben wird nur unter dem Kursordner (aufgelöster Pfad, also auch kein Ausbruch über Symlinks).
Ergebnis: `{"added": [Pfad], "changed": [{"path", "previous"}], "problems": [Text], "downloads": n, "cancelled"}`,
Pfade relativ zum Kursordner in NFC (so schreibt sie Ordo auf die Platte, APFS behält die Form).
"""

import filecmp
import html
import json
import os
import re
import secrets
import shutil
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

from ..common import DATA_DIR, VERSIONS, AppError, log_detail, read_json, write_json
from .client import MSG_DOWN, MSG_MOODLE_ERROR, MSG_UNREACHABLE, TIMEOUT, MoodleClient, _error

STATE_DIR = DATA_DIR / "moodle-state"
STATE_VERSION = 1
FILE_MODS = ("resource", "folder")
MAX_PART = 120          # Codepunkte je Pfadteil (README, Regel 7)
MAX_PATH_BYTES = 1023   # macOS: PATH_MAX 1024 Byte inklusive Nullbyte
TEMP_NAME_BYTES = len(".0123456789abcdef.ordo-part")  # Temp-Datei neben dem Ziel, oft länger als der Dateiname
CHUNK = 1 << 16
ERROR_PROBE_BYTES = 1 << 20  # Fehler-JSON ist klein; größere Antworten sind nie eine Fehlermeldung

Key = tuple[int, str, str]  # (Aktivitäts-Id, filepath, filename)


# ------------------------------------------------------------------ Pfad-Regel (README „Pfade auf dem Mac“)

def split_ext(name: str) -> tuple[str, str]:
    m = re.match(r"^(.+?)(\.[A-Za-z0-9]{1,16})$", name, re.S)
    return (m.group(1), m.group(2)) if m else (name, "")


def safe_part(text: str, is_html: bool = False, is_file: bool = False) -> str:
    """Ein Pfadteil nach der Regel: HTML (nur Namen) → NFC → ohne Cc/Cf/Cs → `/\\:` zu „ - “ → Leerzeichen aller Art
    zu einem → ohne Leerzeichen/Punkte am Rand → höchstens 120 Codepunkte (Endung bleibt) → leer = „Untitled“.
    Zum Schluss noch einmal NFC: Entfernte unsichtbare Zeichen können sonst zerlegte Zeichen zurücklassen."""
    s = html.unescape(text) if is_html else text
    s = unicodedata.normalize("NFC", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cc", "Cf", "Cs"))
    s = re.sub(r"[/\\:]+", " - ", s)
    s = "".join(" " if unicodedata.category(ch).startswith("Z") else ch for ch in s)
    s = re.sub(r" +", " ", s).strip(" .")
    if len(s) > MAX_PART:
        stem, ext = split_ext(s) if is_file else (s, "")
        stem = stem[: MAX_PART - len(ext)].rstrip(" .")
        s = (stem or "Untitled") + ext
    s = unicodedata.normalize("NFC", s)
    return s or "Untitled"


def rel_ok(rel: Any) -> bool:
    """Relativer Pfad aus lauter Teilen, die die Regel so erzeugen kann (Schutz für gemerkte Pfade)."""
    if not isinstance(rel, str) or not rel or rel.startswith("/"):
        return False
    for part in rel.split("/"):
        if part in ("", ".", "..") or part != part.strip(" .") or len(part) > MAX_PART + 24:
            return False
        if "\\" in part or ":" in part or not unicodedata.is_normalized("NFC", part):
            return False
        if any(unicodedata.category(ch) in ("Cc", "Cf", "Cs") for ch in part):
            return False
    return True


# ------------------------------------------------------------------ Liste aus Moodle

@dataclass(frozen=True)
class RemoteFile:
    cmid: int
    modname: str                 # resource, folder, assign
    section_id: Optional[int]    # None: Aufgabe ohne sichtbaren Abschnitt (allowstealth)
    section_name: str            # roh (Moodle formatiert ihn, HTML-maskiert)
    module: str                  # Name der Aktivität, roh
    filepath: str
    filename: str
    filesize: int
    timemodified: int
    fileurl: str

    @property
    def key(self) -> Key:
        return (self.cmid, self.filepath, self.filename)


def _int(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False


def _file(cmid: int, modname: str, section_id: Optional[int], section_name: str, module: str,
          f: Any) -> Optional[RemoteFile]:
    """Eintrag aus `contents`/`introattachments` prüfen (fremde Daten); unbrauchbar → None."""
    if not isinstance(f, dict):
        return None
    filename, fileurl = _str(f.get("filename")), _str(f.get("fileurl"))
    filepath = _str(f.get("filepath")) or "/"
    if not filename or not fileurl or not _encodable(filename + filepath + fileurl):
        return None  # kaputte Namen (z. B. einzelne Ersatzzeichen) kann Moodle nicht liefern, ein fremder Server schon
    size = _int(f.get("filesize"))
    modified = _int(f.get("timemodified"))
    return RemoteFile(cmid, modname, section_id, section_name, module, filepath, filename,
                      size if size is not None and size >= 0 else 0, modified or 0, fileurl)


def list_remote(client: MoodleClient, course_id: int) -> tuple[list[RemoteFile], list[str]]:
    """Alle Dateien eines Kurses, die Ordo lädt, und Probleme (Texte)."""
    contents = client.call("core_course_get_contents", courseid=course_id)
    if not isinstance(contents, list):
        raise AppError("moodle_error", MSG_MOODLE_ERROR)
    files: list[RemoteFile] = []
    problems: list[str] = []
    located: dict[int, tuple[Optional[int], str, bool]] = {}  # Aktivitäts-Id → (Abschnitt, Name, sichtbar)
    for sec in contents:
        if not isinstance(sec, dict):
            continue
        sid, sname = _int(sec.get("id")), _str(sec.get("name"))
        for mod in sec.get("modules") or []:
            if not isinstance(mod, dict):
                continue
            cmid = _int(mod.get("id"))
            if cmid is None or cmid <= 0:
                continue
            visible = sid is not None and mod.get("uservisible") is not False and sec.get("uservisible") is not False
            located[cmid] = (sid, sname, visible)
            if not visible or mod.get("modname") not in FILE_MODS:
                continue
            for f in mod.get("contents") or []:
                if isinstance(f, dict) and f.get("type") == "file":
                    rf = _file(cmid, str(mod["modname"]), sid, sname, _str(mod.get("name")), f)
                    if rf is not None:
                        files.append(rf)

    try:
        data = client.call("mod_assign_get_assignments", courseids=[course_id])
    except AppError as e:
        if e.code != "access_denied":
            raise
        problems.append("Moodle: couldn't read the assignments of this course (sheets attached to them are missing)")
        data = {}
    for course in (data.get("courses") if isinstance(data, dict) else None) or []:
        if not isinstance(course, dict) or _int(course.get("id")) != course_id:
            continue
        for a in course.get("assignments") or []:
            if not isinstance(a, dict):
                continue
            cmid = _int(a.get("cmid"))
            if cmid is None or cmid <= 0:
                continue
            loc = located.get(cmid)
            if loc is not None and not loc[2]:
                continue  # Aktivität auf der Kursseite gesperrt oder verborgen: Blatt nicht laden
            sid, sname = (loc[0], loc[1]) if loc is not None else (None, "")
            for f in a.get("introattachments") or []:
                rf = _file(cmid, "assign", sid, sname, _str(a.get("name")), f)
                if rf is not None:
                    files.append(rf)
    return files, problems


# ------------------------------------------------------------------ Stand je Kurs

def load_state(path: Path, course_id: int) -> dict[str, Any]:
    raw = read_json(path, {})
    state: dict[str, Any] = {"version": STATE_VERSION, "course": course_id, "sections": {}, "modules": {}, "files": {}}
    if not isinstance(raw, dict) or raw.get("version") != STATE_VERSION or raw.get("course") != course_id:
        return state
    for kind in ("sections", "modules"):
        for sid, folder in (raw.get(kind) or {}).items():
            if isinstance(sid, str) and rel_ok(folder) and "/" not in folder:
                state[kind][sid] = folder
    for e in raw.get("files") or []:
        if not isinstance(e, dict):
            continue
        cmid, fp, fn, rel = _int(e.get("cmid")), e.get("filepath"), e.get("filename"), e.get("path")
        if cmid is None or not isinstance(fp, str) or not isinstance(fn, str) or not rel_ok(rel):
            continue
        entry = {"path": rel}
        for k in ("timemodified", "filesize"):
            if _int(e.get(k)) is not None:
                entry[k] = e[k]
        state["files"][(cmid, fp, fn)] = entry
    return state


def save_state(path: Path, state: dict[str, Any]) -> None:
    files = [{"cmid": k[0], "filepath": k[1], "filename": k[2], **v}
             for k, v in sorted(state["files"].items(), key=lambda kv: (kv[0][0], kv[0][1].encode(), kv[0][2].encode()))]
    write_json(path, {"version": STATE_VERSION, "course": state["course"], "sections": state["sections"],
                      "modules": state["modules"], "files": files})


# ------------------------------------------------------------------ Pfade vergeben

def assign_paths(files: list[RemoteFile], state: dict[str, Any]) -> tuple[dict[Key, str], list[str]]:
    """Pfad je Datei. Gemerkte bleiben; neue nach der Regel, wobei alle gemerkten (auch nicht mehr in Moodle
    vorhandene, deren Dateien lokal liegen bleiben) als belegt zählen. Neue Pfade und Ordner (je Abschnitt, je
    Verzeichnis und je Aufgabe ohne Abschnitt) kommen in `state`: Benennt jemand in Moodle einen Abschnitt oder ein
    Verzeichnis um (oder wechselt die Sprache mehrsprachiger Namen), landen neue Dateien im schon angelegten Ordner."""

    def remembered(kind: str, key: int, name: str) -> str:
        folder = state[kind].get(str(key))
        if folder is None:
            folder = state[kind][str(key)] = safe_part(name, is_html=True)
        return folder

    taken_files: dict[str, int] = {}   # casefold-Pfad → Aktivitäts-Id
    taken_dirs: set[str] = set()

    def occupy(parts: list[str], cmid: int) -> None:
        prefix = ""
        for i, part in enumerate(parts):
            prefix = part.casefold() if not prefix else prefix + "/" + part.casefold()
            if i < len(parts) - 1:
                taken_dirs.add(prefix)
            else:
                taken_files[prefix] = cmid

    for key, entry in state["files"].items():
        occupy(entry["path"].split("/"), key[0])

    out: dict[Key, str] = {}
    problems: list[str] = []
    seen: set[Key] = set()
    new: list[RemoteFile] = []
    for f in files:
        if f.key in seen:
            continue  # gleiche Datei doppelt gemeldet
        seen.add(f.key)
        if f.key in state["files"]:
            out[f.key] = state["files"][f.key]["path"]
        else:
            new.append(f)

    for f in sorted(new, key=lambda f: (f.cmid, f.filepath.encode(), f.filename.encode())):
        parts: list[str] = []
        if f.section_id is not None:
            parts.append(remembered("sections", f.section_id, f.section_name))
            if f.modname == "folder":
                parts.append(remembered("modules", f.cmid, f.module))
        else:
            parts.append(remembered("modules", f.cmid, f.module))  # Aufgabe ohne Abschnitt: eigener Ordner im Kurs
        parts += [safe_part(p) for p in f.filepath.split("/") if p]
        parts.append(safe_part(f.filename, is_file=True))

        orig = list(parts)
        tries: dict[int, int] = {}
        for _ in range(1001):
            conflict: Optional[tuple[int, Optional[int]]] = None
            prefix = ""
            for i, part in enumerate(parts):
                prefix = part.casefold() if not prefix else prefix + "/" + part.casefold()
                if prefix in taken_files:
                    conflict = (i, taken_files[prefix])
                    break
                if i == len(parts) - 1 and prefix in taken_dirs:
                    conflict = (i, None)
                    break
            if conflict is None:
                break
            i, owner = conflict
            n = tries[i] = tries.get(i, 0) + 1
            suffix = f" ({n + 1})" if owner == f.cmid else f" ({f.cmid})" + (f" ({n})" if n > 1 else "")
            stem, ext = split_ext(orig[i]) if i == len(parts) - 1 else (orig[i], "")
            parts[i] = stem + suffix + ext
        else:
            problems.append(f"Moodle: no free name for {'/'.join(orig)}")
            continue
        occupy(parts, f.cmid)
        rel = "/".join(parts)
        out[f.key] = rel
        state["files"][f.key] = {"path": rel}
    return out, problems


# ------------------------------------------------------------------ Laden

def file_url(base: str, fileurl: str) -> str:
    """Adresse zum Laden: nur dieselbe Moodle-Seite (Schema, Host, Port, Pfad darunter) und nur
    `webservice/pluginfile.php` (`pluginfile.php` wird umgeschrieben, wie es auch die Moodle-App macht).
    Ein `token` in der Adresse fliegt raus (das Token geht nur im Körper mit). Sonst AppError."""
    b = urlsplit(base)
    try:
        u = urlsplit(fileurl)
        same = (u.scheme, u.hostname, _port(u.scheme, u.port)) == (b.scheme, b.hostname, _port(b.scheme, b.port))
    except ValueError:
        same = False
    root = b.path.rstrip("/")
    if not same or u.username or u.password or u.fragment or "\\" in fileurl:
        raise AppError("moodle_error", MSG_MOODLE_ERROR)
    path = u.path
    if path == root + "/pluginfile.php" or path.startswith(root + "/pluginfile.php/"):
        path = root + "/webservice" + path[len(root):]
    params = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k.lower() != "token"]
    if path == root + "/webservice/pluginfile.php":
        # Seiten mit ausgeschalteten „slash arguments“: …/pluginfile.php?file=/<Kontext>/<Bereich>/…
        inner = [v for k, v in params if k == "file"]
        if len(inner) != 1 or not _safe_url_path(inner[0]):
            raise AppError("moodle_error", MSG_MOODLE_ERROR)
    elif not path.startswith(root + "/webservice/pluginfile.php/") or not _safe_url_path(path):
        raise AppError("moodle_error", MSG_MOODLE_ERROR)
    return urlunsplit((b.scheme, b.netloc, path, urlencode(params), ""))


def _port(scheme: str, port: Optional[int]) -> Optional[int]:
    return port if port is not None else {"https": 443, "http": 80}.get(scheme)


def _safe_url_path(path: str) -> bool:
    """Absoluter Pfad ohne „.“/„..“ als Teil (auch nicht %-kodiert)."""
    from urllib.parse import unquote

    return path.startswith("/") and not any(seg in (".", "..") for seg in unquote(path).split("/"))


def _error_json(tmp: Path, size: int, expected: int) -> Optional[str]:
    """`errorcode`, wenn die Antwort eine Moodle-Fehlermeldung ist (HTTP 200 + JSON), sonst None.
    Eine echte JSON-Datei mit genau dieser Form und der erwarteten Größe zählt nicht als Fehler."""
    if size > ERROR_PROBE_BYTES or (expected > 0 and size == expected):
        return None
    try:
        data = json.loads(tmp.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get("errorcode"), str) and ("error" in data or "exception" in data):
        return data["errorcode"]
    return None


def download(client: MoodleClient, f: RemoteFile, folder: Path) -> Path:
    """Lädt eine Datei in eine versteckte Temp-Datei in `folder` und gibt ihren Pfad zurück. Fehler → AppError
    (die Temp-Datei ist dann schon weg)."""
    url = file_url(client.url, f.fileurl)
    where = "moodle-download"
    folder.mkdir(parents=True, exist_ok=True)
    tmp, out = _temp_file(folder)
    try:
        try:
            resp = client.session.post(url, data={"token": client.token.token}, timeout=TIMEOUT,
                                       allow_redirects=False, stream=True)
        except requests.RequestException as e:
            log_detail(where, RuntimeError(type(e).__name__))  # nur die Art: die Meldung enthielte die Adresse
            raise AppError("unreachable", MSG_UNREACHABLE) from None
        try:
            status = resp.status_code
            if status != 200:
                log_detail(where, RuntimeError(f"HTTP {status}"))
                raise AppError("moodle_down", MSG_DOWN) if status >= 500 else AppError("moodle_error", MSG_MOODLE_ERROR)
            size = 0
            with out:
                try:
                    for chunk in resp.iter_content(CHUNK):
                        if chunk:
                            out.write(chunk)
                            size += len(chunk)
                except requests.RequestException as e:
                    log_detail(where, RuntimeError(type(e).__name__))
                    raise AppError("unreachable", MSG_UNREACHABLE) from None
        finally:
            resp.close()
        if "json" in str(resp.headers.get("Content-Type", "")).lower():
            code = _error_json(tmp, size, f.filesize)
            if code is not None:
                raise _error(code, where)
        if f.filesize > 0 and size != f.filesize:
            log_detail(where, RuntimeError(f"Größe {size} statt {f.filesize}"))
            raise AppError("moodle_error", MSG_MOODLE_ERROR)
        return tmp
    except BaseException:
        out.close()
        tmp.unlink(missing_ok=True)
        raise


def _temp_file(folder: Path) -> tuple[Path, Any]:
    """Versteckte Temp-Datei neben dem Ziel (listFiles überspringt Namen mit Punkt vorn), angelegt wie bei PFERD mit
    „xb“, also mit den üblichen Rechten (mkstemp gäbe 0600)."""
    for _ in range(100):
        tmp = folder / f".{secrets.token_hex(8)}.ordo-part"
        try:
            return tmp, open(tmp, "xb")
        except FileExistsError:
            continue
    raise FileExistsError(str(folder))


def _set_time(path: Path, timemodified: int) -> None:
    """Änderungsdatum aus Moodle übernehmen (wie PFERD mit dem Datum aus ILIAS); ohne Angabe bleibt die Ladezeit."""
    if 0 < timemodified <= 4102444800:
        os.utime(path, (timemodified, timemodified))


def _short_enough(target: Path) -> bool:
    """Ziel und Temp-Datei daneben passen in PATH_MAX (sonst scheitert schon das Anlegen der Temp-Datei).
    Mit dem aufgelösten Pfad aufrufen: macOS zählt nach dem Auflösen von Symlinks (/var → /private/var)."""
    return (len(os.fsencode(str(target))) <= MAX_PATH_BYTES
            and len(os.fsencode(str(target.parent))) + 1 + TEMP_NAME_BYTES <= MAX_PATH_BYTES)


def _inside(root: Path, target: Path) -> bool:
    try:
        resolved = target.resolve()
    except (OSError, RuntimeError):
        return False
    return resolved != root and root in resolved.parents


def _backup(target: Path, course_dir: Path, rel: str, versions: Path) -> Path:
    """Alte Fassung nach <versions>/<Kursordner>/<Pfad ohne Endung>@<Zeit><Endung> (wie pferd_run.py)."""
    p = PurePosixPath(rel)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = versions / course_dir.name / p.parent
    dest = base / f"{p.stem}@{stamp}{p.suffix}"
    n = 2
    while dest.exists():
        dest = base / f"{p.stem}@{stamp}-{n}{p.suffix}"
        n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, dest)
    return dest


def sync_course(client: MoodleClient, course_id: int, course_dir: Path, *,
                cancelled: Callable[[], bool] = lambda: False,
                state_dir: Optional[Path] = None, versions: Optional[Path] = None) -> dict[str, Any]:
    """Einen Kurs abrufen (siehe Modul-Text). Fehler der Liste (Anmeldung, Netz) → AppError; Fehler einzelner
    Dateien → `problems`, der Rest läuft weiter. Ein abgelaufenes Token bricht den Kurs ab."""
    course_dir = Path(course_dir)
    state_path = (state_dir or STATE_DIR) / f"mdl-{course_id}.json"
    versions = versions or VERSIONS
    state = load_state(state_path, course_id)
    files, problems = list_remote(client, course_id)
    paths, path_problems = assign_paths(files, state)
    problems += path_problems
    save_state(state_path, state)

    course_dir.mkdir(parents=True, exist_ok=True)
    root = course_dir.resolve()
    result: dict[str, Any] = {"added": [], "changed": [], "problems": problems, "downloads": 0, "cancelled": False}
    by_key = {f.key: f for f in files}
    for key in sorted(paths, key=lambda k: paths[k].encode()):
        if cancelled():
            result["cancelled"] = True
            break
        f, rel = by_key[key], paths[key]
        entry = state["files"][key]
        target = course_dir / rel
        if not _inside(root, target) or not _short_enough(root / rel):  # aufgelöst: macOS prüft nach Symlinks
            problems.append(f"Moodle: skipped {rel} (unsafe or too long path)")
            continue
        exists = target.is_file()
        if exists and entry.get("timemodified") == f.timemodified and entry.get("filesize") == f.filesize:
            continue
        try:
            tmp = download(client, f, target.parent)
        except AppError as e:
            if e.code == "token_invalid":
                raise
            problems.append(f"Moodle: couldn't download {rel} ({e.code})")
            continue
        except OSError as e:
            log_detail("moodle-download", e)
            problems.append(f"Moodle: couldn't save {rel}")
            continue
        result["downloads"] += 1
        try:
            if exists and filecmp.cmp(tmp, target, shallow=False):
                _set_time(target, f.timemodified)  # nur Zeit/Größe in Moodle anders, gleiche Bytes: nichts melden
            elif exists:
                try:
                    previous = _backup(target, course_dir, rel, versions)
                except OSError as e:
                    log_detail("moodle-version", e)
                    problems.append(f"Moodle: kept your copy of {rel} (couldn't back it up)")
                    continue
                _set_time(tmp, f.timemodified)
                os.replace(tmp, target)
                result["changed"].append({"path": rel, "previous": str(previous)})
            else:
                _set_time(tmp, f.timemodified)
                os.replace(tmp, target)
                result["added"].append(rel)
            entry["timemodified"], entry["filesize"] = f.timemodified, f.filesize
            save_state(state_path, state)
        except OSError as e:
            log_detail("moodle-save", e)
            problems.append(f"Moodle: couldn't save {rel}")
        finally:
            tmp.unlink(missing_ok=True)
    return result
