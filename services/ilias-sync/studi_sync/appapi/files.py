"""Dateien, Module und Einrichtung der iPad-Fassung: Port von desktop/lib/backend.js (listFiles, Ordner-Layout,
Umbenennen, Farbe, „gesehen“) und desktop/main.js (listCourses, saveSetup). Die Node-Fassung ist die Quelle der
Wahrheit; mobile/parity vergleicht beide auf derselben Datenkopie.

Unterschiede zur Mac-App:
- list_courses holt die Kurse im selben Prozess (ilias.login + ilias.list_courses) statt über den Helfer-Befehl
  `courses`; das Passwort kommt aus dem Schlüsselbund (session._password_for).
- save_setup schreibt beim ersten Speichern wie main.js `schedule` in config.json und die Marke `schedule-set`,
  richtet aber keinen launchd-Job ein (den Hintergrund-Abruf plant auf iOS die native Schicht).
- Pfade sind Strings mit Node-Regeln (path.join/normalize/dirname/extname), damit dieselben Pfade herauskommen.
"""

from __future__ import annotations

import os
import shutil
from typing import Any

from ..common import AppError, log_detail
from ..sources import (ILIAS, MOODLE, claims_moodle, clean_title, course_source, courses_of, folder_clash,
                       folder_key, folders_in_use, ilias_account, kept_on_save, moodle_account, moodle_switch, moodle_url_ok)
from .jscompat import (
    UNDEF,
    collation_key,
    drop_undef,
    js_get,
    js_number,
    js_or,
    js_round,
    js_str,
    js_to_fixed,
    js_trim,
    js_truthy,
    js_json,
    jsre,
    local_from_ms,
    local_midnight_ms,
    local_now,
    now_ms,
    nullish,
    u16slice,
)
from .modules import CATEGORY_LABEL, CATEGORY_ORDER, build_modules, category_of, unit_number
from .schedule import build_schedule
from .store import DATA_DIR, DEFAULT_TARGET, RUNS, load_config, read_json, save_config, write_json

PARENTS = DATA_DIR / "object-parents.json"
SEEN = DATA_DIR / "seen.json"
PDF_SHAPES = DATA_DIR / "pdf-shapes.json"
ORGA_EVENTS = DATA_DIR / "orga-events.json"
SCHEDULE_SET = DATA_DIR / "schedule-set"
NEW_DAYS = 14  # so lange gilt eine Datei als „neu“, wenn man sie nicht angesehen hat
COLORS = ["blue", "orange", "green", "plum", "ochre", "teal", "rose", "indigo"]
MSG_INTERNAL = "Something went wrong. Please try again."


def _write_json(path: Any, data: Any) -> None:
    """Wie writeJson() in Node: Zahlen so, wie JSON.stringify sie schreibt."""
    write_json(path, js_json(data))


def _save_config(cfg: dict[str, Any]) -> None:
    save_config(js_json(cfg))

# ------------------------------------------------------------------ Pfade wie Node (path.posix)


def _normalize(p: str) -> str:
    """path.normalize: '.', '..' und doppelte Schrägstriche auflösen, Schrägstrich am Ende bleibt."""
    if p == "":
        return "."
    is_abs = p.startswith("/")
    trailing = p.endswith("/")
    segs: list[str] = []
    for s in p.split("/"):
        if s in ("", "."):
            continue
        if s == "..":
            if segs and segs[-1] != "..":
                segs.pop()
            elif not is_abs:
                segs.append("..")
            continue
        segs.append(s)
    out = "/".join(segs)
    if not out:
        return "/" if is_abs else ("./" if trailing else ".")
    if trailing:
        out += "/"
    return "/" + out if is_abs else out


def _pjoin(*parts: str) -> str:
    """path.join."""
    joined = "/".join(p for p in parts if p)
    return _normalize(joined) if joined else "."


def _resolve(p: str) -> str:
    """path.resolve (ohne Schrägstrich am Ende)."""
    if not p.startswith("/"):
        p = os.getcwd() + "/" + p
    out = _normalize(p)
    return out.rstrip("/") or "/"


def _dirname(p: str) -> str:
    """path.dirname."""
    if not p:
        return "."
    has_root = p.startswith("/")
    end = -1
    matched_slash = True
    for i in range(len(p) - 1, 0, -1):
        if p[i] == "/":
            if not matched_slash:
                end = i
                break
        else:
            matched_slash = False
    if end == -1:
        return "/" if has_root else "."
    if has_root and end == 1:
        return "//"
    return p[:end]


def _basename(p: str) -> str:
    """path.basename (ohne Endung abzuschneiden)."""
    q = p.rstrip("/")
    return q.rsplit("/", 1)[-1] if q else ""


def _extname(p: str) -> str:
    """path.extname."""
    start_dot, start_part, end, matched_slash, pre_dot = -1, 0, -1, True, 0
    for i in range(len(p) - 1, -1, -1):
        ch = p[i]
        if ch == "/":
            if not matched_slash:
                start_part = i + 1
                break
            continue
        if end == -1:
            matched_slash = False
            end = i + 1
        if ch == ".":
            if start_dot == -1:
                start_dot = i
            elif pre_dot != 1:
                pre_dot = 1
        elif start_dot != -1:
            pre_dot = -1
    if start_dot == -1 or end == -1 or pre_dot == 0 or (pre_dot == 1 and start_dot == end - 1 and start_dot == start_part + 1):
        return ""
    return p[start_dot:end]


