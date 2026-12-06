"""Volltext und Themenwörter der PDFs für die Graph-Ansicht (Courses → „Graph“). Ohne KI, nur Zählen.

Liest den Text jeder PDF in den Kursordnern einmal (pypdf, ~0,2 s je Datei; Rayyans 203 PDFs: 34 s) und merkt sich
je Pfad mit Größe und Änderungszeit, welche Wortstämme wie oft auf welchen Seiten stehen. Danach werden nur neue
oder geänderte Dateien gelesen. Daraus entstehen:
  text-index.json   je Datei Seiten, Wörter und alle Wortstämme mit Seiten (Volltextsuche in der App)
  text-topics.json  je Datei die kennzeichnendsten Begriffe (TF-IDF) für Themenlinien und gemeinsame Themen

Wortstämme bildet web/src/lib/graph-text.ts genauso (`stem`), sonst findet die Suche nichts: beide gleich ändern
und VERSION erhöhen (dann wird alles neu gelesen).
"""

from __future__ import annotations

import logging
import math
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Optional

from .common import DATA_DIR, load_config, read_json, write_json
from .sources import active_courses
from .textfix import repair

INDEX = DATA_DIR / "text-index.json"
TOPICS = DATA_DIR / "text-topics.json"
VERSION = 1  # Lesen/Wortstämme geändert → alle PDFs neu lesen
TOPIC_RULES = 4  # nur Themen/Ähnlichkeit geändert → aus dem Index neu rechnen (< 1 s)
MAX_PAGES = 400  # sehr lange PDFs (Skripte, Bücher) nur vorne lesen
TOP_TERMS = 40
VEC_TERMS = 120  # Begriffe je Datei für die Ähnlichkeit
MIN_SIM = 0.06
MAX_NEAR = 10
MIN_WORDS = 40  # weniger Text = Scan oder Folien als Bild, keine Themen

# Lateinische Buchstaben samt Umlauten; Ziffern, Formeln und kaputte Zeichen fallen weg.
WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")
HYPHEN_BREAK = re.compile(r"([A-Za-zÀ-ÖØ-öø-ÿ])-[ \t]*\n[ \t]*([a-zà-öø-ÿ])")
FOLD = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "é": "e", "è": "e", "à": "a", "á": "a", "ç": "c"})
SUFFIXES = ("en", "er", "es", "em", "e", "s", "n")


def stem(word: str) -> str:
    """Grober Wortstamm, deutsch und englisch: „Prozesse“, „Prozessen“, „Prozesses“ → „prozess“, „patterns“ → „pattern“.
    Gleiche Regel in graph-text.ts."""
    w = word.lower().translate(FOLD)
    for suf in SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            if suf == "s" and w[-2] in "isu":
                continue  # „Prozess“, „class“, „Preis“, „Status“ bleiben
            if suf == "n" and w[-2] != "l":
                continue  # nur „Regeln“ → „regel“; „Funktion“, „Termin“, „Daten“ bleiben
            w = w[: -len(suf)]
            break
    if w.endswith("niss") or w.endswith("inn"):
        w = w[:-1]  # „Ergebnisse“ → „ergebnis“, „Studentinnen“ → „studentin“
    return w


def keep(word: str) -> bool:
    """Wörter ab 4 Buchstaben, Abkürzungen in Großbuchstaben ab 3 (UML, SQL, ERP), keine Füllwörter."""
    if len(word) < 3 or (len(word) == 3 and not word.isupper()):
        return False
    return word.lower() not in STOP


# Füllwörter: nie im Index (auch nicht in der Suche).
STOP = set(
    """
    aber alle allem allen aller alles also ander andere anderem anderen anderer anderes anders auch auf aus bei beim bereits
    bzgl bzw dabei dadurch dafür daher damit danach dann daran darauf daraus darin darum darüber davon dazu dein deine deinem
    deinen deiner deines denn deren derer derselbe derselben dessen dich dies diese diesem diesen dieser dieses doch dort
    durch ebenfalls eher eigene eigenen eigentlich einem einen einer eines einige einigen einiger einiges einmal etwa etwas
    euch euer eure eurem euren eurer eures falls ferner für gegen gemäß genau gewesen gibt gilt habe haben hatte hatten
    häufig hier hierbei hierzu hinter ihre ihrem ihren ihrer ihres immer indem insbesondere jede jedem jeden jeder jedes
    jedoch jene jenem jenen jener jenes jetzt jeweils kann kein keine keinem keinen keiner keines können könnte machen
    manche manchem manchen mancher manches mehr mein meine meinem meinen meiner meines meist meistens mittels muss musste
    nach nicht nichts noch oder ohne sehr sein seine seinem seinen seiner seines seit selbst sich sind sodass solche
    solchem solchen solcher solches soll sollen sollte sondern sonst sowie sowohl über unter unsere unserem unseren
    unserer unseres viel viele vielen vieler vom von wann warum während waren wurde wurden welche welchem welchen welcher
    welches wenig wenige weniger wenn werde werden weil weiter weitere weiteren weiterer weiteres wieder will wird wobei
    wollen worden würde würden zudem zum zur zwar zwischen somit siehe sowie lassen lässt dass daß erste ersten erster
    erstes zweite zweiten dritte gute guten besser neue neuen neuer neues beispielsweise bsp ggf evtl vgl usw etc
    about above after again against also although always among another anyone anything around because been before
    being below between both cannot could does doing done down during each either else enough even ever every first
    following from further given goes going have having here hers herself himself however into itself just last least
    less like made make makes many might more most much must myself never next none nothing often only other others
    otherwise over perhaps quite rather really same second several shall should show shown since some something
    sometimes still such than that their theirs them themselves then there therefore these they thing things this
    those though through thus together under unless until upon used uses using very want well were what whatever when
    where whether which while whom whose will with within without would your yours based
    """.split()
)

