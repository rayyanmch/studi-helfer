"""Port von desktop/lib/uni-dates.js (Quelle der Wahrheit): wichtige Termine der Uni Köln für alle Studis
(Rückmeldung, KLIPS-Belegung, Vorlesungszeit). Einmal pro Semester von Hand pflegen, und zwar zuerst in
desktop/lib/uni-dates.js; der Paritätstest (mobile/parity) meldet, wenn diese Liste abweicht.

Quellen (geprüft 2026-11-21):
  Vorlesungszeit, Weihnachtsruhe: https://studierende.uni-koeln.de/studienorganisation/termine/index_ger.html
  Semesterbeitrag bis 15.02.:      https://studsek.uni-koeln.de/studium/rueckmeldung__semesterbeitrag/zahlungsdaten___bankverbindung/index_ger.html
  KLIPS-Belegphasen SoSe 2027:     https://klips2-support.uni-koeln.de/fileadmin/sites/KLIPS2-Support/Downloads/Semesterplan_KLIPS_2027S_V3.pdf
"""

from __future__ import annotations

import re
from typing import Any

DATES = [
    {"key": "2026W-xmas", "date": "2026-12-23", "time": "all day", "kind": "termin", "title": "Christmas break, no lectures until Jan 6"},
    {"key": "2027S-klips1-open", "date": "2027-02-03", "time": "08:00", "kind": "termin", "title": "KLIPS: course registration for summer opens"},
    {"key": "2026W-lectures-end", "date": "2027-02-05", "time": "all day", "kind": "termin", "title": "Last day of lectures"},
    {"key": "2027S-fee", "date": "2027-02-15", "time": "all day", "kind": "abgabe", "title": "Pay semester fee for summer 2027"},
    {"key": "2027S-klips1-close", "date": "2027-02-17", "time": "by 23:59", "kind": "abgabe", "title": "KLIPS: course registration closes (1st round)"},
    {"key": "2027S-klips1-result", "date": "2027-02-26", "time": "all day", "kind": "termin", "title": "KLIPS: course places for summer announced"},
    {"key": "2027S-klips2-close", "date": "2027-03-18", "time": "by 23:59", "kind": "abgabe", "title": "KLIPS: course registration closes (2nd round)"},
    {"key": "2027S-lectures-start", "date": "2027-04-05", "time": "all day", "kind": "termin", "title": "Summer semester lectures start"},
]

_HHMM = re.compile(r"[0-9]{2}:[0-9]{2}")


def uni_dates() -> list[dict[str, Any]]:
    """Uni-Termine in der Form von get_deadlines() (ohne Modul)."""
    out = []
    for d in DATES:
        m = _HHMM.search(d["time"])
        start = f"{d['date']}T00:00:00" if d["time"] == "all day" else f"{d['date']}T{m.group(0) if m else '00:00'}:00"
        out.append({
            "id": f"uni|{d['key']}",
            "courseId": None,
            "moduleId": None,
            "title": d["title"],
            "date": d["date"],
            "time": d["time"],
            "kind": d["kind"],
            "category": "uni",
            "source": "University dates",
            "start": start,
            "url": None,
            "location": None,
        })
    return out