def _relative(frm: str, to: str) -> str:
    """path.relative."""
    a, b = _resolve(frm), _resolve(to)
    if a == b:
        return ""
    af = [x for x in a.split("/") if x]
    bf = [x for x in b.split("/") if x]
    i = 0
    while i < len(af) and i < len(bf) and af[i] == bf[i]:
        i += 1
    return "/".join([".."] * (len(af) - i) + bf[i:])


def _exists(p: str) -> bool:
    return os.path.exists(p)


# ------------------------------------------------------------------ Namen

_SEM_TAG = jsre(r"^\s*\[[^\]]{1,20}\]\s*")
_BAD_CHARS = jsre(r"[/:\\\n\r\t]+")
_EDGE_DOTS = jsre(r"^[ .]+|[ .]+$")
_MULTI_WS = jsre(r"\s{2,}")


def folder_name(title: str) -> str:
    """Gleiche Regel wie folderName() in backend.js und folder_name() in sync.py."""
    # Ein Semester-Vorsatz wie "[WS26/27] " fällt weg.
    title = _SEM_TAG.sub("", title, count=1) or title
    name = _EDGE_DOTS.sub("", _BAD_CHARS.sub(" - ", title))
    name = u16slice(_MULTI_WS.sub(" ", name), 0, 120)
    return name or "Kurs"


def safe_name(name: Any) -> str:
    """Ordnername auf dem Mac/iPad (keine Schrägstriche, keine führenden Punkte)."""
    s = js_str(js_or(name, ""))
    s = _MULTI_WS.sub(" ", _EDGE_DOTS.sub("", _BAD_CHARS.sub(" - ", s)))
    return u16slice(s, 0, 100) or "Course"


# ------------------------------------------------------------------ Sync-Stand, Läufe


def _sync_running() -> bool:
    """readState().running: Stand von session.py (Abruf im selben Prozess), sonst state.json mit pid-Prüfung."""
    try:
        from .session import get_sync_state
    except Exception:  # noqa: BLE001 – ohne session.py wie backend.js readState()
        from .store import STATE

        state = read_json(STATE, {"running": False})
        if not isinstance(state, dict) or not js_truthy(state.get("running")):
            return False
        pid = state.get("pid")
        if not isinstance(pid, int) or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False
    return js_truthy(js_get(get_sync_state(), "running"))


def read_runs(limit: int = 30) -> list[Any]:
    """readRuns() in backend.js."""
    import json

    try:
        text = RUNS.read_text(encoding="utf-8")
    except OSError:
        return []
    runs = []
    for line in js_trim(text).split("\n")[-limit:]:
        try:
            runs.append(json.loads(line))
        except ValueError:
            pass  # kaputte Zeile überspringen
    return runs


# ------------------------------------------------------------------ Module


