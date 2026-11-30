"""Lernbereich „Study“ auf dem iPad: Port der KI-freien Teile von desktop/lib/study.js (window.studi.study).

Mit Ordo-Konto kommen Auswertungen, Karteikarten-Stand, Lernzettel und Glossar vom Mac (docs/sync.md). Hier: Karten
lernen (Leitner), Statistik (zählt andere Geräte mit, log.remote), Lernzettel öffnen und löschen, Glossar. Erstellen
(Auswertung, neue Lernzettel, Wochentitel) braucht KI und bleibt auf dem Mac: analyze/createSheet → „unsupported“.

Gleiche Dateien, Regeln und Rückgabeformen wie Node (Quelle der Wahrheit); mobile/parity/sync_parity.py vergleicht beide.
Datum („heute“, Leitner-Tage) in der Ortszeit des Geräts wie new Date() in Node.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from ..common import _LONE_SURROGATE, DATA_DIR
from .files import _pjoin, _relative, _resolve
from .jscompat import UNDEF, js_eq, js_get, js_number, js_or, js_str, js_trim, js_truthy, js_json, jsre, now_ms, nullish, u16slice
from .store import load_config, read_json

DIR = DATA_DIR / "study"
ANALYSES = DIR / "analyses.json"
HASHES = DIR / "hashes.json"
SHEETS = DIR / "sheets.json"
CARDS = DIR / "cards.json"
UNREADABLE = DIR / "unreadable.json"
LOG = DIR / "log.json"
GLOSSARY = DIR / "glossary.json"
WEEK_TITLES = DIR / "week-titles.json"

LEITNER_DAYS = [0, 0, 1, 3, 7, 14]  # Fach 1–5 → Tage bis zur nächsten Abfrage (Fach 1 = heute nochmal)
_SUPPORTED = jsre(r"\.(pdf|txt|md|tex)$", "i")
_CARD_ID = jsre(r"^[0-9a-f]{16}:\d+$")
_WEEK_KEY = jsre(r"^w\d{1,2}$")
_PDF = jsre(r"\.pdf$", "i")
MAC_ONLY = "Create this on your Mac."
_JOB = {"running": False, "total": 0, "done": 0, "current": [], "failed": [], "etaSeconds": None}


def _fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "code": code, "message": message}


def write_compact(path: Path, data: Any) -> None:
    """writeJson() in study.js: kompaktes JSON wie JSON.stringify(data), erst tmp, dann umbenennen."""
    text = json.dumps(js_json(data), ensure_ascii=False, separators=(",", ":"))
    text = _LONE_SURROGATE.sub(lambda m: "\\u%04x" % ord(m.group()), text)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def today(offset_days: int = 0) -> str:
    """today() in study.js: lokales Datum von Date.now() + offset Tage."""
    t = time.localtime((now_ms() + offset_days * 86_400_000) // 1000)
    return f"{t.tm_year}-{t.tm_mon:02d}-{t.tm_mday:02d}"


def _finite(n: Any) -> bool:
    """Number.isFinite."""
    return isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)


def log_days(log: Any, field: str) -> dict[str, Any]:
    """logDays() in study.js: dieses Gerät plus andere Geräte aus dem Abgleich (log.remote), summiert."""
    own = log.get(field) if isinstance(log, dict) else None
    out = dict(own) if isinstance(own, dict) else {}
    remote = log.get("remote") if isinstance(log, dict) else None
    for dev in remote.values() if isinstance(remote, dict) else []:
        counts = dev.get(field) if isinstance(dev, dict) else None
        for day, n in counts.items() if isinstance(counts, dict) else []:
            if _finite(n):
                out[day] = js_or(out.get(day, UNDEF), 0) + n
    return out


# ------------------------------------------------------------------ Pfade


def _target() -> str | None:
    t = load_config().get("targetDir")
    return js_str(t) if js_truthy(t) else None


def _inside(root: str, p: str) -> bool:
    rel = _relative(_resolve(root), _resolve(p))
    return rel == "" or (not rel.startswith("..") and not rel.startswith("/"))


def inside_target(p: Any, target: str | None = UNDEF) -> bool:  # type: ignore[assignment]
    """insideTarget() in backend.js."""
    t = _target() if target is UNDEF else target
    return bool(t) and isinstance(p, str) and _inside(t, p)


def _allowed_path(p: Any, target: str | None) -> bool:
    return isinstance(p, str) and bool(_SUPPORTED.search(p)) and inside_target(p, target) and os.path.exists(p)


def local_pdf(sheet: Any) -> str | None:
    """PDF eines Lernzettels, nur aus dem Uni-Ordner oder dem PDF-Ordner der App-Daten (wie localPdf in sync-files.js)."""
    p = sheet.get("pdf") if isinstance(sheet, dict) else None
    if not isinstance(p, str) or not p.startswith("/") or not _PDF.search(p):
        return None
    if not inside_target(p) and not _inside(_pjoin(str(DIR), "pdf"), p):
        return None
    return p if os.path.isfile(p) else None


_COLON = jsre(r"\s*:\s*")
_BAD_NAME = jsre(r'[/\\*?"<>|\n\r]')
_WS = jsre(r"\s+")
_TAGGED = jsre(r"spickzettel|cheat ?sheet|one-?pager|einseiter|lernhilfe|lernzettel|study (sheet|guide)", "i")


def pdf_path_for(sheet: dict[str, Any], module_name: Any) -> str:
    """pdfPathFor() in study.js: <Uni>/Study sheets/<Modul> – <Titel>.pdf, freier Name mit „ (2)“ …"""
    target = _target()
    d = _pjoin(target, "Study sheets") if target else _pjoin(str(DIR), "pdf")

    def clean(x: Any) -> str:
        s = js_str(js_or(x, ""))
        return js_trim(_WS.sub(" ", _BAD_NAME.sub("-", _COLON.sub(" – ", s))))

    title = sheet.get("title", UNDEF)
    if _TAGGED.search(js_str(js_or(title, ""))):
        tag = ""
    elif sheet.get("kind") == "exam":
        tag = " – Exam cheat sheet"
    elif sheet.get("length") == "short":
        tag = " – One-pager"
    elif sheet.get("length") == "study":
        tag = " – Study sheet"
    else:
        tag = ""
    prefix = f"{js_str(module_name)} – " if js_truthy(module_name) else ""
    base = u16slice(clean(f"{prefix}{js_str(title)}{tag}"), 0, 120) or "Study sheet"
    f = _pjoin(d, f"{base}.pdf")
    n = 2
    while os.path.exists(f) and n < 100:
        f = _pjoin(d, f"{base} ({n}).pdf")
        n += 1
    return f


# ------------------------------------------------------------------ Auswertungen und Karten


def _mtime_ms(st: os.stat_result) -> float:
    """Stats.mtimeMs in Node: sec * 1e3 + nsec / 1e6."""
    sec, nsec = divmod(st.st_mtime_ns, 1_000_000_000)
    return sec * 1e3 + nsec / 1e6


def _hash_of(p: str, hashes: dict[str, Any]) -> str:
    """Inhalts-Hash, zwischengespeichert nach Größe + Änderungszeit (hashOfAsync in study.js)."""
    st = os.stat(p)
    known = hashes.get(p)
    if isinstance(known, dict) and js_eq(known.get("size", UNDEF), st.st_size) and js_eq(known.get("mtime", UNDEF), _mtime_ms(st)):
        return known.get("hash")  # type: ignore[return-value]
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    hashes[p] = {"size": st.st_size, "mtime": _mtime_ms(st), "hash": digest}
    return digest


def stats() -> dict[str, Any]:
    """Wie viel heute gelernt wurde, Tage am Stück, letzte 7 Tage (zählt andere Geräte mit)."""
    log = read_json(LOG, {"days": {}})
    days = log_days(log, "days")
    streak = 0
    d = 0 if js_truthy(days.get(today(), UNDEF)) else -1  # heute noch nichts gelernt: Serie zählt bis gestern
    while js_truthy(days.get(today(d), UNDEF)):
        streak += 1
        d -= 1
    fresh = log_days(log, "newDays")
    week = [js_or(days.get(today(k - 6), UNDEF), 0) for k in range(7)]
    return {"today": js_or(days.get(today(), UNDEF), 0), "streak": streak, "newToday": js_or(fresh.get(today(), UNDEF), 0), "week": week}


def cached_week_titles() -> dict[str, Any]:
    store = read_json(WEEK_TITLES, {})
    return {k: js_or(js_get(v, "titles"), {}) for k, v in (store.items() if isinstance(store, dict) else [])}


def sheet_state() -> dict[str, Any]:
    return {"running": False}


def status() -> dict[str, Any]:
    """Kein KI-Anbieter auf dem iPad: lernen und ansehen ja, erstellen nein (Knöpfe sind dann aus)."""
    return {"available": False, "provider": "none", "model": "", "reviewOnly": True}


def get(paths: Any = UNDEF) -> dict[str, Any]:
    """Gespeicherte Auswertungen und Karteikarten-Stand für die angegebenen Dateien."""
    hashes = read_json(HASHES, {})
    hashes = hashes if isinstance(hashes, dict) else {}
    analyses = read_json(ANALYSES, {})
    analyses = analyses if isinstance(analyses, dict) else {}
    cards = read_json(CARDS, {})
    cards = cards if isinstance(cards, dict) else {}
    bad = read_json(UNREADABLE, {})
    bad = bad if isinstance(bad, dict) else {}
    target = _target()
    unreadable: dict[str, Any] = {}
    files: dict[str, Any] = {}
    dirty = False
    for p in paths if isinstance(paths, list) else []:
        if not _allowed_path(p, target):
            continue
        before = js_get(hashes.get(p), "hash")
        try:
            h = _hash_of(p, hashes)
        except OSError:
            continue  # Datei gerade verschwunden
        if before != h:
            dirty = True
        a = analyses.get(h)
        files[p] = {**a, "id": h[:16]} if isinstance(a, dict) else None
        if not isinstance(a, dict) and js_truthy(bad.get(h, UNDEF)):
            unreadable[p] = True
    if dirty:
        write_compact(HASHES, hashes)
    progress: dict[str, Any] = {}
    for a in files.values():
        if not a:
            continue
        for i in range(len(a["cards"]) if isinstance(a.get("cards"), list) else 0):
            cid = f"{a['id']}:{i}"
            if js_truthy(cards.get(cid, UNDEF)):
                progress[cid] = cards[cid]
    return {
        "files": files,
        "cards": progress,
        "unreadable": unreadable,
        "today": today(),
        "state": dict(_JOB),
        "stats": stats(),
        "sheet": sheet_state(),
        "weekTitles": cached_week_titles(),
    }


def review(card_id: Any = UNDEF, knew: Any = UNDEF, practice: Any = UNDEF) -> dict[str, Any]:
    """Karte bewerten (Leitner). practice = freies Üben nicht fälliger Karten: „gewusst“ ändert den Plan nicht."""
    knew, practice = js_truthy(knew), js_truthy(practice)  # main.js: Boolean()
    if not isinstance(card_id, str) or not _CARD_ID.search(card_id):
        return _fail("invalid", "Unknown card.")
    cards = read_json(CARDS, {})
    cards = cards if isinstance(cards, dict) else {}
    cur = cards.get(card_id) if js_truthy(cards.get(card_id, UNDEF)) else {"box": 0, "reviews": 0}
    due_at = cur.get("due", UNDEF)
    due = not js_truthy(due_at) or (isinstance(due_at, str) and due_at <= today())
    if practice and not due and knew:
        nxt = dict(cur)
        nxt["reviews"] = cur.get("reviews", 0) + 1
    else:
        box = min(5, max(1, cur.get("box", 0)) + 1) if knew else 1
        nxt = dict(cur)
        nxt["box"] = box
        nxt["due"] = today(LEITNER_DAYS[box])
        nxt["reviews"] = cur.get("reviews", 0) + 1
    cards[card_id] = nxt
    write_compact(CARDS, cards)
    log = read_json(LOG, {"days": {}})
    log = log if isinstance(log, dict) else {"days": {}}
    log["days"] = js_or(log.get("days", UNDEF), {})
    t = today()
    log["days"][t] = js_or(log["days"].get(t, UNDEF), 0) + 1
    if not js_truthy(cur.get("box", UNDEF)):
        log["newDays"] = js_or(log.get("newDays", UNDEF), {})
        log["newDays"][t] = js_or(log["newDays"].get(t, UNDEF), 0) + 1
    write_compact(LOG, log)
    return {"ok": True, "card": nxt, "stats": stats()}


def suspend(card_id: Any = UNDEF, on: Any = UNDEF) -> dict[str, Any]:
    """Karte nicht mehr abfragen bzw. wieder abfragen."""
    on = js_truthy(on)
    if not isinstance(card_id, str) or not _CARD_ID.search(card_id):
        return _fail("invalid", "Unknown card.")
    cards = read_json(CARDS, {})
    cards = cards if isinstance(cards, dict) else {}
    cur = cards.get(card_id) if js_truthy(cards.get(card_id, UNDEF)) else {"box": 0, "reviews": 0}
    card = dict(cur)
    card["suspended"] = on
    if not on:
        del card["suspended"]
    cards[card_id] = card
    write_compact(CARDS, cards)
    return {"ok": True, "card": card}


def reset_cards(card_ids: Any = UNDEF) -> dict[str, Any]:
    cards = read_json(CARDS, {})
    cards = cards if isinstance(cards, dict) else {}
    for cid in card_ids if isinstance(card_ids, list) else []:
        cards.pop(js_str(cid), None)
    write_compact(CARDS, cards)
    return {"ok": True}


# ------------------------------------------------------------------ Lernzettel


def _sheets_store() -> dict[str, Any]:
    store = read_json(SHEETS, {"sheets": []})
    if not isinstance(store, dict) or not isinstance(store.get("sheets"), list):
        return {"sheets": []}
    return store


def list_sheets(module_id: Any = UNDEF) -> list[Any]:
    mid = js_str(module_id) if js_truthy(module_id) else None  # main.js: moduleId ? String(moduleId) : null
    return [s for s in _sheets_store()["sheets"] if not mid or (isinstance(s, dict) and s.get("moduleId") == mid)]


def open_sheet(sid: Any = UNDEF, reveal: Any = UNDEF) -> dict[str, Any]:
    """Pfad der PDF; Öffnen bzw. Zeigen in der Dateien-App macht die Oberfläche (ios-backend.ts). Neu drucken geht
    auf dem iPad nicht: fehlt die PDF, lädt der Abgleich sie (sync.fetchSheet)."""
    sid = js_str(sid)
    sheet = next((s for s in _sheets_store()["sheets"] if isinstance(s, dict) and s.get("id") == sid), None)
    if not sheet:
        return _fail("invalid", "This study sheet no longer exists.")
    p = local_pdf(sheet)
    if not p:
        return _fail("not_downloaded", "This study sheet isn't on this device yet.")
    return {"ok": True, "path": p}


def delete_sheet(sid: Any = UNDEF) -> dict[str, Any]:
    sid = js_str(sid)
    store = _sheets_store()
    sheet = next((s for s in store["sheets"] if isinstance(s, dict) and s.get("id") == sid), None)
    store["sheets"] = [s for s in store["sheets"] if not (isinstance(s, dict) and s.get("id") == sid)]
    write_compact(SHEETS, store)
    p = local_pdf(sheet)
    if p:  # kein Papierkorb auf dem iPad; die PDF lässt sich aus den Daten auf dem Mac neu drucken
        try:
            os.remove(p)
        except OSError:
            pass
    return {"ok": True}


# ------------------------------------------------------------------ Glossar, Wochentitel


def glossary(module_id: Any = UNDEF) -> dict[str, Any]:
    module_id = js_str(js_or(module_id, ""))
    data = read_json(GLOSSARY, {})
    g = data.get(module_id) if isinstance(data, dict) else None
    g = g if isinstance(g, dict) else {}
    custom, edits = g.get("custom"), g.get("edits")
    return {"custom": custom if isinstance(custom, list) else [], "edits": edits if isinstance(edits, (dict, list)) else {}}


def _cut(x: Any, n: int) -> str:
    return u16slice(js_str(nullish(x, "")), 0, n)


def save_glossary(module_id: Any = UNDEF, data: Any = UNDEF) -> dict[str, Any]:
    module_id = js_str(js_or(module_id, ""))
    if not module_id:
        return _fail("invalid", "Unknown course.")
    raw = data.get("custom") if isinstance(data, dict) else None
    custom = []
    for e in (raw if isinstance(raw, list) else [])[:2000]:
        e = e if isinstance(e, dict) else {}
        at = js_number(e.get("at", UNDEF))
        custom.append({
            "id": _cut(e.get("id", UNDEF), 64) or str(uuid.uuid4()),
            "kind": "formula" if e.get("kind") == "formula" else "term",
            "term": _cut(e.get("term", UNDEF), 300),
            "definition": _cut(e.get("definition", UNDEF), 4000),
            "note": _cut(e.get("note", UNDEF), 1000),
            "at": at if js_truthy(at) else now_ms(),
        })
    raw_edits = data.get("edits") if isinstance(data, dict) else None
    if isinstance(raw_edits, dict):
        items = list(raw_edits.items())
    elif isinstance(raw_edits, list):
        items = [(str(i), v) for i, v in enumerate(raw_edits)]
    else:
        items = []
    edits: dict[str, Any] = {}
    for k, v in items[:5000]:
        v = v if isinstance(v, dict) else {}
        out: dict[str, Any] = {}
        if v.get("term") is not None:
            out["term"] = _cut(v["term"], 300)
        if v.get("definition") is not None:
            out["definition"] = _cut(v["definition"], 4000)
        if js_truthy(v.get("hidden", UNDEF)):
            out["hidden"] = True
        edits[_cut(k, 400)] = out
    stored = read_json(GLOSSARY, {})
    stored = stored if isinstance(stored, dict) else {}
    stored[module_id] = {"custom": custom, "edits": edits}
    write_compact(GLOSSARY, stored)
    return {"ok": True}


def week_titles(module_id: Any = UNDEF, module_name: Any = UNDEF, weeks: Any = UNDEF) -> dict[str, Any]:
    """Nur gespeicherte Titel (vom Mac über den Abgleich); neue zu finden braucht KI."""
    module_id = js_str(js_or(module_id, ""))
    lst = []
    for w in weeks if isinstance(weeks, list) else []:
        if not isinstance(w, dict) or not isinstance(w.get("key"), str) or not _WEEK_KEY.search(w["key"]):
            continue
        hints = w.get("hints") if isinstance(w.get("hints"), list) else []
        item = {"key": w["key"], "title": u16slice(js_str(js_or(w.get("title", UNDEF), "")), 0, 120), "hints": [u16slice(js_str(h), 0, 120) for h in hints][:8]}
        if item["hints"] or item["title"]:
            lst.append(item)
    if not lst:
        return {"ok": True, "titles": {}}
    text = json.dumps([[w["key"], w["hints"]] for w in lst], ensure_ascii=False, separators=(",", ":"))
    text = _LONE_SURROGATE.sub(lambda m: "\\u%04x" % ord(m.group()), text)
    sig = hashlib.sha1(text.encode("utf-8")).hexdigest()
    store = read_json(WEEK_TITLES, {})
    entry = store.get(module_id) if isinstance(store, dict) else None
    if isinstance(entry, dict) and entry.get("sig") == sig:
        return {"ok": True, "titles": entry.get("titles")}
    return _fail("unsupported", MAC_ONLY)


def cancel() -> dict[str, Any]:
    return {"ok": True}


def analyze(*args: Any) -> dict[str, Any]:
    return _fail("unsupported", MAC_ONLY)


def create_sheet(*args: Any) -> dict[str, Any]:
    return _fail("unsupported", MAC_ONLY)