# Kleine Funktionswörter: entscheiden, ob eine Datei deutsch oder englisch ist (deutsch: nur Nomen als Themen).
DE_MARK = set("der die das und ist nicht mit den dem des ein eine für auf sich auch sind wird von zu im".split())
EN_MARK = set("the and is of to in that for it with as are this be on by not an or can which".split())

# Kommen in fast jeder Uni-Datei vor: bleiben in der Suche, sind aber kein Thema.
NOT_TOPIC_WORDS = """
    folie folien seite seiten slide slides page pages abbildung abbildungen quelle quellen kapitel chapter vorlesung
    vorlesungen lecture lectures übung übungen uebung exercise exercises aufgabe aufgaben task tasks lösung lösungen
    loesung solution solutions beispiel beispiele example examples frage fragen question questions hinweis hinweise
    punkte punkt points copyright rights reserved http https html universität universitaet university köln koeln
    cologne lehrstuhl institut professor dozent wintersemester sommersemester semester termin termine datum woche wochen
    week weeks teil teile part summary zusammenfassung überblick overview agenda inhalt inhalte contents literatur
    literature tabelle table figure prüfung klausur exam ilias email mail telefon raum room gebäude uhr bitte please
    gruppe gruppen group groups abgabe abgaben submission insgesamt total richtig falsch true false antwort antworten
    answer answers bearbeitung bearbeiten notes note stand version minuten minute stunden stunde tipp tipps tip tips
    bachelor master teilnehmer teilnehmerinnen vorstellung anmeldung registration organisatorisches organisation
    informationen information info selbststudium lerneinheit lerneinheiten lernprozess lernziel lernziele learning
    hierfür hierbei hierzu daraufhin bestimmen berechnen zeigen beweisen begründen erläutern beschreiben nennen erklären
    skizzieren diskutieren geben gegeben finden ermitteln überprüfen prüfen tomorrow today heute morgen montag dienstag
    mittwoch donnerstag freitag monday tuesday wednesday thursday friday januar februar oktober november dezember
    january february october december fall falls folgende folgenden folgt beachten sehen sieht siehe ihnen text modul
    module herr frau wise sose studierende students public private static void return class string double float boolean true false null new import
""".split()
CAMEL = re.compile(r"^[a-z]+[A-Z]")  # Code auf Folien („getArea“, „visitCircle“): suchbar, aber kein Thema
NOT_TOPIC = {stem(w) for w in NOT_TOPIC_WORDS}


# ------------------------------------------------------------------ Lesen


def course_roots(cfg: dict[str, Any]) -> list[tuple[str, str, Path]]:
    """(Kurs-Id, Titel, Kursordner) der ausgewählten Kurse – wie pdfshape.course_pdfs."""
    target = Path(cfg.get("targetDir") or "")
    out = []
    for c in active_courses(cfg, os.environ):  # ILIAS wie bisher, Moodle nur mit Schalter (sources.py)
        root = target / (c.get("folder") or c["title"])
        if root.is_dir():
            out.append((str(c.get("id") or c["title"]), str(c.get("title") or ""), root))
    return out


def pdfs_of(root: Path) -> list[Path]:
    return sorted(
        p
        for p in root.rglob("*")
        if p.suffix.lower() == ".pdf" and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )


