"""Gleicht das Manifest der Testdaten mit dem ab, was die Moodle-Schnittstelle student1 tatsächlich liefert.

1. Kurse je Einteilung (laufend/vergangen/künftig) und gefilterte Titel.
2. Dateien: Rohdaten aus core_course_get_contents = Manifest, als Liste mit Anzahl (nicht als Menge).
3. Pfade: unabhängig in Python aus den Daten der Schnittstelle nach der Regel in docs/moodle/README.md
   („Pfade auf dem Mac“) berechnet = Pfade im Manifest (die rechnet testdata.php in PHP).
4. Sicherheit jedes Pfads: kein leerer Teil, kein „.“/„..“, NFC, keine Steuer-/unsichtbaren Zeichen, kein „\\“ oder
   „:“, höchstens 120 Zeichen je Teil, eindeutig nach Unicode-Faltung, keine Datei gleich einem Ordner.
5. Die gewollten Grenzfälle sind wirklich da (NFD-Name, „..“, große Datei, Unterordner, Kollisionen …).

    python3 -I services/ilias-sync/dev/moodle/check_manifest.py [manifest.json]

Nur gegen das lokale Test-Moodle, nur mit den Dummy-Zugängen aus moodle.sh. Das Token geht nur im POST-Körper an
Moodle und wird nie ausgegeben. Nur Standardbibliothek.
"""

import html
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Optional

USER, PASSWORD = "student1", "ordo-test-PW-1"  # Dummy, siehe moodle.sh
RAW_KEYS = ("section", "sectionId", "sectionName", "cmid", "modname", "module", "filepath", "filename", "size")


# ------------------------------------------------------------------ Pfad-Regel (eigene Umsetzung, README)

def split_ext(name: str) -> tuple[str, str]:
    m = re.match(r"^(.+?)(\.[A-Za-z0-9]{1,16})$", name, re.S)
    return (m.group(1), m.group(2)) if m else (name, "")


def safe(text: str, is_html: bool, is_file: bool) -> str:
    s = html.unescape(text) if is_html else text
    s = unicodedata.normalize("NFC", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cc", "Cf"))
    s = re.sub(r"[/\\:]+", " - ", s)
    s = "".join(" " if unicodedata.category(ch).startswith("Z") else ch for ch in s)
    s = re.sub(r" +", " ", s).strip(" .")
    if len(s) > 120:
        stem, ext = split_ext(s) if is_file else (s, "")
        stem = stem[: 120 - len(ext)].rstrip(" .")
        s = (stem or "Untitled") + ext
    return s or "Untitled"


def assign_paths(entries: list[dict[str, Any]]) -> dict[tuple[int, str, str], str]:
    """(cmid, filepath, filename) → Pfad, eindeutig nach casefold (README, „Eindeutig“)."""
    order = sorted(entries, key=lambda e: (e["cmid"], e["filepath"].encode(), e["filename"].encode()))
    files: dict[str, int] = {}
    dirs: set[str] = set()
    out: dict[tuple[int, str, str], str] = {}
    for e in order:
        parts = [safe(e["sectionName"], True, False)]
        if e["modname"] == "folder":
            parts.append(safe(e["module"], True, False))
        parts += [safe(p, False, False) for p in e["filepath"].split("/") if p]
        parts.append(safe(e["filename"], False, True))
        orig = list(parts)
        tries: Counter[int] = Counter()
        for _ in range(1001):
            conflict: Optional[tuple[int, Optional[int]]] = None
            prefix = ""
            for i, part in enumerate(parts):
                prefix = part.casefold() if not prefix else prefix + "/" + part.casefold()
                if prefix in files:
                    conflict = (i, files[prefix])
                    break
                if i == len(parts) - 1 and prefix in dirs:
                    conflict = (i, None)
                    break
            if conflict is None:
                break
            i, owner = conflict
            tries[i] += 1
            n = tries[i]
            suffix = f" ({n + 1})" if owner == e["cmid"] else f" ({e['cmid']})" + (f" ({n})" if n > 1 else "")
            stem, ext = split_ext(orig[i]) if i == len(parts) - 1 else (orig[i], "")
            parts[i] = stem + suffix + ext
        else:
            raise RuntimeError(f"Kollision nicht auflösbar: {orig}")
        prefix = ""
        for i, part in enumerate(parts):
            prefix = part.casefold() if not prefix else prefix + "/" + part.casefold()
            if i < len(parts) - 1:
                dirs.add(prefix)
            else:
                files[prefix] = e["cmid"]
        out[(e["cmid"], e["filepath"], e["filename"])] = "/".join(parts)
    return out


def path_problems(path: str) -> list[str]:
    """Sicherheitsregeln für einen einzelnen Pfad (unabhängig davon, wie er entstand)."""
    probs = []
    if path.startswith("/"):
        probs.append("absolut")
    for part in path.split("/"):
        if part in ("", ".", ".."):
            probs.append(f"Teil {part!r}")
        elif part != part.strip(" ."):
            probs.append(f"Leerzeichen/Punkt am Rand: {part!r}")
        if not unicodedata.is_normalized("NFC", part):
            probs.append(f"nicht NFC: {part!r}")
        if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in part):
            probs.append(f"Steuer-/unsichtbares Zeichen: {part!r}")
        if "\\" in part or ":" in part:
            probs.append(f"\\ oder : in {part!r}")
        if len(part) > 120:
            probs.append(f"länger als 120: {part[:30]!r}…")
    return probs


