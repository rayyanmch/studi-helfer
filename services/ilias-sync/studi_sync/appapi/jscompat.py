"""Kleine Nachbauten von JavaScript-Verhalten, damit die Python-Ports dasselbe liefern wie Node.

Die Node-Fassung (desktop/lib/*.js) ist die Quelle der Wahrheit. Wo JavaScript und Python sich unterscheiden und
das Ergebnis davon abhängt, steht hier die JavaScript-Regel:

- Reguläre Ausdrücke: `jsre()` übersetzt ein JS-Muster (\\s, \\d, \\w, \\b, `.`, `$` wie in JS ohne u-Flag).
- Sortieren mit `localeCompare` (ICU, CLDR-Root-Kollation wie „de“/„en“, optional `numeric`): `collation_key()`.
  Die Tabellen für Satzzeichen und Akzente sind aus Node erzeugt (mobile/parity/gen_collation.js).
- `String()`, `Number()`, Wahrheitswert, `trim()`, Länge/`slice` in UTF-16-Einheiten, `Math.round`, `toFixed`.
- `UNDEF` steht für `undefined`: solche Felder lässt JSON.stringify weg (`drop_undef`).
"""

from __future__ import annotations

import math
import re
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any


class _Undefined:
    __slots__ = ()

    def __repr__(self) -> str:
        return "undefined"

    def __bool__(self) -> bool:
        return False


UNDEF: Any = _Undefined()

# ------------------------------------------------------------------ Zeit

try:  # Auf dem Mac und in der iOS-Python-Distribution vorhanden; sonst Ortszeit des Geräts
    from zoneinfo import ZoneInfo

    TZ: Any = ZoneInfo("Europe/Berlin")
except Exception:  # noqa: BLE001
    TZ = None


def now_ms() -> int:
    """Wie Date.now(): ganze Millisekunden."""
    return time.time_ns() // 1_000_000


def local_now() -> datetime:
    return datetime.now(TZ) if TZ is not None else datetime.now().astimezone()


def local_from_ms(ms: int) -> datetime:
    dt = datetime.fromtimestamp(ms // 1000, timezone.utc) + timedelta(milliseconds=ms % 1000)
    return dt.astimezone(TZ) if TZ is not None else dt.astimezone()


def local_midnight_ms(d: date) -> int:
    """Epoch-Millisekunden von Mitternacht (Ortszeit) an diesem Tag, wie new Date(y, m, d).getTime()."""
    if TZ is not None:
        return int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp() * 1000)
    return int(datetime(d.year, d.month, d.day).timestamp() * 1000)


def make_date(y: Any, m0: Any, d: Any) -> date | None:
    """Wie new Date(y, m0, d) (Monat 0-basiert, Überlauf wird weitergerechnet); None = Invalid Date."""
    try:
        if any(isinstance(v, float) and not math.isfinite(v) for v in (y, m0, d)):
            return None
        y, m0, d = int(y), int(m0), int(d)  # ToIntegerOrInfinity schneidet ab
        y += m0 // 12
        m0 %= 12
        return date(y, m0 + 1, 1) + timedelta(days=d - 1)
    except (OverflowError, ValueError, TypeError):
        return None


_ISO_DAY_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})\Z")


def js_weekday_of_iso(day: Any) -> int | None:
    """new Date(`${day}T12:00:00`).getDay() (0 = Sonntag); None = Invalid Date (NaN). V8 nimmt Tage 1–31 in jedem Monat."""
    if not isinstance(day, str):
        return None
    m = _ISO_DAY_RE.match(day)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None
    dt = date(y, mo, 1) + timedelta(days=d - 1)
    return (dt.weekday() + 1) % 7


# ------------------------------------------------------------------ Werte wie in JavaScript


def js_truthy(v: Any) -> bool:
    if v is None or v is UNDEF or v is False:
        return False
    if isinstance(v, bool):
        return True
    if isinstance(v, (int, float)):
        return v != 0 and not (isinstance(v, float) and math.isnan(v))
    if isinstance(v, str):
        return v != ""
    return True  # Listen und Objekte sind in JS immer wahr, auch leer


def js_num_str(x: Any) -> str:
    """Number.prototype.toString() für die üblichen Fälle."""
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, int):
        return str(x)
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "0"
    if x.is_integer() and abs(x) < 1e21:
        return str(int(x))
    r = repr(x)
    if "e" in r:
        mant, exp = r.split("e")
        exp_i = int(exp)
        if -7 < exp_i < 21:
            return format(Decimal(r), "f")
        return f"{mant}e{'+' if exp_i > 0 else '-'}{abs(exp_i)}"
    return r


