// Volltextsuche der Graph-Ansicht: findet Wörter in allen PDFs mit Anzahl und Seiten, ohne KI.
// Den Index baut der Python-Helfer (services/ilias-sync/studi_sync/textindex.py): je Datei Zeilen
// „stem\tAnzahl\tSeiten\tSchreibweise“. `stem` muss genau wie dort rechnen, sonst findet die Suche nichts.
// Bewusst ohne Abhängigkeiten, damit es auch in Node getestet werden kann.

const FOLD: Record<string, string> = { ä: "a", ö: "o", ü: "u", ß: "ss", é: "e", è: "e", à: "a", á: "a", ç: "c" };
const SUFFIXES = ["en", "er", "es", "em", "e", "s", "n"];
const WORD = /[A-Za-zÀ-ÖØ-öø-ÿ]+/g;
// Füllwörter in der Suchanfrage („kosten der produktion“): stehen nicht im Index, sonst fände UND-Suche nichts
const QUERY_STOP = new Set("der die das den dem des und oder ein eine mit von zu zum zur ist im in an auf für the and of for to in on with a an is".split(" "));

/** Grober Wortstamm wie textindex.py `stem`: „Prozesse“ → „prozess“, „Deckungsbeiträge“ → „deckungsbeitrag“. */
export function stem(word: string): string {
  let w = word.toLowerCase().replace(/[äöüßéèàáç]/g, (c) => FOLD[c] ?? c);
  for (const suf of SUFFIXES) {
    if (w.endsWith(suf) && w.length - suf.length >= 4) {
      if (suf === "s" && "isu".includes(w[w.length - 2])) continue; // „Prozess“, „Preis“, „Status“
      if (suf === "n" && w[w.length - 2] !== "l") continue; // nur „Regeln“ → „regel“
      w = w.slice(0, -suf.length);
      break;
    }
  }
  if (w.endsWith("niss") || w.endsWith("inn")) w = w.slice(0, -1);
  return w;
}

/** Klein, ohne Umlaute wie `stem` („Übung“ → „ubung“). */
export const foldWord = (w: string) => w.toLowerCase().replace(/[äöüßéèàáç]/g, (c) => FOLD[c] ?? c);
const fold = foldWord;

/** Wörter einer Suchanfrage: Stamm und ganzes Wort (ohne Füllwörter und Einzelbuchstaben). */
export function queryWords(query: string): { stem: string; word: string }[] {
  const out: { stem: string; word: string }[] = [];
  for (const m of query.matchAll(WORD)) {
    const w = m[0];
    if (w.length < 2 || QUERY_STOP.has(w.toLowerCase())) continue;
    const s = stem(w);
    if (!out.some((x) => x.stem === s)) out.push({ stem: s, word: fold(w) });
  }
  return out;
}

export interface TextHit {
  path: string;
  count: number; // wie oft die Wörter vorkommen
  score: number; // Rangfolge: genaue Treffer zählen voll, Wortteile („Fixkosten“ bei „Kosten“) weniger
  pages: number[]; // Seiten (bei mehreren Wörtern: wo alle zusammen stehen, sonst alle)
  together: boolean; // mehrere Wörter auf denselben Seiten
}

export interface TextResult {
  hits: TextHit[];
  forms: string[]; // gefundene Schreibweisen („Deckungsbeitrag“, „Deckungsbeitragsrechnung“)
  words: number; // Anzahl Suchwörter
}

type Posting = { file: number; count: number; pages: string; form: string };

/** Index aus text-index.json (je Pfad die Zeilen), einmal aufgebaut, dann schnell durchsuchbar. */
export class TextIndex {
  readonly paths: string[];
  private vocab = new Map<string, Posting[]>();
  private keys: string[];

  constructor(files: Record<string, string>) {
    this.paths = Object.keys(files);
    this.paths.forEach((p, file) => {
      const text = files[p];
      let start = 0;
      while (start < text.length) {
        let end = text.indexOf("\n", start);
        if (end < 0) end = text.length;
        const line = text.slice(start, end);
        start = end + 1;
        const a = line.indexOf("\t");
        const b = line.indexOf("\t", a + 1);
        const c = line.indexOf("\t", b + 1);
        if (a < 0 || b < 0 || c < 0) continue;
        const key = line.slice(0, a);
        const posting = { file, count: Number(line.slice(a + 1, b)), pages: line.slice(b + 1, c), form: line.slice(c + 1) };
        const list = this.vocab.get(key);
        if (list) list.push(posting);
        else this.vocab.set(key, [posting]);
      }
    });
    this.keys = [...this.vocab.keys()];
  }