def read_pdf(path: Path) -> dict[str, Any]:
    """Seiten, Wortzahl und je Wortstamm: Anzahl, Seiten, häufigste Schreibweise."""
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    counts: Counter[str] = Counter()
    pages_of: dict[str, list[int]] = defaultdict(list)
    forms: dict[str, Counter[str]] = defaultdict(Counter)
    words = 0
    de = en = 0
    try:
        reader = PdfReader(str(path))
        total = len(reader.pages)
    except Exception:  # noqa: BLE001 – kaputt oder verschlüsselt
        return {"pages": 0, "words": 0, "t": "", "err": True}
    for i, page in enumerate(reader.pages[:MAX_PAGES], start=1):
        try:
            raw = page.extract_text() or ""
        except Exception:  # noqa: BLE001 – einzelne kaputte Seite überspringen
            continue
        text = HYPHEN_BREAK.sub(r"\1\2", "\n".join(repair(line) for line in raw.splitlines()))
        seen: set[str] = set()
        for m in WORD.finditer(text):
            w = m.group()
            words += 1
            low = w.lower()
            if low in DE_MARK:
                de += 1
            elif low in EN_MARK:
                en += 1
            if not keep(w):
                continue
            s = stem(w)
            counts[s] += 1
            forms[s][w] += 1
            if s not in seen:
                seen.add(s)
                pages_of[s].append(i)
    lines = []
    for s, n in counts.most_common():
        form = best_form(forms[s])
        lines.append(f"{s}\t{n}\t{','.join(map(str, pages_of[s]))}\t{form}")
    return {"pages": total, "words": words, "lang": "de" if de >= en else "en", "t": "\n".join(lines)}


def best_form(forms: Counter[str]) -> str:
    """Häufigste Schreibweise; bei Gleichstand die großgeschriebene (deutsche Nomen), Satzanfänge zählen weniger."""
    return max(forms.items(), key=lambda kv: (kv[1] + (0.5 if kv[0][:1].isupper() and not kv[0].isupper() else 0), -len(kv[0])))[0]


def parse_terms(t: str) -> list[tuple[str, int, str]]:
    out = []
    for line in t.split("\n"):
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) == 4:
            out.append((parts[0], int(parts[1]), parts[3]))
    return out


# ------------------------------------------------------------------ Themen


def weights_of(
    entries: dict[str, dict[str, Any]], course_of: dict[str, str], titles: dict[str, str]
) -> tuple[dict[str, list[tuple[float, str]]], dict[str, str]]:
    """TF-IDF je Datei (absteigend) und eine Schreibweise je Stamm für alle Dateien."""
    docs = {p: parse_terms(e.get("t", "")) for p, e in entries.items() if e.get("words", 0) >= MIN_WORDS}
    n_docs = len(docs)
    df: Counter[str] = Counter()
    for terms in docs.values():
        df.update(s for s, _, _ in terms)

    # Schreibweise über alle Dateien (gleiches Wort sieht überall gleich aus)
    form_votes: dict[str, Counter[str]] = defaultdict(Counter)
    for terms in docs.values():
        for s, n, form in terms:
            form_votes[s][form] += n
    label = {s: best_form(c) for s, c in form_votes.items()}

    # Floskeln eines Kurses: Stämme in ≥ 60 % seiner Dateien (Name der Lehrenden, Fußzeile, Kursname)
    by_course: dict[str, list[str]] = defaultdict(list)
    for p in docs:
        by_course[course_of.get(p, "")].append(p)
    boiler: dict[str, set[str]] = {}
    for course, paths in by_course.items():
        cdf: Counter[str] = Counter()
        for p in paths:
            cdf.update(s for s, _, _ in docs[p])
        boiler[course] = {s for s, c in cdf.items() if c >= 0.5 * len(paths)} if len(paths) >= 5 else set()
    # Wörter aus dem Kursnamen stehen in jeder Kopfzeile („Mathematik für Studierende der Informatik“): nie ein Thema
    title_words = {c: {stem(w) for w in WORD.findall(t) if len(w) >= 4} for c, t in titles.items()}

    out: dict[str, list[tuple[float, str]]] = {}
    for p, terms in docs.items():
        german = entries[p].get("lang", "de") == "de"
        own_boiler = boiler.get(course_of.get(p, ""), set())
        own_title = title_words.get(course_of.get(p, ""), set())
        weights = []
        for s, n, form in terms:
            if n < 2 or s in NOT_TOPIC or s in own_title or len(s) < 3:
                continue
            # Deutsch: Themen sind Nomen (groß geschrieben) oder Abkürzungen; „steuern“, „kartesische“ nicht
            if german and not form[:1].isupper():
                continue
            if CAMEL.match(form):
                continue
            d = df[s]
            if n_docs >= 8 and d / n_docs > 0.35:
                continue  # steht fast überall
            w = (1 + math.log(n)) * math.log((n_docs + 1) / d)
            if s in own_boiler:
                w *= 0.15
            if d == 1:
                w *= 0.45  # nur in dieser einen Datei: oft ein Fallbeispiel („Solarium“), seltener ein Fachbegriff
            weights.append((w, s))
        weights.sort(reverse=True)
        out[p] = weights
    return out, label


