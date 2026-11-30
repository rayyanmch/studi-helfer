"""Erzeugt Test-PDFs aus den ausgedachten Prüffällen (eval/) und rechnet die Ergebnisse auf dem Mac vor.

Aufruf: <venv-python> -I gen.py <repo> <ziel-ordner>
Das iPad-Prüfskript rechnet dieselben Dateien noch einmal und vergleicht.
"""
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

repo, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(repo / "eval"), str(repo / "services/ilias-sync")]
os.environ["STUDI_DATA_DIR"] = str(out / "_data")

import run as evalrun  # noqa: E402  (eval/run.py, main ist geschützt)
from studi_sync import orga, sheets  # noqa: E402

MTIME = datetime(2026, 10, 14, 9, 0).timestamp()  # fester Stichtag für die Datumsregeln
data = out / "data"
data.mkdir(parents=True, exist_ok=True)
expected = []

for case_file, kind in [("orga-schreibweisen.json", "orga"), ("orga-raum-seiten-beginn.json", "orga"), ("sheets.json", "sheets")]:
    for c in json.loads((repo / "eval/cases/synthetic" / case_file).read_text(encoding="utf-8")):
        for name, spec in c.get("files", {}).items():
            if not name.lower().endswith(".pdf"):
                continue
            rel = f"{c['id'].replace('/', '_')}__{name}"
            p = data / rel
            evalrun.make_pdf(p, evalrun.expand_pages(spec["pages"] if isinstance(spec, dict) else spec), c["id"] + "/" + name)
            os.utime(p, (MTIME, MTIME))
            if kind == "orga":
                result = orga.analyze_file(p)
            else:
                result = sheets.extract(sheets._pdf_text(p), date.fromtimestamp(MTIME))
            expected.append({"file": rel, "kind": kind, "result": json.loads(json.dumps(result, default=str))})

(data / "expected.json").write_text(json.dumps({"mtime": MTIME, "cases": expected}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{len(expected)} Dateien, davon orga {sum(e['kind'] == 'orga' for e in expected)}, sheets {sum(e['kind'] == 'sheets' for e in expected)}")