def js_str(v: Any) -> str:
    """String(v)."""
    if v is UNDEF:
        return "undefined"
    if v is None:
        return "null"
    if isinstance(v, str):
        return v
    if isinstance(v, (bool, int, float)):
        return js_num_str(v)
    if isinstance(v, list):
        return ",".join("" if x is None or x is UNDEF else js_str(x) for x in v)
    if isinstance(v, dict):
        return "[object Object]"
    return str(v)


# Leerraum wie \s und trim() in JavaScript
_JS_WS = "\\t\\n\\x0b\\x0c\\r \\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"
_JS_WS_CHARS = "".join(chr(c) for c in [9, 10, 11, 12, 13, 32, 0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000, 0xFEFF])
_NUM_RE = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)\Z")


def js_trim(s: str) -> str:
    return s.strip(_JS_WS_CHARS)


def js_trim_end(s: str) -> str:
    return s.rstrip(_JS_WS_CHARS)


def js_number(v: Any) -> Any:
    """Number(v); NaN als float('nan')."""
    if v is UNDEF:
        return math.nan
    if v is None or v is False:
        return 0
    if v is True:
        return 1
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, list):
        return js_number(js_str(v))
    if not isinstance(v, str):
        return math.nan
    s = js_trim(v)
    if s == "":
        return 0
    if _NUM_RE.match(s):
        f = float(s)
        return int(f) if f.is_integer() and abs(f) < 2**53 else f
    if s in ("Infinity", "+Infinity"):
        return math.inf
    if s == "-Infinity":
        return -math.inf
    m = re.fullmatch(r"0([xXoObB])([0-9a-fA-F]+)", s)
    if m:
        base = {"x": 16, "o": 8, "b": 2}[m.group(1).lower()]
        try:
            return int(m.group(2), base)
        except ValueError:
            return math.nan
    return math.nan


def js_round(x: float) -> int:
    """Math.round: zur nächsten ganzen Zahl, bei .5 nach oben."""
    return math.floor(x + 0.5)


def js_to_fixed(x: float, digits: int) -> str:
    """Number.prototype.toFixed: exakter Binärwert, bei Gleichstand die größere Zahl."""
    q = Decimal(1).scaleb(-digits)
    return str(Decimal(x).quantize(q, rounding=ROUND_HALF_UP))


def json_num(x: Any) -> Any:
    """Ganzzahlige floats als int, damit json.dumps wie JSON.stringify „5“ statt „5.0“ schreibt."""
    if isinstance(x, float) and x.is_integer() and abs(x) < 2**53:
        return int(x)
    return x


def js_json(v: Any) -> Any:
    """Wert so, wie JSON.stringify ihn schreiben würde: ganzzahlige floats als int (12.0 → 12), undefined weglassen."""
    if isinstance(v, float):
        if v == 0:
            return 0
        return json_num(v)
    if isinstance(v, dict):
        return {k: js_json(x) for k, x in v.items() if x is not UNDEF}
    if isinstance(v, (list, tuple)):
        return [None if x is UNDEF else js_json(x) for x in v]
    return v


def drop_undef(d: dict[str, Any]) -> dict[str, Any]:
    """Felder mit undefined lässt JSON.stringify weg."""
    return {k: v for k, v in d.items() if v is not UNDEF}


def js_get(obj: Any, key: str) -> Any:
    """obj?.[key] für Objekte aus JSON; fehlt das Feld (oder ist obj kein Objekt), UNDEF."""
    if isinstance(obj, dict):
        return obj.get(key, UNDEF)
    return UNDEF


def nullish(v: Any, fallback: Any) -> Any:
    """v ?? fallback."""
    return fallback if v is None or v is UNDEF else v


def js_or(v: Any, fallback: Any) -> Any:
    """v || fallback."""
    return v if js_truthy(v) else fallback


def js_eq(a: Any, b: Any) -> bool:
    """a === b für Werte aus JSON (Objekte nur bei gleicher Referenz)."""
    if a is UNDEF or b is UNDEF or a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return a is b


def set_key(v: Any) -> Any:
    """Schlüssel für Set/Map mit SameValueZero (1 ≠ "1", true ≠ 1, Objekte nach Referenz)."""
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, (int, float)):
        return ("n", v)
    if isinstance(v, str):
        return ("s", v)
    if v is None:
        return ("null",)
    if v is UNDEF:
        return ("undefined",)
    return ("o", id(v))