  /** Stämme, die zum Suchwort passen, und ob genau: gleicher Stamm (genau) oder Wort als Anfang („deckungsbeitrag“ →
   *  „deckungsbeitragsrechnung“). Nur wenn es davon nichts gibt, auch Stamm mitten im Wort („kalkulationszins“ →
   *  „mischkalkulationszins“), sonst fände „Porter“ auch „Support“ und „important“.
   *  Kurze Wörter (UML, ERP) nur genau, sonst fände „UML“ auch „Umlaufvermögen“. */
  private matching(q: { stem: string; word: string }): [string, boolean][] {
    if (q.stem.length <= 3) return this.vocab.has(q.stem) ? [[q.stem, true]] : [];
    const direct: [string, boolean][] = [];
    const inner: [string, boolean][] = [];
    for (const k of this.keys) {
      if (k === q.stem) direct.push([k, true]);
      else if (k.startsWith(q.word)) direct.push([k, false]);
      else if (k.includes(q.stem)) inner.push([k, false]);
    }
    return direct.length ? direct : inner;
  }

  private formList: string[] | null = null;

  /** Je Wortstamm die häufigste Schreibweise („Did you mean …?“ in der Suche kennt so auch Wörter aus den PDFs).
   *  Nur Wörter aus mindestens zwei Dateien, damit Tippfehler nicht zu Zufallswörtern („XYZ“) führen. */
  words(): string[] {
    if (!this.formList) {
      this.formList = [];
      for (const list of this.vocab.values()) {
        if (list.length < 2) continue;
        let best = list[0];
        for (const p of list) if (p.count > best.count) best = p;
        this.formList.push(best.form);
      }
    }
    return this.formList;
  }

  search(query: string, only?: Set<string>): TextResult {
    const words = queryWords(query);
    if (!words.length) return { hits: [], forms: [], words: 0 };
    const formCount = new Map<string, number>();
    type Acc = { count: number; score: number; pages: Set<number>[]; all: Set<number> };
    let acc: Map<number, Acc> | null = null;

    for (const q of words) {
      const per = new Map<number, { count: number; score: number; pages: Set<number> }>();
      for (const [key, exact] of this.matching(q)) {
        for (const p of this.vocab.get(key)!) {
          if (only && !only.has(this.paths[p.file])) continue;
          const e = per.get(p.file) ?? { count: 0, score: 0, pages: new Set<number>() };
          e.count += p.count;
          e.score += exact ? p.count : 0.4 * p.count;
          for (const n of p.pages.split(",")) if (n) e.pages.add(Number(n));
          per.set(p.file, e);
          formCount.set(p.form, (formCount.get(p.form) ?? 0) + (exact ? 3 : 1) * p.count);
        }
      }
      // UND: jede Datei muss jedes Wort enthalten
      const next = new Map<number, Acc>();
      for (const [file, e] of per) {
        const prev: Acc | null = acc ? (acc.get(file) ?? null) : null;
        if (acc && !prev) continue;
        next.set(file, {
          count: (prev?.count ?? 0) + e.count,
          score: (prev?.score ?? 0) + e.score,
          pages: [...(prev?.pages ?? []), e.pages],
          all: new Set([...(prev?.all ?? []), ...e.pages]),
        });
      }
      acc = next;
    }

    const hits: TextHit[] = [...(acc ?? new Map<number, Acc>()).entries()].map(([file, e]) => {
      const together = e.pages.length > 1 ? [...e.pages[0]].filter((n) => e.pages.every((s) => s.has(n))) : [];
      const pages = (together.length ? together : [...e.all]).sort((a, b) => a - b);
      return { path: this.paths[file], count: e.count, score: e.score, pages, together: together.length > 0 };
    });
    hits.sort((a, b) => Number(b.together) - Number(a.together) || b.score - a.score || a.path.localeCompare(b.path));
    const forms = [...formCount.entries()].sort((a, b) => b[1] - a[1]).map(([f]) => f);
    return { hits, forms: dedupeForms(forms).slice(0, 4), words: words.length };
  }
}

/** „Prozess“ und „prozess“ nur einmal zeigen, doppelt gelesenen PDF-Text („VerhandlungsmachtVerhandlungsmacht“) nie. */
function dedupeForms(forms: string[]): string[] {
  const seen = new Set<string>();
  return forms.filter((f) => {
    const k = f.toLowerCase();
    if (seen.has(k) || (k.length % 2 === 0 && k.slice(0, k.length / 2) === k.slice(k.length / 2))) return false;
    seen.add(k);
    return true;
  });
}

/** „p. 3, 4, 9“ – lange Listen gekürzt („p. 3, 4, 9 +12 more“), Folgen zusammengefasst („p. 12–15“). */
export function pagesLabel(pages: number[], max = 6): string {
  if (!pages.length) return "";
  const runs: string[] = [];
  for (let i = 0; i < pages.length; i++) {
    let j = i;
    while (j + 1 < pages.length && pages[j + 1] === pages[j] + 1) j++;
    runs.push(j - i >= 2 ? `${pages[i]}–${pages[j]}` : j > i ? `${pages[i]}, ${pages[j]}` : `${pages[i]}`);
    i = j;
  }
  const flat = runs.join(", ").split(", ");
  const shown = flat.slice(0, max).join(", ");
  return `p. ${shown}${flat.length > max ? ` +${flat.length - max} more` : ""}`;
}
