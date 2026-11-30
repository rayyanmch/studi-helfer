"""Abgleich zwischen Geräten auf dem iPad: Port von desktop/lib/sync-files.js (window.studi.sync, docs/sync.md).

Marken der Datendateien, Dateien lesen, Änderungen auf erlaubten Wegen anwenden (Werte gesäubert mit denselben Regeln
wie die Aktionen: clean_event, Namensregel von rename_module, Farbliste …), danach Folgen auslösen, und die PDFs der
Lernzettel hoch- und herunterladen. Node ist die Quelle der Wahrheit; mobile/parity/sync_parity.py vergleicht beide.

Folgen: Ordner neu ordnen (apply_layout) und Kalender-Abos im Hintergrund neu holen passieren hier. Ereignisse an die
Oberfläche gibt es auf dem iPad nicht: ios-backend.ts liest „effects“ aus der Antwort und lädt Fristen/Dateien neu.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import ssl
import threading
import urllib.error
import urllib.request
from typing import Any, Callable
from urllib.parse import urlsplit

from ..common import DATA_DIR, log_detail
from .deadlines import clean_event
from .files import COLORS, _WS_RUN, apply_layout
from .jscompat import UNDEF, is_integer, js_json, js_or, js_str, js_trim, js_truthy, jsre, now_ms, nullish, u16len, u16slice
from .store import load_config, read_json, write_json
from .study import SHEETS, local_pdf, pdf_path_for, today, write_compact

MAX_BLOB = 25 * 1024 * 1024  # wie der Speicher-Bucket „sheets“
BAD_KEYS = {"__proto__", "constructor", "prototype"}
LOG_DAYS = 400  # fremde Lernstatistik nur so weit zurück
OPS = {"set", "del", "put", "pull", "add", "rm"}
EFFECT_ORDER = ["layout", "calendars", "deadlines", "files"]
_ISO_DAY = jsre(r"^\d{4}-\d{2}-\d{2}$")
_SHA = jsre(r"^[0-9a-f]{64}$")
_CARD_ID = jsre(r"^[0-9a-f]{16}:\d+$")
_DEVICE_ID = jsre(r"^[a-z0-9]{12}$")
_CAL_ID = jsre(r"^cal-[0-9a-z]{1,16}$")
_CAL_URL = jsre(r"^(https?|webcals?):\/\/\S", "i")
_WEEK_KEY = jsre(r"^w\d{1,2}$")
_SHEET_ID = jsre(r"^[A-Za-z0-9_-]+$")


def _fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "code": code, "message": message}


def _ok_key(k: Any, mx: int) -> bool:
    return isinstance(k, str) and 0 < u16len(k) <= mx and k not in BAD_KEYS


def _ok_count(n: Any) -> bool:
    return is_integer(n) and n >= 0


def _finite(n: Any) -> bool:
    return isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)


def _text(v: Any) -> str:
    """JSON.stringify(v) zum Vergleichen (Schlüsselreihenfolge zählt, 1 ≠ true)."""
    return json.dumps(js_json(v), ensure_ascii=False, separators=(",", ":"))


def _stamp(path: Any) -> str:
    """Wie `${st.mtimeMs}:${st.size}` in Node."""
    from .jscompat import js_num_str

    try:
        st = os.stat(path)
    except OSError:
        return ""
    sec, nsec = divmod(st.st_mtime_ns, 1_000_000_000)
    return f"{js_num_str(sec * 1e3 + nsec / 1e6)}:{st.st_size}"


# ------------------------------------------------------------------ Wege je Datei


def _patch_done(data: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if path[0] != "done" or len(path) != 2 or not _ok_key(path[1], 300):  # Id-Regel wie setDeadlineDone
        return False
    if not isinstance(data.get("done"), dict):
        data["done"] = {}
    if op["op"] == "set" and _ok_count(op.get("value")):
        data["done"][path[1]] = op["value"]
    elif op["op"] == "del":
        data["done"].pop(path[1], None)
    else:
        return False
    return True


def _patch_custom_events(data: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if len(path) != 1:
        return False
    if not isinstance(data.get("events"), list):
        data["events"] = []
    if not isinstance(data.get("hidden"), list):
        data["hidden"] = []
    if path[0] == "events":
        if op["op"] == "pull":
            data["events"] = [e for e in data["events"] if not (isinstance(e, dict) and e.get("id") == op["id"])]
            return True
        v = op.get("value")
        if op["op"] != "put" or not isinstance(v, dict) or v.get("id") != op["id"]:
            return False
        clean = clean_event(v)
        if not clean:
            return False
        i = next((k for k, e in enumerate(data["events"]) if isinstance(e, dict) and e.get("id") == clean["id"]), -1)
        if i >= 0:
            data["events"][i] = clean
        elif len(data["events"]) < 500:  # Obergrenze wie saveCustomEvent
            data["events"].append(clean)
        else:
            return False
        return True
    if path[0] == "hidden":
        v = op.get("value")
        if not isinstance(v, str) or not v or u16len(v) > 300 or v == "*":  # Regeln wie setEventHidden
            return False
        if op["op"] == "add":
            if v not in data["hidden"]:
                data["hidden"].append(v)
            data["hidden"] = data["hidden"][-2000:]
        elif op["op"] == "rm":
            data["hidden"] = [h for h in data["hidden"] if h != v]
        else:
            return False
        return True
    return False


def _patch_seen(data: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if path[0] != "seen" or len(path) != 2 or not _ok_key(path[1], 1000):
        return False
    if not isinstance(data.get("seen"), dict):
        data["seen"] = {}
    key = path[1]
    if op["op"] == "set" and _ok_count(op.get("value")):
        cur = data["seen"].get(key)
        data["seen"][key] = cur if isinstance(cur, (int, float)) and not isinstance(cur, bool) and cur > op["value"] else op["value"]
    elif op["op"] == "del":
        data["seen"].pop(key, None)
    else:
        return False
    return True


def _patch_config(cfg: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    way = path[0]
    mod = path[1] if len(path) > 1 else UNDEF
    field = path[2] if len(path) > 2 else UNDEF
    if len(path) > 3:
        return False
    kind = op["op"]
    v = op.get("value", UNDEF)
    if way == "slotChoices":
        # Regeln wie setSlotChoice: Modul „mod-…“, Schlüssel bis 80 Zeichen, leere Liste → Eintrag weg
        if field is not UNDEF or not _ok_key(mod, 100) or not mod.startswith("mod-"):
            return False

        def ok_slot(k: Any) -> bool:
            return isinstance(k, str) and u16len(k) <= 80

        if not isinstance(cfg.get("slotChoices"), dict):
            cfg["slotChoices"] = {}
        cur = cfg["slotChoices"].get(mod)
        cur = cur if isinstance(cur, list) else []
        if kind == "add" and ok_slot(v):
            nxt = cur if v in cur else [*cur, v]
        elif kind == "rm" and isinstance(v, str):
            nxt = [k for k in cur if k != v]
        elif kind == "set" and isinstance(v, list) and all(ok_slot(k) for k in v):
            nxt = list(dict.fromkeys(v))
        elif kind == "del":
            nxt = []
        else:
            return False
        if nxt:
            cfg["slotChoices"][mod] = nxt
        else:
            cfg["slotChoices"].pop(mod, None)
        return True
    if way == "modules":
        if not _ok_key(mod, 100) or not mod.startswith("mod-"):
            return False
        if not isinstance(cfg.get("modules"), dict):
            cfg["modules"] = {}
        entry = dict(cfg["modules"][mod]) if isinstance(cfg["modules"].get(mod), dict) else {}
        if field == "name" and kind == "set" and isinstance(v, str):
            clean = u16slice(js_trim(_WS_RUN.sub(" ", v)), 0, 40)  # Namensregel wie renameModule
            if clean:
                entry["name"] = clean
            else:
                entry.pop("name", None)
        elif field == "color" and kind == "set" and isinstance(v, str) and v in COLORS:
            entry["color"] = v
        elif field in ("name", "color") and kind == "del":
            entry.pop(field, None)
        else:
            return False
        if entry:
            cfg["modules"][mod] = entry
        else:
            cfg["modules"].pop(mod, None)
        return True
    if way == "calendars" and mod is UNDEF:
        if not isinstance(cfg.get("calendars"), list):
            cfg["calendars"] = []
        if kind == "pull":
            cfg["calendars"] = [c for c in cfg["calendars"] if not (isinstance(c, dict) and c.get("id") == op["id"])]
            return True
        if kind != "put" or not _CAL_ID.search(op["id"]) or not isinstance(v, dict) or v.get("id") != op["id"] or not isinstance(v.get("url"), str):
            return False
        url = js_trim(v["url"])
        if u16len(url) > 2000 or not _CAL_URL.search(url):
            return False
        cal = {"id": op["id"], "url": url, "name": u16slice(js_trim(js_str(js_or(v.get("name", UNDEF), ""))), 0, 40) or "Calendar"}  # wie saveCalendar
        i = next((k for k, c in enumerate(cfg["calendars"]) if isinstance(c, dict) and c.get("id") == op["id"]), -1)
        if i >= 0:
            cfg["calendars"][i] = cal
        elif len(cfg["calendars"]) < 50:
            cfg["calendars"].append(cal)
        else:
            return False
        return True
    return False  # u. a. „courses“: wird nie geschrieben (nur Vorauswahl für die Einrichtung)


def _patch_cards(data: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if len(path) != 1 or not _CARD_ID.search(path[0]):
        return False
    if op["op"] == "del":
        data.pop(path[0], None)
        return True
    v = op.get("value")
    if op["op"] != "set" or not isinstance(v, dict) or not _ok_count(v.get("box")) or v["box"] > 5 or not _ok_count(v.get("reviews")):
        return False
    due = v.get("due")
    if due is not None and not (isinstance(due, str) and _ISO_DAY.search(due)):
        return False
    card: dict[str, Any] = {"box": v["box"], "reviews": v["reviews"]}
    if due is not None:
        card["due"] = due
    if v.get("suspended") is True:
        card["suspended"] = True
    data[path[0]] = card
    return True


def _patch_analyses(data: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if len(path) != 1 or not _SHA.search(path[0]):
        return False
    if op["op"] == "del":
        data.pop(path[0], None)
        return True
    v = op.get("value")
    if op["op"] != "set" or not isinstance(v, dict) or not isinstance(v.get("cards"), list) or not all(isinstance(c, dict) for c in v["cards"]):
        return False
    data[path[0]] = {k: x for k, x in v.items() if k != "id"}  # die Kurz-Id bildet get() selbst
    return True


def _cut(x: Any, n: int) -> str:
    return u16slice(js_str(nullish(x, "")), 0, n)


def _clean_glossary_entry(e: dict[str, Any]) -> dict[str, Any]:
    """Eigener Glossar-Eintrag, Regeln wie glossarySave in study.js."""
    from .jscompat import js_number

    at = js_number(e.get("at", UNDEF))
    return {
        "id": _cut(e.get("id", UNDEF), 64),
        "kind": "formula" if e.get("kind") == "formula" else "term",
        "term": _cut(e.get("term", UNDEF), 300),
        "definition": _cut(e.get("definition", UNDEF), 4000),
        "note": _cut(e.get("note", UNDEF), 1000),
        "at": at if js_truthy(at) else now_ms(),
    }


def _clean_glossary_edit(v: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if v.get("term") is not None:
        out["term"] = _cut(v["term"], 300)
    if v.get("definition") is not None:
        out["definition"] = _cut(v["definition"], 4000)
    if js_truthy(v.get("hidden", UNDEF)):
        out["hidden"] = True
    return out


def _patch_glossary(data: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if len(path) > 3 or not _ok_key(path[0], 100):
        return False
    mod = path[0]
    part = path[1] if len(path) > 1 else UNDEF
    key = path[2] if len(path) > 2 else UNDEF
    g = data[mod] if isinstance(data.get(mod), dict) else {}
    custom = list(g["custom"]) if isinstance(g.get("custom"), list) else []
    edits = dict(g["edits"]) if isinstance(g.get("edits"), dict) else {}
    v = op.get("value")
    if part == "custom" and key is UNDEF:
        if op["op"] == "pull":
            custom = [e for e in custom if not (isinstance(e, dict) and e.get("id") == op["id"])]
        elif op["op"] == "put" and u16len(op["id"]) <= 64 and isinstance(v, dict):
            entry = _clean_glossary_entry({**v, "id": op["id"]})
            i = next((k for k, e in enumerate(custom) if isinstance(e, dict) and e.get("id") == entry["id"]), -1)
            if i >= 0:
                custom[i] = entry
            elif len(custom) < 2000:
                custom.append(entry)
            else:
                return False
        else:
            return False
    elif part == "edits" and _ok_key(key, 400):
        if op["op"] == "set" and isinstance(v, dict):
            edits[key] = _clean_glossary_edit(v)
        elif op["op"] == "del":
            edits.pop(key, None)
        else:
            return False
    else:
        return False
    if custom or edits:
        data[mod] = {"custom": custom, "edits": edits}
    else:
        data.pop(mod, None)
    return True


def _patch_week_titles(data: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if len(path) != 1 or not _ok_key(path[0], 100):
        return False
    if op["op"] == "del":
        data.pop(path[0], None)
        return True
    v = op.get("value")
    if op["op"] != "set" or not isinstance(v, dict) or not isinstance(v.get("sig"), str) or u16len(v["sig"]) > 128 or not isinstance(v.get("titles"), dict):
        return False
    titles = {k: u16slice(t, 0, 60) for k, t in v["titles"].items() if _WEEK_KEY.search(k) and isinstance(t, str)}
    data[path[0]] = {"sig": v["sig"], "titles": titles, "at": v["at"] if _finite(v.get("at")) else 0}
    return True


def _patch_log(log: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if path[0] != "remote" or len(path) < 2 or len(path) > 4 or not _DEVICE_ID.search(path[1]):
        return False
    dev = path[1]
    if not isinstance(log.get("remote"), dict):
        log["remote"] = {}
    if len(path) == 2:
        if op["op"] != "del":
            return False
        log["remote"].pop(dev, None)
        return True
    field = path[2]
    day = path[3] if len(path) > 3 else UNDEF
    if field not in ("days", "newDays") or not isinstance(day, str) or not _ISO_DAY.search(day):
        return False
    entry = dict(log["remote"][dev]) if isinstance(log["remote"].get(dev), dict) else {}
    counts = dict(entry[field]) if isinstance(entry.get(field), dict) else {}
    if op["op"] == "set" and _ok_count(op.get("value")):
        counts[day] = op["value"]
    elif op["op"] == "del":
        counts.pop(day, None)
    else:
        return False
    entry[field] = counts
    log["remote"][dev] = entry
    return True


def _tidy_log(log: dict[str, Any]) -> None:
    """Fremde Lernstatistik: nur die letzten 400 Tage, leere Einträge weg."""
    remote = log.get("remote")
    if not isinstance(remote, dict):
        return
    oldest = today(-LOG_DAYS)
    for dev in list(remote):
        entry = remote[dev]
        if not isinstance(entry, dict):
            del remote[dev]
            continue
        for field in ("days", "newDays"):
            if not isinstance(entry.get(field), dict):
                continue
            for day in list(entry[field]):
                if day < oldest:
                    del entry[field][day]
            if not entry[field]:
                del entry[field]
        if not entry:
            del remote[dev]
    if not remote:
        del log["remote"]


def _patch_sheets(store: dict[str, Any], op: dict[str, Any]) -> bool:
    path = op["path"]
    if path[0] != "sheets" or len(path) != 1:
        return False
    if not isinstance(store.get("sheets"), list):
        store["sheets"] = []
    if op["op"] == "pull":
        store["sheets"] = [s for s in store["sheets"] if not (isinstance(s, dict) and s.get("id") == op["id"])]
        return True
    v = op.get("value")
    if op["op"] != "put" or u16len(op["id"]) > 64 or not _SHEET_ID.search(op["id"]) or not isinstance(v, dict) or v.get("id") != op["id"]:
        return False
    nxt = {k: x for k, x in v.items() if k != "pdf"}  # Pfad gilt nur auf dem Gerät, das die PDF hat
    if "pdfSha" in nxt and not (isinstance(nxt["pdfSha"], str) and _SHA.search(nxt["pdfSha"])):
        return False
    if "pdfSize" in nxt and not _ok_count(nxt["pdfSize"]):
        return False
    i = next((k for k, s in enumerate(store["sheets"]) if isinstance(s, dict) and s.get("id") == op["id"]), -1)
    cur = store["sheets"][i] if i >= 0 else None
    # Lokale PDF bleibt, außer sie ist nachweislich eine andere Fassung (pdfSha geändert)
    if cur and isinstance(cur.get("pdf"), str) and cur["pdf"]:
        a, b = cur.get("pdfSha", UNDEF), nxt.get("pdfSha", UNDEF)
        if not (js_truthy(a) and js_truthy(b) and a != b):
            nxt["pdf"] = cur["pdf"]
    if i >= 0:
        store["sheets"][i] = nxt
    else:
        from .jscompat import js_number

        def at(s: Any) -> Any:  # Number(s && s.createdAt) || 0
            n = js_number(s.get("createdAt", UNDEF)) if isinstance(s, dict) else 0
            return n if js_truthy(n) else 0

        pos = next((k for k, s in enumerate(store["sheets"]) if at(s) < at(nxt)), -1)  # neueste zuerst, wie createSheet
        if pos < 0:
            store["sheets"].append(nxt)
        else:
            store["sheets"].insert(pos, nxt)
    return True


# Dateien, die der Abgleich lesen und ändern darf (wie FILES in sync-files.js)
FILES: dict[str, dict[str, Any]] = {
    "deadlines-done.json": {"empty": lambda: {"done": {}}, "pretty": True, "apply": _patch_done, "effects": {"done": ["deadlines"]}},
    "custom-events.json": {"empty": lambda: {"events": [], "hidden": []}, "pretty": True, "apply": _patch_custom_events, "effects": {"events": ["deadlines"], "hidden": ["deadlines"]}},
    "seen.json": {"empty": lambda: {"seen": {}}, "pretty": True, "apply": _patch_seen, "effects": {"seen": ["files"]}},
    "config.json": {
        "empty": load_config,
        "pretty": True,
        "apply": _patch_config,
        "effects": {"modules": ["layout", "deadlines", "files"], "calendars": ["calendars", "deadlines"], "slotChoices": ["deadlines", "files"]},
    },
    "study/cards.json": {"empty": lambda: {}, "apply": _patch_cards},
    "study/log.json": {"empty": lambda: {"days": {}}, "apply": _patch_log, "tidy": _tidy_log},
    "study/analyses.json": {"empty": lambda: {}, "apply": _patch_analyses},
    "study/sheets.json": {"empty": lambda: {"sheets": []}, "apply": _patch_sheets},
    "study/glossary.json": {"empty": lambda: {}, "apply": _patch_glossary},
    "study/week-titles.json": {"empty": lambda: {}, "apply": _patch_week_titles},
}


def _load(file: str) -> dict[str, Any]:
    if file == "config.json":
        return load_config()
    data = read_json(DATA_DIR / file, None)
    return data if isinstance(data, dict) else FILES[file]["empty"]()


def _valid_op(op: Any) -> bool:
    if not isinstance(op, dict) or op.get("op") not in OPS or not isinstance(op.get("path"), list) or not 1 <= len(op["path"]) <= 6:
        return False
    if not all(_ok_key(s, 512) for s in op["path"]):
        return False
    return True if op["op"] not in ("put", "pull") else _ok_key(op.get("id"), 512)


def _refresh_calendars_now() -> None:
    from .deadlines import _refresh_calendars

    _refresh_calendars()


# Kalender im Hintergrund holen (Tests ersetzen das, damit nichts ins Netz geht)
refresh_calendars: Callable[[], None] = lambda: threading.Thread(target=_refresh_calendars_now, name="sync-calendars", daemon=True).start()  # noqa: E731


# ------------------------------------------------------------------ Schnittstelle


def stamps() -> dict[str, str]:
    return {f: _stamp(DATA_DIR / f) for f in FILES}


def read(file: Any = UNDEF) -> dict[str, Any]:
    if not isinstance(file, str) or file not in FILES:
        return _fail("invalid", "Unknown file.")
    stamp = _stamp(DATA_DIR / file)  # vor dem Lesen: ändert sich die Datei dazwischen, liest der nächste Durchlauf neu
    return js_json({"ok": True, "data": _load(file), "stamp": stamp})


def patch(file: Any = UNDEF, ops: Any = UNDEF) -> dict[str, Any]:
    if not isinstance(file, str) or file not in FILES:
        return _fail("invalid", "Unknown file.")
    if not isinstance(ops, list):
        return _fail("invalid", "Invalid changes.")
    spec = FILES[file]
    full = DATA_DIR / file
    data = _load(file)
    before_text = _text(data)
    before = json.loads(before_text)
    applied = rejected = 0
    for op in ops:
        ok = False
        try:
            ok = _valid_op(op) and spec["apply"](data, op)
        except Exception as e:  # noqa: BLE001 – ein kaputter Eintrag darf die anderen nicht aufhalten
            log_detail(f"sync.patch {file}", e)
        if ok:
            applied += 1
        else:
            rejected += 1
    if applied and spec.get("tidy"):
        spec["tidy"](data)
    effects: set[str] = set()
    if _text(data) != before_text:
        if spec.get("pretty"):
            write_json(full, js_json(data))
        else:
            write_compact(full, data)
        for way, lst in (spec.get("effects") or {}).items():
            a = _text(data[way]) if way in data else None
            b = _text(before[way]) if way in before else None
            if a != b:
                effects.update(lst)
    out = [e for e in EFFECT_ORDER if e in effects]
    if "layout" in effects:
        try:
            apply_layout()  # Ordner zieht mit dem Modulnamen um (wie renameModule); läuft ein Abruf, beim nächsten Start
        except Exception as e:  # noqa: BLE001
            log_detail("sync.layout", e)
    if "calendars" in effects:
        try:
            refresh_calendars()
        except Exception as e:  # noqa: BLE001
            log_detail("sync.calendars", e)
    return {"ok": True, "stamp": _stamp(full), "applied": applied, "rejected": rejected, "effects": out}


# ------------------------------------------------------------------ PDFs der Lernzettel


def _sheet_of(ref: Any) -> dict[str, Any] | None:
    if not isinstance(ref, dict) or ref.get("kind") != "sheet" or not isinstance(ref.get("id"), str) or not ref["id"]:
        return None
    store = read_json(SHEETS, {"sheets": []})
    sheets = store.get("sheets") if isinstance(store, dict) else None
    return next((s for s in sheets if isinstance(s, dict) and s.get("id") == ref["id"]), None) if isinstance(sheets, list) else None


def _ok_url(u: Any) -> bool:
    if not isinstance(u, str):
        return False
    try:
        parts = urlsplit(u)
        host = parts.hostname
    except ValueError:
        return False
    # http nur für ein lokales Supabase beim Entwickeln
    return parts.scheme == "https" and bool(host) or (parts.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"))


def _ssl_context() -> ssl.SSLContext:
    """Zertifikate: SSL_CERT_FILE (setzt die iPad-App auf certifi) bzw. certifi, sonst die des Systems."""
    cafile = os.environ.get("SSL_CERT_FILE")
    if not cafile:
        try:
            import certifi

            cafile = certifi.where()
        except Exception:  # noqa: BLE001
            cafile = None
    return ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _set_sheet_pdf(sid: str, pdf: str, sha: str, size: int) -> None:
    """pdf, pdfSha, pdfSize eines Lernzettels setzen (frisch gelesen, das Laden dauert; unter der Schreibsperre)."""
    from . import _WRITE_LOCK

    with _WRITE_LOCK:
        store = read_json(SHEETS, None)
        if not isinstance(store, dict) or not isinstance(store.get("sheets"), list):
            return
        sheet = next((s for s in store["sheets"] if isinstance(s, dict) and s.get("id") == sid), None)
        if not sheet or (sheet.get("pdf") == pdf and sheet.get("pdfSha") == sha and sheet.get("pdfSize") == size):
            return
        sheet.update({"pdf": pdf, "pdfSha": sha, "pdfSize": size})
        write_compact(SHEETS, store)


def blob_info(ref: Any = UNDEF) -> dict[str, Any]:
    sheet = _sheet_of(ref)
    if not sheet:
        return _fail("invalid", "This study sheet no longer exists.")
    p = local_pdf(sheet)
    if not p:
        return {"ok": True, "exists": False}
    with open(p, "rb") as f:
        data = f.read()
    return {"ok": True, "exists": True, "sha": _sha256(data), "size": len(data)}


def blob_upload(ref: Any = UNDEF, signed_url: Any = UNDEF) -> dict[str, Any]:
    sheet = _sheet_of(ref)
    if not sheet:
        return _fail("invalid", "This study sheet no longer exists.")
    p = local_pdf(sheet)
    if not p:
        return _fail("invalid", "This study sheet's PDF isn't on this device.")
    if not _ok_url(signed_url):
        return _fail("invalid", "Invalid address.")
    with open(p, "rb") as f:
        body = f.read()
    if len(body) > MAX_BLOB:
        return _fail("invalid", "This PDF is too large to sync.")
    sha = _sha256(body)
    req = urllib.request.Request(signed_url, data=body, method="PUT", headers={"content-type": "application/pdf"})
    try:
        with urllib.request.urlopen(req, timeout=120, context=_ssl_context()) as res:
            res.read()
    except urllib.error.HTTPError as e:
        log_detail("sync.upload", e)
        return _fail("internal", "The server didn't accept the file. Please try again.")
    except (urllib.error.URLError, OSError) as e:
        log_detail("sync.upload", e)
        return _fail("unreachable", "Couldn't reach the server. Check your internet connection.")
    _set_sheet_pdf(ref["id"], p, sha, len(body))
    return {"ok": True, "sha": sha, "size": len(body)}


def blob_download(ref: Any = UNDEF, signed_url: Any = UNDEF, sha: Any = UNDEF) -> dict[str, Any]:
    sheet = _sheet_of(ref)
    if not sheet:
        return _fail("invalid", "This study sheet no longer exists.")
    if not isinstance(sha, str) or not _SHA.search(sha):
        return _fail("invalid", "Invalid checksum.")
    if not _ok_url(signed_url):
        return _fail("invalid", "Invalid address.")
    have = local_pdf(sheet)
    if have:
        with open(have, "rb") as f:
            data = f.read()
        if _sha256(data) == sha:
            _set_sheet_pdf(ref["id"], have, sha, len(data))
            return {"ok": True, "path": have}
    try:
        with urllib.request.urlopen(signed_url, timeout=120, context=_ssl_context()) as res:
            length = res.headers.get("content-length")
            if length and length.isdigit() and int(length) > MAX_BLOB:
                return _fail("invalid", "This PDF is too large to sync.")
            data = res.read(MAX_BLOB + 1)
    except urllib.error.HTTPError as e:
        log_detail("sync.download", e)
        return _fail("internal", "Couldn't download the study sheet. Please try again.")
    except (urllib.error.URLError, OSError) as e:
        log_detail("sync.download", e)
        return _fail("unreachable", "Couldn't reach the server. Check your internet connection.")
    if len(data) > MAX_BLOB:
        return _fail("invalid", "This PDF is too large to sync.")
    if _sha256(data) != sha:
        return _fail("invalid", "The downloaded study sheet was damaged. Please try again.")
    target = pdf_path_for(sheet, sheet.get("moduleName", UNDEF))  # freier Name, eine alte Fassung bleibt liegen
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = f"{target}.download"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, target)
    _set_sheet_pdf(ref["id"], target, sha, len(data))
    return {"ok": True, "path": target}
