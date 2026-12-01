#!/usr/bin/env python3
"""
Zweiter, unabhängiger Satz von 20 Dateien zum Bestätigen eines Siegers (Holdout).
Gleiche Regeln und Anteile wie select_cases.py, aber ohne die Dateien des ersten Satzes und mit anderem Zufall.
  python3 eval/study-models/select_holdout.py [flow-ordner, Standard .claude/hillclimb/study-models-holdout]
Schreibt <flow>/cases.json (nicht im Repo: Pfade zu Kursdateien). select_cases.py bleibt unverändert, weil es zur
Prüfsumme des freigegebenen Testaufbaus gehört.
"""
import json, os, random, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FLOW = REPO / (sys.argv[1] if len(sys.argv) > 1 else ".claude/hillclimb/study-models-holdout")
FIRST = REPO / ".claude/hillclimb/study-models/cases.json"
DATA = Path.home() / "Library/Application Support/Studi-Helfer"
cfg = json.loads((DATA / "config.json").read_text())
UNI = Path(cfg.get("targetDir") or Path.home() / "Uni")
an = json.loads((DATA / "study/analyses.json").read_text())
hashes = json.loads((DATA / "study/hashes.json").read_text())
used = {c["sha"] for c in json.loads(FIRST.read_text())}
used_rel = {c["rel"] for c in json.loads(FIRST.read_text())}

sha2path = {}
for p, v in hashes.items():
    h = v.get("hash") if isinstance(v, dict) else v
    if h and os.path.exists(p) and Path(p).is_relative_to(UNI):
        sha2path.setdefault(h, p)

PERSONAL = ("rayyan", "abgabe", "submission", "loesung_eigen")
ORGA = ("modulinfo", "organisation", "informationen zum", "orga")
pool = {}
for sha, a in an.items():
    p = sha2path.get(sha)
    if not p or sha in used:
        continue
    rel = Path(p).relative_to(UNI)
    low = str(rel).lower()
    if str(rel) in used_rel or any(w in low for w in PERSONAL) or any(w in low for w in ORGA):
        continue
    course = rel.parts[0]
    kind = "help" if a.get("kind") == "help" else "summary"
    pool.setdefault((course, kind), []).append({"sha": sha, "rel": str(rel), "pages": a.get("pages") or 0})

rng = random.Random(20261202)
chosen = []
def take(course, kind, n, big=None):
    files = [f for f in pool.get((course, kind), []) if f not in chosen]
    if big is True: files = [f for f in files if f["pages"] >= 8]
    if big is False: files = [f for f in files if f["pages"] < 8]
    got = rng.sample(sorted(files, key=lambda f: f["rel"]), min(n, len(files)))
    for f in got: f["course"], f["kind"] = course, kind
    chosen.extend(got)
    return len(got)
QUOTA = {"BWL": (2, 2, 3), "Mathe I": (3, 0, 2), "Softwaretechnik": (3, 1, 2), "ISM": (1, 0, 0), "Visualisierung": (1, 0, 0)}
for c in sorted({c for c, _ in pool}):
    big, small, helps = QUOTA.get(c, (2, 1, 1))
    got = take(c, "summary", big, big=True)
    take(c, "summary", small + (big - got), big=False)
    take(c, "help", helps)
while len(chosen) < 20:
    rest = sorted(((len([f for f in pool[k] if f not in chosen]), k) for k in pool), reverse=True)
    if not rest or rest[0][0] == 0: break
    take(rest[0][1][0], rest[0][1][1], 1)
chosen = chosen[:20]
cases = []
for f in sorted(chosen, key=lambda f: (f["course"], f["kind"], f["rel"])):
    math = f["course"].lower().startswith("mathe")
    cases.append({
        "id": f"h{len(cases) + 1:02d}",
        "rel": f["rel"], "course": f["course"], "kind": f["kind"], "math": math, "pages": f["pages"], "sha": f["sha"],
        "tags": [f["kind"] + ("-math" if math else ""), f["course"]],
    })
FLOW.mkdir(parents=True, exist_ok=True)
(FLOW / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1))
print(f"{len(cases)} Fälle → {FLOW / 'cases.json'}  (Pool je Kurs/Art: " + ", ".join(f"{k[0]}/{k[1]} {len(v)}" for k, v in sorted(pool.items())) + ")")
for k in cases: print(f"  {k['id']} {k['kind']:7} math={int(k['math'])} {k['pages']:3} S.  {k['rel'].split('/')[0]} / …{k['rel'][-40:]}")