def is_integer(v: Any) -> bool:
    """Number.isInteger."""
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    return isinstance(v, float) and math.isfinite(v) and v.is_integer()


# ------------------------------------------------------------------ UTF-16 (JS-Strings zählen UTF-16-Einheiten)


def _bmp(s: str) -> bool:
    return not s or max(s) < "\U00010000"


def u16len(s: str) -> int:
    if _bmp(s):
        return len(s)
    return len(s) + sum(1 for ch in s if ch >= "\U00010000")


def u16slice(s: str, start: int, end: int | None = None) -> str:
    """s.slice(start, end) in UTF-16-Einheiten (negative Werte wie in JS)."""
    if _bmp(s):
        return s[start:end]
    units = s.encode("utf-16-le", "surrogatepass")
    n = len(units) // 2
    a = max(0, n + start) if start < 0 else min(start, n)
    b = n if end is None else (max(0, n + end) if end < 0 else min(end, n))
    if b <= a:
        return ""
    return units[2 * a : 2 * b].decode("utf-16-le", "surrogatepass")


# ------------------------------------------------------------------ Reguläre Ausdrücke wie in JavaScript

_WORD = "A-Za-z0-9_"
_TRANSLATE_OUT = {
    "s": f"[{_JS_WS}]",
    "S": f"[^{_JS_WS}]",
    "d": "[0-9]",
    "D": "[^0-9]",
    "w": f"[{_WORD}]",
    "W": f"[^{_WORD}]",
    "b": f"(?:(?<=[{_WORD}])(?![{_WORD}])|(?<![{_WORD}])(?=[{_WORD}]))",
    "B": f"(?:(?<=[{_WORD}])(?=[{_WORD}])|(?<![{_WORD}])(?![{_WORD}]))",
}
_JS_DOT = "[^" + "".join(chr(c) for c in (10, 13, 0x2028, 0x2029)) + "]"
_TRANSLATE_IN = {"s": _JS_WS, "d": "0-9", "w": _WORD}


def translate_js_regex(src: str) -> str:
    """JS-Muster (ohne u-Flag) → gleichwertiges Python-Muster."""
    out: list[str] = []
    i, n = 0, len(src)
    in_class = False
    class_start = False
    while i < n:
        ch = src[i]
        if ch == "\\" and i + 1 < n:
            nx = src[i + 1]
            if in_class:
                if nx in _TRANSLATE_IN:
                    out.append(_TRANSLATE_IN[nx])
                elif nx in "SDWbB":
                    raise ValueError(f"\\{nx} in a character class is not supported: {src}")
                else:
                    out.append(ch + nx)
            else:
                out.append(_TRANSLATE_OUT.get(nx, ch + nx))
            i += 2
            class_start = False
            continue
        if in_class:
            if ch == "]" and not class_start:
                in_class = False
                out.append(ch)
            elif ch == "[":
                out.append("\\[")  # in JS ein normales Zeichen, in Python sonst „nested set“
            else:
                out.append(ch)
            class_start = class_start and ch == "^"
            i += 1
            continue
        if ch == "[":
            in_class = True
            class_start = True
            out.append(ch)
        elif ch == ".":
            out.append(_JS_DOT)
        elif ch == "$":
            out.append(r"\Z")  # Python-$ passt auch vor einem letzten \n
        else:
            out.append(ch)
        i += 1
    return "".join(out)


_RE_CACHE: dict[tuple[str, str], re.Pattern[str]] = {}


def jsre(src: str, flags: str = "") -> re.Pattern[str]:
    key = (src, flags)
    pat = _RE_CACHE.get(key)
    if pat is None:
        pat = re.compile(translate_js_regex(src), re.IGNORECASE if "i" in flags else 0)
        _RE_CACHE[key] = pat
    return pat


# ------------------------------------------------------------------ Kollation wie String.prototype.localeCompare (ICU, CLDR-Root)

def _hex_chars(text: str) -> list[str]:
    return [chr(int(h, 16)) for h in text.split()]