def courses_with_parents(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Kurse aus config.json mit Elternkurs (Gruppen) – fehlt er, aus dem Brotkrumen-Cache des Helfers."""
    cache = read_json(PARENTS, {})
    out = []
    for c in cfg["courses"]:
        if c.get("kind") != "grp" or js_truthy(c.get("parent")):
            out.append(c)
            continue
        chain_raw = cache.get(f"grp/{js_str(c.get('refId', UNDEF))}") if isinstance(cache, dict) else None
        chain = [x for x in js_or(chain_raw, []) if isinstance(x, str) and x.startswith("crs-")]
        out.append({**c, "parent": chain[-1] if chain else None})
    return out


def current_modules(cfg: dict[str, Any] | None = None, file_names_by_course: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Module der ausgewählten Kurse (für Übersicht, Fristen, Ordner)."""
    cfg = cfg if cfg is not None else load_config()
    selected = [c for c in courses_with_parents(cfg) if js_truthy(c.get("selected"))]
    custom, names = js_or(cfg.get("modules"), {}), file_names_by_course or {}
    # Moodle-Kurse bilden eigene Module, nie mit gleichnamigen ILIAS-Kursen verschmolzen (wie das Ordner-Layout;
    # sonst hätten dieselben Kurse in Anzeige und Layout verschiedene Modul-Ids, Prüfer R28)
    moodle = [c for c in selected if claims_moodle(c)]
    if not moodle:
        return build_modules(selected, custom, names)
    a = build_modules([c for c in selected if not claims_moodle(c)], custom, names)
    b = build_modules(moodle, custom, names)
    return {"modules": a["modules"] + b["modules"], "moduleOfCourse": {**a["moduleOfCourse"], **b["moduleOfCourse"]}}


def module_of_fn(module_of_course: dict[Any, Any]):
    """moduleOf() in backend.js: Modul-Ids bleiben, Kurs-Ids → Modul."""

    def module_of(course_id: Any) -> Any:
        if js_str(course_id).startswith("mod-"):
            return course_id
        try:
            return module_of_course.get(course_id, UNDEF)
        except TypeError:
            return UNDEF

    return module_of


def schedule_for(cfg: dict[str, Any], modules: list[dict[str, Any]], module_of_course: dict[Any, Any]) -> dict[str, Any]:
    """Stundenplan aus den Orga-Folien (Wochentermine, eigene Gruppe, gewählte Wahltermine)."""
    return build_schedule(read_json(ORGA_EVENTS, None), cfg, module_of_fn(module_of_course), modules)


def credits_by_module(modules: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Leistungspunkte je Modul aus den Orga-Folien (orga.py). Fundstellen unter „Credits:“ gewinnen, sonst der
    häufigste Wert; der Hauptkurs zählt vor Übung/Gruppe."""
    orga = read_json(ORGA_EVENTS, None)
    out: dict[str, dict[str, Any]] = {}
    if not js_truthy(orga) or not js_truthy(js_get(orga, "courses")):
        return out
    for m in modules:
        ids: list[Any] = []
        for cid in [m["mainCourseId"], *[p["courseId"] for p in m["parts"]]]:
            if js_truthy(cid) and cid not in ids:
                ids.append(cid)
        hits: list[Any] = []
        for cid in ids:
            hits.extend(js_or(js_get(orga["courses"].get(cid), "credits"), []))
        if not hits:
            continue
        pool = [h for h in hits if js_truthy(js_get(h, "labelled"))] or hits
        count: dict[Any, int] = {}
        for h in pool:
            v = js_get(h, "value")
            count[v] = count.get(v, 0) + 1
        value = sorted(count.items(), key=lambda kv: -kv[1])[0][0]
        hit = next(h for h in pool if js_get(h, "value") == value)
        out[m["id"]] = drop_undef({"value": value, "source": js_get(hit, "source"), "evidence": js_get(hit, "evidence")})
    return out


def desired_folders(cfg: dict[str, Any]) -> dict[Any, str]:
    """Gewünschter Ordner eines Kurses: „<Modul>/<Teil>“ bzw. „<Modul>“, wenn das Modul nur einen Teil hat."""
    out: dict[Any, str] = {}
    # Moodle-Kurse bleiben außerhalb des Modul-Layouts (eigener Ordner aus save_setup): ein gleichnamiger ILIAS-Kurs
    # würde sonst mit ihnen zu einem Modul verschmelzen und beide lägen in „<Modul>/Lecture“.
    without_moodle = {**cfg, "courses": [c for c in cfg["courses"] if not claims_moodle(c)]}
    for m in current_modules(without_moodle)["modules"]:
        base = safe_name(m["name"])
        for p in m["parts"]:
            out[p["courseId"]] = f"{base}/{safe_name(p['label'])}" if len(m["parts"]) > 1 else base
    return out


def remove_empty_parents(d: str, stop: str) -> None:
    while d.startswith(stop + "/"):
        try:
            rest = [n for n in os.listdir(d) if n != ".DS_Store"]
            if rest:
                return
            shutil.rmtree(d, ignore_errors=True)
        except OSError:
            return
        d = _dirname(d)


def apply_layout() -> dict[str, Any]:
    """Ordner an die Module anpassen („Uni/Mathe I/Exercises“). Bestehende Ordner werden verschoben, nicht neu geladen.
    Zwei Phasen, damit verschachtelte Ziele („Visualisierung“ → „Visualisierung/Lecture“) sicher klappen:
    erst alle betroffenen Ordner auf temporäre Namen, dann an ihren Platz."""
    cfg = load_config()
    if not js_truthy(cfg.get("targetDir")) or _sync_running():
        return {"ok": False, "moved": []}
    root = _resolve(js_str(cfg["targetDir"]))
    want = desired_folders(cfg)
    moodle_folders = folders_in_use(cfg["courses"], ILIAS)  # Ordner der Moodle-Kurse (Vergleichsform)
    plan: list[dict[str, Any]] = []
    changed = False
    for c in cfg["courses"]:
        target = want.get(c.get("id"))
        if not target or target == c.get("folder", UNDEF):
            continue
        if folder_clash(target, moodle_folders):
            continue  # nie auf, in oder über einen Moodle-Ordner; der Kurs behält seinen Ordner
        frm = _pjoin(root, c["folder"]) if js_truthy(c.get("folder")) else None
        if not frm or not _exists(frm):
            c["folder"] = target  # noch nichts geladen: einfach den neuen Ordner verwenden
            changed = True
            continue
        plan.append({"course": c, "from": frm, "to": _pjoin(root, target), "target": target})
    # Ziele, die schon belegt sind (und nicht selbst verschoben werden), auslassen
    leaving = [p["from"] for p in plan]
    safe = [p for p in plan if not _exists(p["to"]) or p["to"] in leaving or any(p["to"].startswith(f + "/") for f in leaving)]
    moved: list[dict[str, Any]] = []
    staged: list[dict[str, Any]] = []
    try:
        for p in safe:
            tmp = _pjoin(root, f".studi-move-{js_str(p['course'].get('id', UNDEF))}-{now_ms()}")
            os.rename(p["from"], tmp)
            staged.append({**p, "tmp": tmp})
        for p in staged:
            if _exists(p["to"]):
                # Ziel inzwischen belegt (sollte nicht vorkommen): zurück an den alten Ort
                os.makedirs(_dirname(p["from"]), exist_ok=True)
                os.rename(p["tmp"], p["from"])
                continue
            os.makedirs(_dirname(p["to"]), exist_ok=True)
            os.rename(p["tmp"], p["to"])
            moved.append({"from": _relative(root, p["from"]), "to": p["target"]})
            p["course"]["folder"] = p["target"]
            changed = True
        for p in staged:
            remove_empty_parents(_dirname(p["from"]), root)
    except OSError as e:
        log_detail("layout", e)
        # Was schon auf einem temporären Namen liegt, zurückholen
        for p in staged:
            try:
                if _exists(p["tmp"]):
                    os.makedirs(_dirname(p["from"]), exist_ok=True)
                    os.rename(p["tmp"], p["from"])
            except OSError:
                pass  # bleibt als .studi-move-… liegen, nichts geht verloren
    if changed:
        _save_config(cfg)
    return {"ok": True, "moved": moved}


# ------------------------------------------------------------------ Neu / gesehen


def read_seen() -> dict[str, Any]:
    data = read_json(SEEN, {"seen": {}})
    seen = nullish(js_get(data, "seen"), {})
    return seen if isinstance(seen, dict) else {}


def mark_seen(ids: Any = UNDEF) -> dict[str, Any]:
    """markSeen() in backend.js."""
    if not isinstance(ids, list):
        return {"ok": False}
    data = read_json(SEEN, {"seen": {}})
    if not isinstance(data, dict):
        data = {"seen": {}}
    data["seen"] = nullish(data.get("seen"), {})
    now = now_ms()
    for i in ids[:5000]:
        if isinstance(i, str):
            data["seen"][i] = now
    # Alte Einträge aufräumen
    for i, t in list(data["seen"].items()):
        age = now - js_number(t) if not isinstance(t, (list, dict)) else float("nan")
        if age == age and age > 120 * 86_400_000:
            del data["seen"][i]
    _write_json(SEEN, data)
    return {"ok": True}


def recent_changes() -> tuple[set[str], dict[str, Any]]:
    """Neue und geänderte Dateien der letzten Tage (aus runs.jsonl). Der erste Import eines Kurses zählt nicht als „neu“.
    → (added: {"<kursId>\\0<pfad>"}, changed: {… → alte Fassung})"""
    runs = read_runs(400)
    since = now_ms() / 1000 - NEW_DAYS * 86400
    first_seen: set[str] = set()
    added: set[str] = set()
    changed: dict[str, Any] = {}
    for r in runs:
        if not isinstance(r, dict):
            r = {}
        initial = {js_str(x) if not isinstance(x, str) else x for x in js_or(r.get("initialCourses"), [])}
        for cid in js_or(r.get("courses"), {}):
            if cid not in first_seen:
                initial.add(cid)  # erster Lauf mit diesem Kurs = erster Import
                first_seen.add(cid)
        if js_number(js_or(r.get("end"), 0)) < since:
            continue
        for a in js_or(r.get("added"), []):
            if js_get(a, "course") not in initial:
                added.add(f"{js_str(js_get(a, 'course'))}\x00{js_str(js_get(a, 'path'))}")
        for c in js_or(r.get("changed"), []):
            changed[f"{js_str(js_get(c, 'course'))}\x00{js_str(js_get(c, 'path'))}"] = nullish(js_get(c, "previous"), None)
    return added, changed


# ------------------------------------------------------------------ Dateien

KINDS = {"pdf": "pdf", "zip": "zip", "rar": "zip", "7z": "zip", "doc": "doc", "docx": "doc", "odt": "doc", "ppt": "doc", "pptx": "doc", "xls": "doc", "xlsx": "doc"}
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def format_size(b: int) -> str:
    if b < 1024:
        return f"{b} B"
    if b < 1024 * 1024:
        return f"{js_round(b / 1024)} KB"
    if b < 1024**3:
        return f"{js_to_fixed(b / 1024 / 1024, 1)} MB"
    return f"{js_to_fixed(b / 1024**3, 1)} GB"


def format_date(ms: int) -> str:
    """formatDate() in backend.js (en-US: „Today, 7:43 PM“, „Yesterday“, „Nov 3“, „Nov 3, 2025“)."""
    now = local_now()
    d = local_from_ms(ms)
    h12 = d.hour % 12 or 12
    time_s = f"{h12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"
    diff = js_round((local_midnight_ms(now.date()) - local_midnight_ms(d.date())) / 86_400_000)
    if diff == 0:
        return f"Today, {time_s}"
    if diff == 1:
        return "Yesterday"
    if d.year == now.year:
        return f"{_MONTHS[d.month - 1]} {d.day}"
    return f"{_MONTHS[d.month - 1]} {d.day}, {d.year}"


def _mtime_ms(st: os.stat_result) -> int:
    """Stats.mtime.getTime() in Node: Math.round(sec * 1e3 + nsec / 1e6)."""
    sec, nsec = divmod(st.st_mtime_ns, 1_000_000_000)
    return js_round(sec * 1e3 + nsec / 1e6)


def _walk(d: str, base: str, out: list[dict[str, Any]]) -> None:
    """walk() in backend.js. Node liest Ordner nach Bytes sortiert (libuv scandir + strcmp)."""
    try:
        entries = list(os.scandir(d))
    except OSError:
        return
    entries.sort(key=lambda e: os.fsencode(e.name))
    for e in entries:
        if e.name.startswith("."):
            continue
        full = _pjoin(d, e.name)
        if e.is_dir(follow_symlinks=False):
            _walk(full, base, out)
        elif e.is_file(follow_symlinks=False):
            st = os.stat(full)
            out.append({"full": full, "rel": _relative(base, full), "size": st.st_size, "mtime": _mtime_ms(st)})


def moodle_course_url(cfg: dict[str, Any], course: dict[str, Any]) -> str | None:
    """moodleCourseUrl() in backend.js: Adresse der Moodle-Kursseite (nur gültige Seite aus dem Block moodle)."""
    block = cfg.get("moodle") if isinstance(cfg.get("moodle"), dict) else {}
    url = block.get("url")
    if not moodle_url_ok(url) or course_source(course) != MOODLE:
        return None
    return f"{url}/course/view.php?id={course['refId']}"


def get_files() -> list[dict[str, Any]]:
    """listFiles() in backend.js: Module mit Dateien je Art („Lecture slides“, „Exercises“ …), nach Nummer/Name sortiert."""
    cfg = load_config()
    if not js_truthy(cfg.get("targetDir")):
        return []
    added, changed = recent_changes()
    seen = read_seen()

    # Dateien je Kurs einlesen
    per_course: dict[Any, dict[str, Any]] = {}
    for c in [x for x in cfg["courses"] if js_truthy(x.get("selected"))]:
        root = _pjoin(js_str(cfg["targetDir"]), js_str(c["folder"]) if js_truthy(c.get("folder")) else folder_name(js_str(c.get("title", UNDEF))))
        files: list[dict[str, Any]] = []
        _walk(root, root, files)
        per_course[c.get("id")] = {"root": root, "files": files}
    names = {cid: [_basename(f["rel"]) for f in v["files"]] for cid, v in per_course.items()}
    built = current_modules(cfg, names)
    modules, module_of_course = built["modules"], built["moduleOfCourse"]
    slots_by_module = schedule_for(cfg, modules, module_of_course)["slotsByModule"]
    credits = credits_by_module(modules)
    shapes = nullish(js_get(read_json(PDF_SHAPES, {}), "files"), {})
    if not isinstance(shapes, dict):
        shapes = {}

    out = []
    for m in modules:
        cats: dict[str, list[dict[str, Any]]] = {}
        seen_files: set[str] = set()  # dieselbe Datei in Übung und Gruppe (gleicher Name + Größe) nur einmal zeigen
        total = 0
        for part in m["parts"]:
            pc = per_course.get(part["courseId"])
            if not pc:
                continue
            for f in pc["files"]:
                name = _basename(f["rel"])
                dup_key = f"{name.lower()}\x00{f['size']}"
                if dup_key in seen_files:
                    continue
                seen_files.add(dup_key)
                total += 1
                dname = _dirname(f["rel"])
                folder = "" if dname == "." else dname
                cat = category_of(name, folder, part["label"])
                fid = f"{js_str(part['courseId'])}:{f['rel']}"
                key = f"{js_str(part['courseId'])}\x00{f['rel']}"
                ext = _extname(name)[1:].lower()
                prev = nullish(changed.get(key), UNDEF)
                sh = shapes.get(f["full"])
                shape = nullish(js_get(sh, "shape"), UNDEF)
                pages = nullish(js_get(sh, "pages"), UNDEF)
                cats.setdefault(cat, []).append(drop_undef({
                    "id": fid,
                    "name": name,
                    "kind": KINDS.get(ext, "other"),
                    "size": format_size(f["size"]),
                    "updated": format_date(f["mtime"]),
                    "isNew": key in added and not js_truthy(seen.get(fid)),
                    "isChanged": key in changed and not js_truthy(seen.get(fid)),
                    "previousVersion": prev,
                    "path": f["full"],
                    "shape": shape,
                    "pages": pages,
                    "modifiedAt": f["mtime"],
                    "part": part["label"] if len(m["parts"]) > 1 else None,
                    "where": folder,
                    "unit": unit_number(name, folder),
                    "category": cat,
                }))
        folders = []
        for c in CATEGORY_ORDER:
            if c not in cats:
                continue
            files_sorted = sorted(
                cats[c],
                key=lambda a: (999 if a["unit"] is None else a["unit"], collation_key(a["name"], numeric=True), collation_key(a["path"])),
            )
            folders.append({"id": f"{m['id']}:{c}", "name": CATEGORY_LABEL[c], "category": c, "files": files_sorted})
        first = per_course.get(m["parts"][0]["courseId"])
        if len(m["parts"]) > 1 and first:
            module_folder = _dirname(first["root"])
        elif first:
            module_folder = first["root"]
        else:
            module_folder = _pjoin(js_str(cfg["targetDir"]), safe_name(m["name"]))
        main = next((c for c in cfg["courses"] if c.get("id") == m["mainCourseId"]), None)
        out.append({
            "id": m["id"],
            "name": m["name"],
            "fullName": m["fullName"],
            "autoName": m["autoName"],
            "renamed": m["renamed"],
            "color": m["color"],
            "semester": m["semester"],
            "lecturer": "",
            "total": total,
            "folder": module_folder,
            # Moodle-Modul: kein ILIAS-Link, sondern lmsUrl zur Moodle-Seite des Kurses (wie backend.js)
            "iliasUrl": f"https://www.ilias.uni-koeln.de/ilias/goto.php/{js_str(main.get('kind', UNDEF))}/{js_str(main.get('refId', UNDEF))}" if main and not claims_moodle(main) else None,
            **({"lmsUrl": moodle_course_url(cfg, main)} if main and claims_moodle(main) else {}),
            "parts": [
                {"courseId": p["courseId"], "label": p["label"], "folder": per_course[p["courseId"]]["root"] if p["courseId"] in per_course else None}
                for p in m["parts"]
            ],
            "slots": js_or(slots_by_module.get(m["id"]), []),
            "credits": credits.get(m["id"]),
            "folders": folders,
        })
    return js_json(out)


# ------------------------------------------------------------------ Module anpassen


def _valid_module_id(mid: Any) -> bool:
    return isinstance(mid, str) and mid.startswith("mod-")


_WS_RUN = jsre(r"\s+")


def rename_module(mid: Any = UNDEF, name: Any = UNDEF) -> dict[str, Any]:
    """Modul umbenennen (leer = automatischer Name). Der Ordner zieht mit."""
    if not _valid_module_id(mid):
        return {"ok": False, "code": "invalid", "message": "Unknown course."}
    clean = u16slice(js_trim(_WS_RUN.sub(" ", name)), 0, 40) if isinstance(name, str) else ""
    cfg = load_config()
    cfg["modules"] = js_or(cfg.get("modules"), {})
    entry = dict(cfg["modules"].get(mid) or {}) if isinstance(cfg["modules"].get(mid), dict) else {}
    cfg["modules"][mid] = entry
    if clean:
        entry["name"] = clean
    else:
        entry.pop("name", None)
    _save_config(cfg)
    layout = apply_layout()
    return {"ok": True, "moved": len(layout["moved"]), "deferred": not layout["ok"]}


def set_module_color(mid: Any = UNDEF, color: Any = UNDEF) -> dict[str, Any]:
    if not _valid_module_id(mid):
        return {"ok": False, "code": "invalid", "message": "Unknown course."}
    cfg = load_config()
    cfg["modules"] = js_or(cfg.get("modules"), {})
    entry = dict(cfg["modules"].get(mid) or {}) if isinstance(cfg["modules"].get(mid), dict) else {}
    cfg["modules"][mid] = entry
    if isinstance(color, str) and color in COLORS:
        entry["color"] = color
    else:
        entry.pop("color", None)
    _save_config(cfg)
    return {"ok": True}


# ------------------------------------------------------------------ Einrichtung (main.js)


def _password_for(username: str) -> str:
    from .session import _password_for as pw

    return pw(username)


def fetch_ilias_courses() -> list[dict[str, Any]]:
    """Wie der Helfer-Befehl `courses` (cmd_courses in __main__.py), aber im selben Prozess."""
    from ..common import load_config as helper_config
    from ..ilias import list_courses as ilias_list_courses
    from ..ilias import login

    username = helper_config().get("username")
    if not username:
        raise AppError("not_logged_in", "You are not signed in. Please sign in again.")
    session = login(username, _password_for(username))
    return ilias_list_courses(session)


def courses_payload(raw: list[dict[str, Any]], source: str = ILIAS) -> dict[str, Any]:
    """coursesPayload() in desktop/lib/setup.js (nach dem Helfer-Aufruf): Auswahl aus config.json, Module für die
    Einrichtung; `source` = Quelle der Liste."""
    cfg = load_config()
    saved = {c.get("id"): c for c in cfg["courses"]}
    # Erste Einrichtung = noch kein Kurs dieser Quelle gespeichert (bei ILIAS zählen ungültige Einträge wie bisher mit)
    if source == ILIAS:
        first_setup = not any(course_source(c) != MOODLE for c in cfg["courses"])
    else:
        first_setup = not any(course_source(c) == MOODLE for c in cfg["courses"])
    courses = []
    for c in raw:
        s = saved.get(c.get("id"))
        courses.append(drop_undef({
            "id": js_get(c, "id"),
            "kind": js_get(c, "kind"),
            "refId": js_get(c, "refId"),
            "title": js_get(c, "title"),
            "semester": js_get(c, "semester"),
            "parent": nullish(js_get(c, "parent"), None),
            "suggested": js_get(c, "suggested"),
            "selected": js_truthy(s.get("selected")) if s else (js_get(c, "suggested") if first_setup else False),
            "videos": js_truthy(s.get("videos")) if s else False,
        }))
    # Module für die Einrichtung: Kurs + Übung + Übungsgruppe als eine Kachel.
    modules = build_modules(courses, js_or(cfg.get("modules"), {}))["modules"]
    by_id = {c.get("id"): c for c in courses}
    out = []
    for m in modules:
        parts = [by_id.get(p["courseId"]) for p in m["parts"]]
        groups_only = all(p.get("kind") == "grp" for p in parts)
        out.append({
            "id": m["id"],
            "name": m["name"],
            "fullName": m["fullName"],
            "semester": m["semester"],
            "parts": [{"courseId": p["courseId"], "label": p["label"]} for p in m["parts"]],
            # Vorschlag: aktuelles Semester und mindestens ein richtiger Kurs (Gruppen wie „Altklausuren“ nur auf Wunsch)
            "suggested": m["semester"] == "current" and not groups_only and any(js_truthy(p.get("suggested")) or p.get("kind") == "crs" for p in parts),
            "selected": any(js_truthy(p.get("selected")) for p in parts),
            "videos": any(js_truthy(p.get("videos")) for p in parts),
        })
    return js_json({"ok": True, "courses": courses, "modules": out})


def list_courses() -> dict[str, Any]:
    """listCourses() in main.js."""
    try:
        raw = fetch_ilias_courses()
    except AppError as e:
        return {"ok": False, "code": e.code, "message": e.message}
    except Exception as e:  # noqa: BLE001 – wie der Helfer: verständlicher Satz, Technik ins Log
        log_detail("courses", e)
        return {"ok": False, "code": "internal", "message": MSG_INTERNAL}
    return courses_payload(raw)


def list_moodle_courses() -> dict[str, Any]:
    """moodleCourses() in main.js (Helfer-Befehl moodle-courses), im selben Prozess."""
    if not moodle_switch(load_config(), os.environ):
        return {"ok": False, "code": "invalid", "message": "Moodle is turned off."}
    try:
        from ..moodle import account

        raw = account.courses(load_config())
    except AppError as e:
        return {"ok": False, "code": e.code, "message": e.message}
    except Exception as e:  # noqa: BLE001 – wie der Helfer: verständlicher Satz, Technik ins Log
        log_detail("moodle-courses", e)
        return {"ok": False, "code": "internal", "message": MSG_INTERNAL}
    return courses_payload(raw, MOODLE)


def clear_moodle_state() -> None:
    """Stand der Moodle-Kurse löschen (Pfad-Gedächtnis je Kurs, Fristen): gehört zu einem Konto."""
    for path in (DATA_DIR / "moodle-state", DATA_DIR / "moodle-deadlines.json"):  # wie fs.rmSync(recursive, force)
        if path.is_symlink() or path.is_file():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            shutil.rmtree(path, ignore_errors=True)


def apply_moodle_login(account: dict[str, Any]) -> dict[str, Any]:
    """applyMoodleLogin() in desktop/lib/setup.js: Konto in config.json; anderes Konto → Moodle-Kurse und Stand weg."""
    cfg = load_config()
    prev = cfg.get("moodle") if isinstance(cfg.get("moodle"), dict) else {}
    same = prev.get("url", UNDEF) == account["url"] and prev.get("username", UNDEF) == account["username"]
    if not same:
        cfg["courses"] = kept_on_save(cfg["courses"], MOODLE)
        clear_moodle_state()
    if not ilias_account(cfg):  # nur Moodle: gewählte ILIAS-Kurse abwählen (wie setup.js, Prüfer 07.12.)
        cfg["courses"] = [{**c, "selected": False} if isinstance(c, dict) and js_truthy(c.get("selected"))
                          and not claims_moodle(c) else c for c in cfg["courses"]]
    block: dict[str, Any] = {"enabled": prev["enabled"]} if "enabled" in prev else {}
    block.update({"url": account["url"], "username": account["username"], "login": account["login"]})
    cfg["moodle"] = block
    _save_config(cfg)
    return {"ok": True, "url": account["url"], "username": account["username"], "cleared": not same}


def apply_moodle_logout() -> dict[str, Any]:
    """applyMoodleLogout() in desktop/lib/setup.js: Anmeldeart weg, Adresse und Name bleiben, Kurse bleiben."""
    cfg = load_config()
    prev = cfg.get("moodle")
    if not isinstance(prev, dict):
        return {"ok": True}
    cfg["moodle"] = {k: prev[k] for k in ("enabled", "url", "username") if k in prev}
    _save_config(cfg)
    return {"ok": True}


def moodle_status(cfg: dict[str, Any], env: Any = None) -> dict[str, Any] | None:
    """moodleStatus() in desktop/lib/setup.js: Moodle-Teil von getStatus, nur mit Schalter an."""
    if not moodle_switch(cfg, os.environ if env is None else env):
        return None
    block = cfg.get("moodle") if isinstance(cfg.get("moodle"), dict) else {}
    found = moodle_account(cfg)
    return {
        "signedIn": found is not None,
        "url": block.get("url") if isinstance(block.get("url"), str) else None,
        "username": block.get("username") if isinstance(block.get("username"), str) else None,
        "login": found["login"] if found else None,
    }


def is_configured(cfg: dict[str, Any], env: Any = None) -> bool:
    """isConfigured() in desktop/lib/setup.js: Zielordner und ein gewählter Kurs, der auch abgerufen wird."""
    if not js_truthy(cfg.get("targetDir")):
        return False
    courses = cfg.get("courses") if isinstance(cfg.get("courses"), list) else []
    if any(isinstance(c, dict) and js_truthy(c.get("selected")) and not claims_moodle(c) for c in courses):
        return True
    return len(courses_of(cfg, MOODLE, os.environ if env is None else env)) > 0


_COURSE_ID = jsre(r"^(crs|grp)-\d+$")
_PARENT_ID = jsre(r"^crs-\d+$")


def save_setup(setup: Any = UNDEF) -> dict[str, Any]:
    """saveSetup() in desktop/lib/setup.js: Zielordner und Kursauswahl einer Quelle (`source` fehlt/„ilias“ oder
    „moodle“). Ordnernamen werden einmal vergeben und bleiben dann stabil; die Kurse der anderen Quelle bleiben."""
    cfg = load_config()
    if not isinstance(setup, dict) or not isinstance(setup.get("courses"), list):
        return {"ok": False, "code": "invalid", "message": "Invalid setup."}
    source = ILIAS if setup.get("source") is None else setup.get("source")
    if source not in (ILIAS, MOODLE):
        return {"ok": False, "code": "invalid", "message": "Invalid setup."}
    if source == MOODLE and not moodle_switch(cfg, os.environ):
        return {"ok": False, "code": "invalid", "message": "Moodle is turned off."}
    if source == MOODLE and moodle_account(cfg) is None:
        return {"ok": False, "code": "not_logged_in", "message": "You are not signed in to Moodle."}
    target_dir = js_or(setup.get("targetDir"), js_or(cfg.get("targetDir"), str(DEFAULT_TARGET)))
    if not isinstance(target_dir, str):
        raise TypeError("targetDir must be a string")  # path.isAbsolute wirft in Node genauso
    if not target_dir.startswith("/"):
        return {"ok": False, "code": "invalid", "message": "The destination folder must be an absolute path."}
    # Gespeicherte Ordner: ILIAS wie bisher aus allen Einträgen, Moodle nur aus gültigen Moodle-Kursen.
    own = cfg["courses"] if source == ILIAS else [c for c in cfg["courses"] if course_source(c) == MOODLE]
    saved = {c.get("id"): c for c in own}
    # Ordner, die stehen bleiben (andere Quelle, auch lockere ILIAS-Einträge): nichts darauf, darin oder darüber.
    other = folders_in_use(cfg["courses"], source)
    # Untereinander vergleicht ILIAS wie bisher ohne Groß/klein, Moodle in Vergleichsform (wie APFS).
    own_key = (lambda f: f.lower()) if source == ILIAS else folder_key
    used: set[str] = set()

    def taken(f: str) -> bool:
        return own_key(f) in used or folder_clash(f, other)

    courses = []
    for c in setup["courses"]:
        cid = c.get("id") if isinstance(c, dict) else None
        ref = js_str(c.get("refId", UNDEF)) if isinstance(c, dict) else ""
        if source == ILIAS:
            if not isinstance(cid, str) or not _COURSE_ID.search(cid) or ref != cid.split("-")[1]:
                continue
        elif course_source({"id": cid, "refId": ref}) != MOODLE:
            continue
        title = js_str(c.get("title", UNDEF)) if source == ILIAS else clean_title(js_str(c.get("title", UNDEF)))
        # Ein gespeicherter Ordner bleibt, solange er keinen bleibenden Ordner berührt; sonst neu aus dem Titel (ohne
        # „/“), damit der Zusatz sicher aus einem fremden Baum herausführt (sonst endlose Schleife, Prüfer R28).
        prev = saved.get(cid)
        prev_folder = prev.get("folder") if isinstance(prev, dict) and js_truthy(prev.get("folder")) else None
        base = prev_folder if prev_folder and not folder_clash(prev_folder, other) else folder_name(title)
        folder = base
        if taken(folder):
            folder = f"{base} ({ref})"
        n = 2
        while taken(folder):
            folder = f"{base} ({ref}, {n})"
            n += 1
        used.add(own_key(folder))
        sem = c.get("semester", UNDEF)
        semester = sem if sem in ("current", "past", "unknown") else UNDEF
        if source == ILIAS:
            parent = c.get("parent")
            courses.append(drop_undef({
                "id": cid,
                "kind": "grp" if c.get("kind") == "grp" else "crs",
                "refId": ref,
                "title": title,
                "folder": folder,
                "semester": semester,
                "parent": parent if isinstance(parent, str) and _PARENT_ID.search(parent) else None,
                "selected": js_truthy(c.get("selected")),
                "videos": js_truthy(c.get("videos")),
            }))
        else:
            courses.append(drop_undef({
                "id": cid,
                "source": MOODLE,
                "kind": "crs",
                "refId": ref,
                "title": title,
                "folder": folder,
                "semester": semester,
                "parent": None,
                "selected": js_truthy(c.get("selected")),
            }))
    cfg["targetDir"] = target_dir
    kept = kept_on_save(cfg["courses"], source)
    cfg["courses"] = courses + kept if source == ILIAS else kept + courses
    first_schedule = not SCHEDULE_SET.exists()
    if first_schedule:
        cfg["schedule"] = {"enabled": True, "time": "07:00"}
        SCHEDULE_SET.parent.mkdir(parents=True, exist_ok=True)
        SCHEDULE_SET.write_text("", encoding="utf-8")
    _save_config(cfg)
    # Ordner an die Module anpassen („Uni/Mathe I/Exercises“), bestehende werden verschoben.
    apply_layout()
    return {"ok": True}