def topics(entries: dict[str, dict[str, Any]], course_of: dict[str, str], titles: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Je Datei: `top` = die TOP_TERMS kennzeichnendsten Begriffe [[stem, Schreibweise, Gewicht], …] (L2-normiert)
    und `near` = ähnlichste Dateien [[Pfad, Ähnlichkeit, [gemeinsame Begriffe]], …] (Kosinus über 120 Begriffe)."""
    weights, label = weights_of(entries, course_of, titles)
    vecs: dict[str, dict[str, float]] = {}
    out: dict[str, dict[str, Any]] = {}
    for p, ws in weights.items():
        top = ws[:TOP_TERMS]
        norm = math.sqrt(sum(w * w for w, _ in top)) or 1.0
        out[p] = {"top": [[s, label.get(s, s), round(w / norm, 4)] for w, s in top], "near": []}
        big = ws[:VEC_TERMS]
        n2 = math.sqrt(sum(w * w for w, _ in big)) or 1.0
        vecs[p] = {s: w / n2 for w, s in big}

    paths = [p for p in vecs if vecs[p]]
    near: dict[str, list[tuple[float, str, list[str]]]] = defaultdict(list)
    for i, a in enumerate(paths):
        va = vecs[a]
        for b in paths[i + 1 :]:
            vb = vecs[b]
            small, big = (va, vb) if len(va) <= len(vb) else (vb, va)
            sim = sum(w * big.get(s, 0.0) for s, w in small.items())
            if sim < MIN_SIM:
                continue
            shared = sorted((s for s in small if s in big and va[s] * vb[s] >= 0.0004), key=lambda s: -va[s] * vb[s])[:5]
            if len(shared) < 2:
                continue  # ein einziges gemeinsames Wort („Funktion“) ist Zufall
            names = [label.get(s, s) for s in shared]
            near[a].append((sim, b, names))
            near[b].append((sim, a, names))
    for p, lst in near.items():
        lst.sort(reverse=True)
        out[p]["near"] = [[q, round(sim, 3), names] for sim, q, names in lst[:MAX_NEAR]]
    return out


# ------------------------------------------------------------------ Ablauf


def refresh(progress: Optional[Callable[[int, int], None]] = None, should_stop: Optional[Callable[[], bool]] = None) -> dict[str, Any]:
    """Neue/geänderte PDFs lesen, Index und Themen schreiben (Themen immer über alle Dateien neu, < 1 s). Zwischendurch speichern, damit ein Abbruch nichts verliert."""
    started = time.time()
    old = read_json(INDEX, {})
    known: dict[str, Any] = old.get("files", {}) if old.get("version") == VERSION else {}
    cfg = load_config()

    course_of: dict[str, str] = {}
    titles: dict[str, str] = {}
    current: list[tuple[Path, int, int]] = []
    for course_id, title, root in course_roots(cfg):
        titles[course_id] = title
        for p in pdfs_of(root):
            try:
                st = p.stat()
            except OSError:
                continue
            course_of[str(p)] = course_id
            current.append((p, st.st_size, int(st.st_mtime)))

    files: dict[str, Any] = {}
    todo = []
    for p, size, mtime in current:
        prev = known.get(str(p))
        if prev and prev.get("size") == size and prev.get("mtime") == mtime:
            files[str(p)] = prev
        else:
            todo.append((p, size, mtime))

    def save() -> None:
        write_json(INDEX, {"version": VERSION, "built": int(time.time() * 1000), "files": files})

    for i, (p, size, mtime) in enumerate(todo, start=1):
        if should_stop and should_stop():
            break
        files[str(p)] = {"size": size, "mtime": mtime, **read_pdf(p)}
        if progress:
            progress(i, len(todo))
        if i % 25 == 0:
            save()

    changed = bool(todo) or set(files) != set(known) or old.get("version") != VERSION
    if changed or read_json(TOPICS, {}).get("rules") != TOPIC_RULES:
        save()
        top = topics(files, course_of, titles)
        write_json(
            TOPICS,
            {
                "version": VERSION,
                "rules": TOPIC_RULES,
                "built": int(time.time() * 1000),
                "files": {
                    p: {"pages": e.get("pages", 0), "words": e.get("words", 0), **top.get(p, {"top": [], "near": []})}
                    for p, e in files.items()
                },
            },
        )
    return {"count": len(files), "read": len(todo), "changed": changed, "seconds": round(time.time() - started, 1)}


def exists() -> bool:
    return INDEX.exists() and TOPICS.exists()
