#!/usr/bin/env node
// Erzeugt die Kollations-Tabellen für services/ilias-sync/studi_sync/appapi/jscompat.py aus Intl.Collator (ICU),
// damit Python wie String.prototype.localeCompare sortiert. Nur nötig, wenn Node/ICU anders sortiert als bisher
// (dann meldet mobile/parity/run.sh „rein/collation“). Ausgabe: Python-Quelltext zum Einsetzen in jscompat.py
// (_PUNCT_GROUPS_HEX, _IGNORABLE, _MARK_ORDER).
//   node mobile/parity/gen_collation.js

const base = new Intl.Collator("en", { sensitivity: "base" });
const accent = new Intl.Collator("en", { sensitivity: "accent" });
const full = new Intl.Collator("en");

const ranges = [
  [0x09, 0x0d], [0x20, 0x2f], [0x3a, 0x40], [0x5b, 0x60], [0x7b, 0x7e], [0x85, 0x85], [0xa0, 0xbf], [0xd7, 0xd7], [0xf7, 0xf7],
  [0x2000, 0x205e], [0x20a0, 0x20c0], [0x2190, 0x2199], [0x2212, 0x2212], [0x3000, 0x3000],
];
const chars = [];
for (const [a, b] of ranges) for (let c = a; c <= b; c++) chars.push(String.fromCharCode(c));

const hex = (c) => c.charCodeAt(0).toString(16).padStart(4, "0");
const ignorable = chars.filter((c) => full.compare(`a${c}b`, "ab") === 0);
// Nur Zeichen vor den Ziffern (Leerraum, Satzzeichen, Symbole); Ziffern und Buchstaben rechnet jscompat selbst
const rest = chars
  .filter((c) => !ignorable.includes(c) && base.compare(c, "0") < 0)
  .sort((a, b) => base.compare(a, b) || full.compare(a, b));
const groups = [];
for (const c of rest) {
  const g = groups[groups.length - 1];
  if (g && base.compare(g[0], c) === 0) g.push(c);
  else groups.push([c]);
}
const marks = [];
for (let c = 0x300; c <= 0x36f; c++) marks.push(String.fromCharCode(c));
const ordered = marks.filter((m) => accent.compare(`a${m}`, "a") !== 0).sort((x, y) => accent.compare(`a${x}`, `a${y}`));

const wrap = (items, sep) => {
  const lines = [];
  let cur = "";
  for (const it of items) {
    if (cur.length + it.length + sep.length > 110) {
      lines.push(`    "${cur}"`);
      cur = "";
    }
    cur += it + sep;
  }
  if (cur) lines.push(`    "${cur}"`);
  return lines.join("\n");
};

console.log("_PUNCT_GROUPS_HEX = (");
console.log(wrap(groups.map((g) => g.map(hex).join(" ")), "|"));
console.log(")");
console.log(`_IGNORABLE = frozenset(_hex_chars("${[...ignorable.map(hex), "034f", "feff", "2060", "2061", "2062", "2063", "2064"].join(" ")}"))`);
console.log("_MARK_ORDER = _hex_chars(");
console.log(wrap(ordered.map(hex), " "));
console.log(")");
