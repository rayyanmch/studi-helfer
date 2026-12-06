"""Paritätstest, Python-Seite: dieselben Aufrufe wie node_dump.js, aber über studi_sync.appapi (iPad-Fassung).

    STUDI_DATA_DIR=<Kopie> python py_dump.py read | scenario <datei> | pure <datei> | payload <datei>
    STUDI_DATA_DIR=<Kopie> python py_dump.py live <ausgabe-rohliste>   (meldet sich bei ILIAS an, nur mit PARITY_LIVE=1)

Methoden laufen über appapi.call(method, args_json), also genau so, wie die native Schicht sie aufruft.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

if not os.environ.get("STUDI_DATA_DIR"):
    sys.exit("STUDI_DATA_DIR fehlt (nur auf einer Datenkopie laufen lassen)")

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "services" / "ilias-sync"))

from studi_sync import appapi  # noqa: E402
from studi_sync.appapi import files, modules, schedule, unidates  # noqa: E402
from studi_sync.appapi.jscompat import collation_key, locale_compare  # noqa: E402


def call(name: str, args: list) -> object:
    if name in ("moodleLoginApply", "moodleLogoutApply", "moodleCoursesPayload"):  # Hilfen wie in node_dump.js
        if name == "moodleLoginApply":
            return files.apply_moodle_login(*args)
        if name == "moodleLogoutApply":
            return files.apply_moodle_logout()
        return files.courses_payload(args[0], "moodle")
    if name == "removeFirstCalendar":  # Hilfe für den Test, wie in node_dump.js
        cals = files.load_config().get("calendars") or []
        args = [cals[0].get("id")] if cals else []
        name = "removeCalendar"
    return json.loads(appapi.call(name, json.dumps(args)))


def pure(cases: dict) -> dict:
    out: dict = {}
    out["splitTitle"] = [modules.split_title(t) for t in cases["titles"]]
    out["groupLabel"] = [modules.group_label(t) for t in cases["titles"]]
    out["shortName"] = [modules.short_name(modules.split_title(t)["base"]) for t in cases["titles"]]
    out["shortNameFiles"] = [modules.short_name(base, names) for base, names in cases["shortWithFiles"]]
    out["buildModules"] = [modules.build_modules(s["courses"], s["custom"], s["fileNames"]) for s in cases["moduleSets"]]
    out["categoryOf"] = [modules.category_of(n, f, p) for n, f, p in cases["files"]]
    out["unitNumber"] = [modules.unit_number(n, f) for n, f, _ in cases["files"]]
    out["matchModule"] = [(m or {}).get("id") for m in (modules.match_module(t, cases["matchModules"]) for t in cases["matchTitles"])]
    out["lecturePeriod"] = []
    for s in cases["periodDays"]:
        p = schedule.lecture_period(date.fromisoformat(s))
        out["lecturePeriod"].append({"start": p["start"].isoformat(), "end": p["end"].isoformat(), "winter": p["winter"], "year": p["year"]})
    closed = schedule.closed_days(cases["closedYears"])
    out["closedDays"] = {"full": sorted(closed["full"]), "afternoon": sorted(closed["afternoon"])}
    out["buildSchedule"] = []
    for s in cases["schedule"]:
        built = modules.build_modules(s["courses"], s["custom"], {})
        module_of = files.module_of_fn(built["moduleOfCourse"])
        out["buildSchedule"].append(schedule.build_schedule(s["orga"], s["cfg"], module_of, built["modules"], date.fromisoformat(s["today"])))
    out["overlaps"] = [schedule.overlaps(existing, ev) for existing, ev in cases["overlaps"]]
    out["uniDates"] = unidates.uni_dates()
    out["collation"] = []
    for c in cases["collation"]:
        strings, numeric = c["strings"], c["numeric"]
        order = sorted(range(len(strings)), key=lambda i: collation_key(strings[i], numeric))
        signs = [locale_compare(strings[order[k]], strings[i], numeric) for k, i in enumerate(order[1:])]
        out["collation"].append({"sorted": order, "signs": signs})
    return out


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    arg = sys.argv[2] if len(sys.argv) > 2 else ""
    if mode == "read":
        result: object = {name: call(name, []) for name in ("getFiles", "getDeadlines", "getCustomEvents", "getDoneDeadlines", "getCalendars")}
        result["currentModules"] = files.current_modules()
    elif mode == "scenario":
        steps = json.loads(Path(arg).read_text(encoding="utf-8"))
        result = [call(name, args) for name, args in steps]
    elif mode == "pure":
        result = pure(json.loads(Path(arg).read_text(encoding="utf-8")))
    elif mode == "payload":
        result = files.courses_payload(json.loads(Path(arg).read_text(encoding="utf-8")))
    elif mode == "live":
        if os.environ.get("PARITY_LIVE") != "1":
            sys.exit("live nur mit PARITY_LIVE=1")
        # Einmal bei ILIAS anmelden: listCourses über die Brücke, die Rohliste für Node mitschneiden
        captured: list = []
        original = files.fetch_ilias_courses

        def capture() -> list:
            raw = original()
            captured.extend(raw)
            return raw

        files.fetch_ilias_courses = capture
        result = call("listCourses", [])
        Path(arg).write_text(json.dumps(captured, ensure_ascii=False), encoding="utf-8")
    else:
        sys.exit("Modus: read | scenario <datei> | pure <datei> | payload <datei> | live <datei>")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