# Gruppen in Reihenfolge der Primärgewichte (Code-Punkte hex, „|“ trennt Gruppen); Zeichen einer Gruppe
# unterscheiden sich nur auf der dritten Stufe. Erzeugt mit mobile/parity/gen_collation.js (Node 24, ICU).
_PUNCT_GROUPS_HEX = (
    "0009|000a|000b|000c|000d|0085|2028|2029|"
    "0020 3000 2000 2001 2002 2003 2004 2005 2006 2008 2009 200a 00a0 2007 202f|203e|005f|2017|002d|2010 2011|2012|"
    "2013|2014|2015|2053|002c|003b|204f|003a|0021|203c|2049|00a1|003f|2048|2047|00bf|203d|002e 2024|2025|2026|00b7|"
    "2055|2056|2058|2059|205a|205b|205c|205d|205e|0027 2018 2019 201a 201b|2039|203a|0022 201c 201d 201e 201f|00ab|"
    "00bb|0028|0029|005b|005d|007b|007d|2045|2046|2016|00a7|00b6|204b|0040|002a|204e|2051|002f|005c|0026|204a|0023|"
    "0025|2030|2031|2020|2021|2022|2023|2027|2043|204c|204d|2032|2033|2034|2057|2035|2036|2037|2038|203b|203f|2054|"
    "2040|2050|2041|2042|0060|00b4|005e|00af|00a8|00b8|00b0|00a9|00ae|2190|2192|2191|2193|2194|2195|2196|2197|2198|"
    "2199|002b|00b1|00f7|00d7|003c|003d|003e|00ac|007c|00a6|007e|2212|2052|2044|00a4|00a2|0024|00a3|00a5|20a0|20a1|"
    "20a2|20a3|20a4|20a5|20a6|20a9|20aa|20ab|20ac|20ad|20ae|20af|20b0|20b1|20b2|20b3|20b4|20b5|20b6|20b7|20b8|20b9|"
    "20ba|20bb|20bc|20bd|20be|20bf|20c0|"
)
_PUNCT_GROUPS = [_hex_chars(g) for g in "".join(_PUNCT_GROUPS_HEX).split("|") if g.strip()]
_IGNORABLE = frozenset(_hex_chars("00ad 200b 200c 200d 200e 200f 202a 202b 202c 202d 202e 034f feff 2060 2061 2062 2063 2064"))
_MARK_ORDER = _hex_chars(
    "0332 0313 0343 0314 0301 0341 0300 0340 0306 0302 030c 030a 0342 0308 0344 030b 0303 0307 0338 0327 0328 0304 "
    "030d 030e 0312 0315 031a 033d 033e 033f 0346 034a 034b 034c 0350 0351 0352 0357 035b 035d 035e 0316 0317 0318 "
    "0319 031c 031d 031e 031f 0320 0329 032a 032b 032c 032f 0333 033a 033b 033c 0347 0348 0349 034d 034e 0353 0354 "
    "0355 0356 0359 035a 035c 035f 0362 0336 0337 0335 0305 0309 030f 0310 0311 031b 0321 0322 0323 0324 0325 0326 "
    "032d 032e 0330 0331 0334 0339 0345 0358 0360 0361 0363 0368 0369 0364 036a 0365 036b 0366 036c 036d 0367 036e "
    "036f "
)
_PUNCT: dict[str, tuple[int, int]] = {ch: (gi, ci) for gi, grp in enumerate(_PUNCT_GROUPS) for ci, ch in enumerate(grp)}
_SPACE_RANK = _PUNCT[" "][0]
_MARK_RANK = {ch: i + 1 for i, ch in enumerate(_MARK_ORDER)}
_STROKE = _MARK_RANK[chr(0x338)]
# Lateinische Buchstaben ohne kanonische Zerlegung: Code-Punkt → (Primär-Buchstaben, Akzent auf Stufe 2, Stufe 3)
_SPECIAL_LETTERS: dict[str, tuple[str, int, int]] = {
    chr(cp): v
    for cp, v in (
        (0xDF, ("ss", 0, 2)), (0x1E9E, ("ss", 0, 3)), (0xE6, ("ae", 0, 2)), (0xC6, ("ae", 0, 3)),
        (0x153, ("oe", 0, 2)), (0x152, ("oe", 0, 3)), (0xF8, ("o", _STROKE, 0)), (0xD8, ("o", _STROKE, 1)),
        (0x142, ("l", _STROKE, 0)), (0x141, ("l", _STROKE, 1)), (0x111, ("d", _STROKE, 0)), (0x110, ("d", _STROKE, 1)),
        (0xF0, ("d", _STROKE + 1, 0)), (0xD0, ("d", _STROKE + 1, 1)),
    )
}
_LETTER_EXTRA = {chr(0x131): 8.5, chr(0x14B): 13.5, chr(0xFE): 26.0}  # Rang zwischen a=0 … z=25