# ------------------------------------------------------------------ Moodle

def post(url: str, data: dict[str, Any]) -> Any:
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60) as r:
        return json.loads(r.read().decode())


def main() -> int:
    mpath = Path(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/ordo-moodle-dev/testdata/manifest.json"))
    manifest = json.loads(mpath.read_text())
    base = manifest["wwwroot"].rstrip("/")
    host = urllib.parse.urlparse(base).hostname
    if host not in ("localhost", "127.0.0.1"):
        print(f"Nur gegen das lokale Test-Moodle, nicht gegen {host}", file=sys.stderr)
        return 2
    tok = post(f"{base}/login/token.php", {"username": USER, "password": PASSWORD, "service": "moodle_mobile_app"})
    token = tok.get("token") if isinstance(tok, dict) else None
    if not token:
        print(f"Kein Token: {tok.get('errorcode') if isinstance(tok, dict) else tok}", file=sys.stderr)
        return 1

    def ws(function: str, **params: Any) -> Any:
        data = {"wstoken": token, "wsfunction": function, "moodlewsrestformat": "json",
                "moodlewssettingfilter": "true", "moodlewssettingfileurl": "true", **params}
        res = post(f"{base}/webservice/rest/server.php", data)
        if isinstance(res, dict) and ("exception" in res or "errorcode" in res):
            raise RuntimeError(f"{function}: {res.get('errorcode')}")
        return res

    problems: list[str] = []
    ok = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal ok
        if cond:
            ok += 1
        else:
            problems.append(msg)

    # 1. Kurse je Einteilung, Titel
    seen: dict[int, tuple[str, str]] = {}
    for cls in ("inprogress", "past", "future"):
        for c in ws("core_course_get_enrolled_courses_by_timeline_classification", classification=cls).get("courses", []):
            seen[int(c["id"])] = (cls, html.unescape(c["fullname"]))
    for mc in manifest["courses"]:
        cls, title = seen.get(mc["id"], (None, None))
        check(cls == mc["classification"], f"{mc['key']}: Einteilung {cls!r} ≠ Manifest {mc['classification']!r}")
        check(title == mc["title"], f"{mc['key']}: Titel {title!r} ≠ Manifest {mc['title']!r}")

    all_paths: list[tuple[str, str]] = []
    for mc in manifest["courses"]:
        # 2. Rohdaten, als Liste mit Anzahl
        got = []
        for sec in ws("core_course_get_contents", courseid=mc["id"]):
            for mod in sec.get("modules", []):
                for f in mod.get("contents") or []:
                    if f.get("type") == "file":
                        got.append({"section": sec["section"], "sectionId": sec["id"], "sectionName": sec["name"],
                                    "cmid": mod["id"], "modname": mod["modname"], "module": mod["name"],
                                    "filepath": f["filepath"], "filename": f["filename"], "size": f["filesize"]})
        want = [{k: f[k] for k in RAW_KEYS} for f in mc["files"]]
        key = lambda d: json.dumps(d, sort_keys=True, ensure_ascii=False)  # noqa: E731
        cg, cw = Counter(map(key, got)), Counter(map(key, want))
        for k in (cw - cg):
            problems.append(f"{mc['key']}: fehlt in Moodle (oder doppelt im Manifest): {k}")
        for k in (cg - cw):
            problems.append(f"{mc['key']}: nur in Moodle: {k}")
        ok += sum((cw & cg).values())

        # 3. Pfade unabhängig aus den Daten der Schnittstelle
        expected = assign_paths(got)
        for f in mc["files"]:
            exp = expected.get((f["cmid"], f["filepath"], f["filename"]))
            check(exp == f["path"], f"{mc['key']}: Pfad Manifest {f['path']!r} ≠ Regel {exp!r}")

        # 4. Sicherheit und Eindeutigkeit
        folded: Counter[str] = Counter()
        dirs: set[str] = set()
        for f in mc["files"]:
            probs = path_problems(f["path"])
            check(not probs, f"{mc['key']}: unsicherer Pfad {f['path']!r}: {probs}")
            folded[f["path"].casefold()] += 1
            parts = f["path"].casefold().split("/")
            dirs.update("/".join(parts[:i]) for i in range(1, len(parts)))
            all_paths.append((mc["key"], f["path"]))
        dup = [p for p, n in folded.items() if n > 1]
        check(not dup, f"{mc['key']}: doppelte Pfade (Groß/Klein egal): {dup}")
        clash = sorted(set(folded) & dirs)
        check(not clash, f"{mc['key']}: Datei gleich Ordner: {clash}")

    # 5. Gewollte Grenzfälle vorhanden
    files = [(mc, f) for mc in manifest["courses"] for f in mc["files"]]
    cases = {
        "mehrsprachiger Kurstitel": any("multilang" in mc["fullnameRaw"] and "multilang" not in mc["title"]
                                        for mc in manifest["courses"]),
        "alle drei Einteilungen": {mc["classification"] for mc in manifest["courses"]} >= {"inprogress", "past", "future"},
        "Dateiname in NFD": any(not unicodedata.is_normalized("NFC", f["filename"]) for _, f in files),
        "Abschnittsname mit ..": any(".." in f["sectionName"] for _, f in files),
        "Aktivitätsname mit Entity (&amp;)": any("&amp;" in f["module"] for _, f in files),
        "Abschnittsname mit Entity (&amp;)": any("&amp;" in f["sectionName"] for _, f in files),
        "Datei ≥ 10 MB": any(f["size"] >= 10 * 1024 * 1024 for _, f in files),
        "Unterordner (Tiefe ≥ 2)": any(f["filepath"].strip("/").count("/") >= 1 for _, f in files),
        "gleicher Dateiname in zwei Abschnitten": any(
            len({f["section"] for _, f in files if (m["key"], f["filename"]) == (mk, fn)}) > 1
            for mk, fn in {(m["key"], f["filename"]) for m, f in files} for m in [next(c for c in manifest["courses"] if c["key"] == mk)]),
        "Kollision andere Aktivität → (cmid)": any(f["path"].endswith(f" ({f['cmid']}){split_ext(f['filename'])[1]}") for _, f in files),
        "Kollision gleiche Aktivität → (2)": any(" (2)" in f["path"] for _, f in files),
        "Name über 120 Zeichen, Endung bleibt": any(len(f["filename"]) > 120 and f["path"].endswith(split_ext(f["filename"])[1])
                                                     for _, f in files),
        "Richtungs-/unsichtbares Zeichen im Dateinamen": any(any(unicodedata.category(ch) == "Cf" for ch in f["filename"])
                                                            for _, f in files),
        "Abschnitt wird „Untitled“": any(f["path"].startswith("Untitled/") for _, f in files),
        "unbenannte Abschnitte (Neuer Abschnitt)": sum(1 for _, f in files if f["sectionName"] == "Neuer Abschnitt") >= 2,
    }
    for name, present in cases.items():
        check(present, f"Grenzfall fehlt in den Testdaten: {name}")

    for p in problems:
        print("FEHLER", p)
    print(f"Manifest-Abgleich: {ok} Prüfungen ok, {len(problems)} Fehler "
          f"({len(manifest['courses'])} Kurse, {len(files)} Dateien, {len(cases)} Grenzfälle)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
