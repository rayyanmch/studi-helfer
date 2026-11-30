"""Paritätstest Abgleich + Study, Python-Seite: studi_sync.appapi (syncfiles.py, study.py) über appapi.call wie die
native Schicht. Aufruf nur über sync_parity.py:

    STUDI_DATA_DIR=<Kopie> python sync_py.py <schritte.json>

Ausgabe wie sync_node.js: { results, calendarRefreshes, notified } (notified: Python schickt keine Ereignisse, die
Oberfläche liest „effects“ aus der Antwort; deshalb hier aus den Antworten gesammelt).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if not os.environ.get("STUDI_DATA_DIR"):
    sys.exit("STUDI_DATA_DIR fehlt (nur auf einer Datenkopie laufen lassen)")

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "services" / "ilias-sync"))

from studi_sync import appapi  # noqa: E402
from studi_sync.appapi import syncfiles  # noqa: E402

calendar_refreshes = 0


def _count_refresh() -> None:
    global calendar_refreshes
    calendar_refreshes += 1


syncfiles.refresh_calendars = _count_refresh  # kein Netz im Test


def main() -> None:
    steps = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    results = []
    notified = []
    for name, args in steps:
        res = json.loads(appapi.call(name, json.dumps(args, ensure_ascii=False)))
        if name == "sync.patch" and isinstance(res, dict) and res.get("effects"):
            notified.append(res["effects"])
        results.append(res)
    sys.stdout.write(json.dumps({"results": results, "calendarRefreshes": calendar_refreshes, "notified": notified}, ensure_ascii=False))


if __name__ == "__main__":
    main()