def _letter_primary(lower: str) -> tuple[int, float]:
    if "a" <= lower <= "z":
        return (4, ord(lower) - 97)
    if lower in _LETTER_EXTRA:
        return (4, _LETTER_EXTRA[lower])
    return (5, ord(lower))


def collation_key(s: Any, numeric: bool = False, _compat: bool = False) -> tuple[tuple[Any, ...], tuple[int, ...], tuple[int, ...]]:
    """Sortierschlüssel wie Intl.Collator("de"/"en", {numeric}).compare: erst Grundzeichen, dann Akzente, dann Groß/klein.

    Leerzeichen und Satzzeichen zählen (alternate = non-ignorable), Ziffernfolgen mit numeric als Zahl
    (führende Nullen ohne Bedeutung). Ziffern aus Kompatibilitätszeichen („½“, „²“) zählen mit numeric nicht als
    Zahl: ICU sortiert sie hinter alle Zahlen, aber vor die Buchstaben.
    """
    if not isinstance(s, str):
        s = js_str(s)
    text = unicodedata.normalize("NFD", s)
    prim: list[tuple[Any, ...]] = []
    sec: list[int] = []
    ter: list[int] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if numeric and _compat and unicodedata.decimal(ch, None) is not None:
            prim.append((3.25, unicodedata.decimal(ch)))
            sec.append(0)
            ter.append(0)
            i += 1
            continue
        if numeric and unicodedata.decimal(ch, None) is not None:
            j, v = i, 0
            while j < n and unicodedata.decimal(text[j], None) is not None:
                v = v * 10 + unicodedata.decimal(text[j])
                j += 1
            prim.append((3, v))
            sec.append(0)
            ter.append(0)
            i = j
            continue
        i += 1
        if ch in _IGNORABLE:
            continue
        p = _PUNCT.get(ch)
        if p is not None:
            prim.append((1, p[0]))
            sec.append(0)
            ter.append(p[1])
            continue
        cat = unicodedata.category(ch)
        if cat[0] == "M":
            sec.append(_MARK_RANK.get(ch, 1000 + ord(ch)))
            ter.append(0)
            continue
        if cat == "Nd":
            prim.append((3, unicodedata.decimal(ch)))
            sec.append(0)
            ter.append(0)
            continue
        if cat[0] == "L":
            sp = _SPECIAL_LETTERS.get(ch)
            if sp is not None:
                letters, mark, t = sp
                for k, lch in enumerate(letters):
                    prim.append(_letter_primary(lch))
                    sec.append(0)
                    ter.append(t)
                    if mark and k == 0:
                        sec.append(mark)
                        ter.append(0)
                continue
            compat = unicodedata.normalize("NFKD", ch)
            if compat != ch:
                sub = collation_key(compat, numeric, True)
                prim.extend(sub[0])
                sec.extend(sub[1])
                ter.extend(t + 4 for t in sub[2])
                continue
            lower = ch.lower()
            if len(lower) != 1:
                lower = ch
            prim.append(_letter_primary(lower))
            sec.append(0)
            ter.append(1 if ch != lower else 0)
            continue
        if cat[0] == "N":
            compat = unicodedata.normalize("NFKD", ch)
            if compat != ch:
                sub = collation_key(compat, numeric, True)
                prim.extend(sub[0])
                sec.extend(sub[1])
                ter.extend(t + 4 for t in sub[2])
            else:
                prim.append((3.5, ord(ch)))
                sec.append(0)
                ter.append(0)
            continue
        if cat[0] == "Z":
            prim.append((1, _SPACE_RANK))
            sec.append(0)
            ter.append(20)
            continue
        if cat[0] in "PS":
            prim.append((2, ord(ch)))
            sec.append(0)
            ter.append(0)
            continue
        if cat in ("Cc", "Cf"):
            continue  # übrige Steuer- und Formatzeichen sind in ICU ignorierbar
        prim.append((6, ord(ch)))
        sec.append(0)
        ter.append(0)
    return (tuple(prim), tuple(sec), tuple(ter))


def locale_compare(a: Any, b: Any, numeric: bool = False) -> int:
    ka, kb = collation_key(a, numeric), collation_key(b, numeric)
    return (ka > kb) - (ka < kb)
