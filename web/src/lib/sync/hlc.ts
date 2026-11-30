// Hybrid Logical Clock (docs/sync.md): "<ms, 13 Ziffern>-<Zähler, 4 hex>-<Geräte-Id, 12 Zeichen>".
// Vergleich als Text (gleiche Reihenfolge wie Collation „C“ in Postgres), weil alle Teile feste Länge haben.

const RE = /^(\d{13})-([0-9a-f]{4})-([a-z0-9]{12})$/;

export function formatHlc(ms: number, counter: number, device: string): string {
  return `${String(ms).padStart(13, "0")}-${counter.toString(16).padStart(4, "0")}-${device}`;
}

export function parseHlc(hlc: string): { ms: number; counter: number; device: string } | null {
  const m = RE.exec(hlc);
  return m ? { ms: Number(m[1]), counter: parseInt(m[2], 16), device: m[3] } : null;
}

/** HLC der ersten Übernahme: verliert gegen alles, was schon auf dem Server liegt. */
export function zeroHlc(device: string): string {
  return formatHlc(0, 0, device);
}

/** Neue zufällige Geräte-Id: 12 Zeichen [a-z0-9]. */
export function newDeviceId(): string {
  const abc = "abcdefghijklmnopqrstuvwxyz0123456789";
  const bytes = new Uint8Array(12);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => abc[b % abc.length]).join("");
}

export class Clock {
  device: string;
  private ms = 0;
  private counter = 0;

  constructor(device: string, last?: string | null) {
    this.device = device;
    if (last) this.observe(last);
  }

  /** Stempel für eine lokale Änderung: ms = max(jetzt, letzte.ms), gleiche ms → Zähler + 1. */
  next(now: number): string {
    if (now > this.ms) {
      this.ms = now;
      this.counter = 0;
    } else if (this.counter >= 0xffff) {
      this.ms += 1; // Zähler voll (65 535 Stempel in einer ms): Zeit vorrücken statt überlaufen
      this.counter = 0;
    } else {
      this.counter += 1;
    }
    return formatHlc(this.ms, this.counter, this.device);
  }

  /** Empfangene HLC: letzte = max(letzte, empfangene), nur ms + Zähler. */
  observe(hlc: string) {
    const p = parseHlc(hlc);
    if (!p) return;
    if (p.ms > this.ms || (p.ms === this.ms && p.counter > this.counter)) {
      this.ms = p.ms;
      this.counter = p.counter;
    }
  }

  /** Nach „clock_skew“: Uhr auf max(jetzt, zuletzt vom Server gesehen) zurücksetzen, damit falsche Zeiten nicht hängen bleiben. */
  reset(now: number, seen: string | null) {
    this.ms = 0;
    this.counter = 0;
    if (seen) this.observe(seen);
    if (now > this.ms) {
      this.ms = now;
      this.counter = 0;
    }
  }

  get last(): string {
    return formatHlc(this.ms, this.counter, this.device);
  }
}
