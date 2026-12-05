// Zeichenfläche der Graph-Ansicht: Kräfte-Layout (d3-force), Kamera, Zeichnen auf <canvas>, Ziehen/Zoomen.
// Bewusst außerhalb von React (60 Bilder/s ohne Neu-Rendern); GraphView.tsx gibt Modell, Farben und Fokus hinein.
//
// Gestaltung: ruhig und flach. Kurse sind große gefüllte Kreise in Kursfarbe, Wochen kleine Ringe (die aktuelle
// Woche gefüllt), Dateien gefüllte Punkte, Größe nach Seitenzahl. Linien sind Haarlinien; Themenlinien gestrichelt.
// Beschriftungen in Bildschirmgröße, ohne Überlappung (wichtigere zuerst), mit Freistellung in der Grundfarbe.

import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type Simulation } from "d3-force";
import type { ColorBy, GLink, GNode, GraphModel, LabelMode, SizeBy } from "@/lib/graph-data";
import type { CourseColor } from "@/lib/mock-data";
import { DOC_TYPES, type DocType } from "@/lib/doctype";
import { displayName } from "@/lib/names";

export interface Theme {
  bg: string;
  surface: string;
  text: string;
  muted: string;
  line: string;
  focus: string;
  onSolid: string;
  gray: string; // Punkte ohne Farbe (Kursinfo, Video, Daten)
  course: Record<CourseColor, { solid: string; soft: string; ink: string }>;
  font: string;
  dark: boolean;
}

export interface SceneStyle {
  colorBy: ColorBy;
  sizeBy: SizeBy;
  labels: LabelMode;
  glow: boolean;
  reduced: boolean;
  now: number;
}

export interface SceneFocus {
  selected: string | null;
  hover: string | null; // von außen (Zeile in der Liste überfahren)
  hits: Map<string, number> | null; // Suche: Knoten → Stärke 0–1
  timeCut: number | null; // Zeitreise: nur Knoten mit time ≤ timeCut
}

interface Callbacks {
  onHover(n: GNode | null): void;
  onSelect(n: GNode | null): void;
  onOpen(n: GNode): void;
}

type Vis = { a: number; s: number };
type Cam = { x: number; y: number; k: number };

const TYPE_TONE = Object.fromEntries(DOC_TYPES.map((d) => [d.type, d.tone])) as Record<DocType, string>;
const WEEK_STOPS: CourseColor[] = ["teal", "blue", "indigo", "plum"];
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));

// ------------------------------------------------------------------ Farben

function rgb(c: string): [number, number, number] {
  const hex = c.trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (hex) {
    const h = hex[1].length === 3 ? hex[1].replace(/./g, (x) => x + x) : hex[1];
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  const m = c.match(/rgba?\(([^)]+)\)/);
  if (m) {
    const [r, g, b] = m[1].split(/[ ,/]+/).map(Number);
    return [r || 0, g || 0, b || 0];
  }
  return [128, 128, 128];
}

/**
 * Farbe im Ton anheben (heller und etwas kräftiger, nicht pastellig). Im Hellmodus sind die Kursfarben der App
 * absichtlich dunkel (weiße Schrift auf voller Kursfarbe); als Punkte im Graph wirkten sie matt.
 */
export function brighten(c: string, dl = 0.12, ds = 0.1): string {
  const [r, g, b] = rgb(c).map((x) => x / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  let h = 0;
  let s = 0;
  let l = (max + min) / 2;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h /= 6;
  }
  l = Math.min(0.64, l + dl);
  s = s > 0.05 ? Math.min(0.78, s + ds) : s;
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const ch = (t: number) => {
    if (t < 0) t += 1;
    if (t > 1) t -= 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  };
  const hex = (x: number) => Math.round(x * 255).toString(16).padStart(2, "0");
  return s === 0 ? `#${hex(l)}${hex(l)}${hex(l)}` : `#${hex(ch(h + 1 / 3))}${hex(ch(h))}${hex(ch(h - 1 / 3))}`;
}

function mix(a: string, b: string, t: number) {
  const x = rgb(a);
  const y = rgb(b);
  return `rgb(${Math.round(x[0] + (y[0] - x[0]) * t)}, ${Math.round(x[1] + (y[1] - x[1]) * t)}, ${Math.round(x[2] + (y[2] - x[2]) * t)})`;
}

/** Farbe der Wochen-Skala (Woche 1 … 15): türkis → blau → indigo → pflaume. */
export function weekColor(theme: Theme, n: number) {
  const t = clamp((n - 1) / 14, 0, 1) * (WEEK_STOPS.length - 1);
  const i = Math.min(WEEK_STOPS.length - 2, Math.floor(t));
  return mix(theme.course[WEEK_STOPS[i]].solid, theme.course[WEEK_STOPS[i + 1]].solid, t - i);
}

export function typeColor(theme: Theme, type: DocType | undefined) {
  const tone = type ? TYPE_TONE[type] : "gray";
  return tone && tone !== "gray" ? theme.course[tone as CourseColor].solid : (theme.gray ?? theme.muted);
}

// ------------------------------------------------------------------ Größen

export function radius(n: GNode, sizeBy: SizeBy): number {
  if (n.kind === "course") return clamp(11 + 1.5 * Math.sqrt(n.words), 12, 26);
  if (n.kind === "week") return 3.4;
  if (n.kind === "term") return 7;
  if (sizeBy === "equal") return 4.2;
  if (sizeBy === "bytes") return clamp(2.6 + 1.9 * Math.log2(1 + n.bytes / 1024 / 80), 2.6, 15);
  const p = n.pages ?? (n.file?.kind === "pdf" ? 8 : Math.min(12, n.bytes / 1024 / 150 + 1));
  return clamp(2.6 + 1.25 * Math.sqrt(p), 2.6, 15);
}

function seeded(id: string) {
  let h = 2166136261;
  for (let i = 0; i < id.length; i++) h = Math.imul(h ^ id.charCodeAt(i), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    return ((h ^= h >>> 16) >>> 0) / 4294967296;
  };
}

const idOf = (end: string | GNode) => (typeof end === "string" ? end : end.id);

// ------------------------------------------------------------------ Szene

export class GraphScene {
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;
  private cb: Callbacks;
  private model: GraphModel | null = null;
  private sim: Simulation<GNode, GLink> | null = null;
  private theme: Theme | null = null;
  private style: SceneStyle = { colorBy: "type", sizeBy: "pages", labels: "auto", glow: true, reduced: false, now: Date.now() };
  private focus: SceneFocus = { selected: null, hover: null, hits: null, timeCut: null };
  private vis = new Map<string, Vis>();
  private cam: Cam = { x: 0, y: 0, k: 1 };
  private camAnim: { from: Cam; to: Cam; t0: number; dur: number } | null = null;
  private autoFit = true;
  private w = 0;
  private h = 0;
  private dpr = 1;
  private insetRight = 0;
  private insetLeft = 0;
  private frame = 0;
  private hovered: GNode | null = null;
  private pointers = new Map<number, { x: number; y: number }>();
  private drag: { node: GNode | null; sx: number; sy: number; cam: Cam; moved: boolean; pinch?: { d: number; k: number } } | null = null;
  private lastClick: { id: string; t: number } | null = null;
  private widths = new Map<string, number>();
  private glows = new Map<string, HTMLCanvasElement>(); // weicher Schein je Farbe, einmal vorgezeichnet
  private ro: ResizeObserver;
  private destroyed = false;

  constructor(canvas: HTMLCanvasElement, cb: Callbacks) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d")!;
    this.cb = cb;
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(canvas);
    this.resize();
    canvas.addEventListener("pointerdown", this.onDown);
    canvas.addEventListener("pointermove", this.onMove);
    canvas.addEventListener("pointerup", this.onUp);
    canvas.addEventListener("pointercancel", this.onUp);
    canvas.addEventListener("pointerleave", this.onLeave);
    canvas.addEventListener("wheel", this.onWheel, { passive: false });
  }

  destroy() {
    this.destroyed = true;
    this.sim?.stop();
    this.ro.disconnect();
    cancelAnimationFrame(this.frame);
    const c = this.canvas;
    c.removeEventListener("pointerdown", this.onDown);
    c.removeEventListener("pointermove", this.onMove);
    c.removeEventListener("pointerup", this.onUp);
    c.removeEventListener("pointercancel", this.onUp);
    c.removeEventListener("pointerleave", this.onLeave);
    c.removeEventListener("wheel", this.onWheel);
  }

  // -------------------------------------------------------------- Eingaben von außen

  setTheme(theme: Theme) {
    this.theme = theme;
    this.widths.clear();
    this.glows.clear();
    this.request();
  }

  setStyle(style: SceneStyle) {
    const resize = style.sizeBy !== this.style.sizeBy;
    this.style = style;
    if (resize && this.sim) {
      (this.sim.force("collide") as ReturnType<typeof forceCollide<GNode>>).radius((n) => this.collideR(n));
      this.reheat(0.35);
    }
    this.request();
  }

  setFocus(focus: SceneFocus) {
    this.focus = focus;
    this.request();
  }

  /** Platz links/rechts, den Leisten über der Fläche verdecken (Kurs-Filter, Legende, Seitenleiste): für „Fit“ und Zentrieren. */
  setInsets(left: number, right: number) {
    const changed = left !== this.insetLeft || right !== this.insetRight;
    this.insetLeft = left;
    this.insetRight = right;
    if (changed && this.autoFit) this.request();
  }

  /** Neues Modell: Positionen gleicher Knoten bleiben, neue starten bei ihrem Kurs bzw. ihrer Woche.
   *  refit: Kamera folgt dem neuen Layout (andere Kurse gefiltert). */
  setModel(model: GraphModel, refit = false) {
    const old = this.model?.byId;
    this.model = model;
    const hubs = model.nodes.filter((n) => n.kind === "course");
    const R = hubs.length > 1 ? 110 + 40 * hubs.length : 0;
    hubs.forEach((n, i) => {
      const prev = old?.get(n.id);
      if (prev?.x != null) Object.assign(n, { x: prev.x, y: prev.y, vx: prev.vx, vy: prev.vy });
      else {
        const a = (i / hubs.length) * Math.PI * 2 - Math.PI / 2;
        n.x = Math.cos(a) * R;
        n.y = Math.sin(a) * R;
      }
    });
    const parent = new Map<string, string>();
    for (const l of model.links) if (l.kind === "tree") parent.set(idOf(l.target), idOf(l.source));
    let fresh = 0;
    for (const n of model.nodes) {
      if (n.kind === "course") continue;
      const prev = old?.get(n.id);
      if (prev?.x != null) {
        Object.assign(n, { x: prev.x, y: prev.y, vx: prev.vx, vy: prev.vy });
        continue;
      }
      fresh++;
      const rnd = seeded(n.id);
      const p = model.byId.get(parent.get(n.id) ?? "") ?? model.byId.get(parent.get(parent.get(n.id) ?? "") ?? "");
      const spread = n.kind === "week" ? 60 : n.kind === "term" ? 40 : 24;
      n.x = (p?.x ?? 0) + (rnd() - 0.5) * spread;
      n.y = (p?.y ?? 0) + (rnd() - 0.5) * spread;
    }
    for (const id of [...this.vis.keys()]) if (!model.byId.has(id)) this.vis.delete(id);
    if (!old || refit) this.autoFit = true;
    this.startSim(old ? (fresh > model.nodes.length / 3 ? 0.9 : 0.5) : 1);
  }

  fit(animate = true) {
    const to = this.fitCam();
    if (!to) return;
    this.autoFit = false;
    this.moveCam(to, animate && !this.style.reduced ? 480 : 0);
  }

  /** Kamera auf bestimmte Knoten (z. B. Treffer der Suche), links neben der Seitenleiste. */
  fitTo(ids: string[]) {
    const to = this.fitCam(new Set(ids));
    if (!to) return;
    this.autoFit = false;
    this.moveCam({ ...to, k: Math.min(to.k, 1.8) }, this.style.reduced ? 0 : 520);
  }

  zoomBy(f: number) {
    this.autoFit = false;
    const k = clamp(this.cam.k * f, 0.15, 6);
    this.moveCam({ ...this.cam, k }, this.style.reduced ? 0 : 220);
  }

  /** Kamera zu einem Knoten (nur wenn er nicht gut sichtbar ist). */
  centerOn(id: string, force = false) {
    const n = this.model?.byId.get(id);
    if (!n || n.x == null || n.y == null) return;
    const [sx, sy] = this.toScreen(n.x, n.y);
    const visibleW = this.w - this.insetRight;
    const inside = sx > this.insetLeft + 60 && sx < visibleW - 80 && sy > 80 && sy < this.h - 80;
    if (inside && !force && this.cam.k >= 0.8) return;
    this.autoFit = false;
    const k = Math.max(this.cam.k, n.kind === "file" ? 1.4 : 1);
    this.moveCam({ x: n.x + (this.insetRight - this.insetLeft) / 2 / k, y: n.y, k }, this.style.reduced ? 0 : 450);
  }

  resize() {
    const r = this.canvas.getBoundingClientRect();
    this.dpr = window.devicePixelRatio || 1;
    this.w = r.width;
    this.h = r.height;
    this.canvas.width = Math.round(r.width * this.dpr);
    this.canvas.height = Math.round(r.height * this.dpr);
    this.request();
  }

  // -------------------------------------------------------------- Kräfte

  private collideR(n: GNode) {
    if (n.kind === "term") return 14 + n.label.length * 3.6; // Etikett braucht Platz, sonst überdecken sich Begriffe
    return radius(n, this.style.sizeBy) + (n.kind === "course" ? 18 : n.kind === "week" ? 6 : 1.5);
  }

  private startSim(alpha: number) {
    const model = this.model!;
    this.sim?.stop();
    const size = (n: GNode) => radius(n, this.style.sizeBy);
    const linkDist = (l: GLink) => {
      const s = l.source as GNode;
      const t = l.target as GNode;
      if (l.kind === "tree") return s.kind === "course" ? size(s) + 44 : 14 + size(t);
      if (l.kind === "solution") return 18;
      if (l.kind === "term") return 110;
      return l.cross ? 300 : 80;
    };
    const linkStrength = (l: GLink) => {
      if (l.kind === "tree") return (l.source as GNode).kind === "course" ? 0.55 : 0.85;
      if (l.kind === "solution") return 0.35;
      if (l.kind === "term") return 0.05;
      return l.cross ? 0.012 : clamp(l.w * 0.8, 0.04, 0.22);
    };
    const charge = (n: GNode) => (n.kind === "course" ? -420 : n.kind === "term" ? -120 : n.kind === "week" ? -70 : -26 - size(n) * 2);
    const sim = forceSimulation<GNode, GLink>(model.nodes)
      .velocityDecay(0.36)
      .alphaDecay(0.028)
      .force(
        "link",
        forceLink<GNode, GLink>(model.links)
          .id((d) => d.id)
          .distance(linkDist)
          .strength(linkStrength),
      )
      .force("charge", forceManyBody<GNode>().strength(charge).distanceMax(520).theta(0.9))
      .force("collide", forceCollide<GNode>((n) => this.collideR(n)).strength(0.85).iterations(2))
      .force("x", forceX<GNode>(0).strength((n) => (n.kind === "course" ? 0.07 : 0.018)))
      .force("y", forceY<GNode>(0).strength((n) => (n.kind === "course" ? 0.07 : 0.018)))
      .alpha(alpha);
    this.sim = sim;
    if (this.style.reduced) {
      sim.stop();
      sim.tick(Math.ceil(Math.log(0.001) / Math.log(1 - 0.028)));
      if (this.autoFit) this.fit(false);
      this.request();
    } else {
      sim.on("tick", () => this.request());
    }
  }

  private reheat(alpha: number) {
    if (!this.sim) return;
    if (this.style.reduced) {
      this.sim.alpha(alpha);
      this.sim.tick(60);
      this.request();
    } else this.sim.alpha(Math.max(this.sim.alpha(), alpha)).restart();
  }

  // -------------------------------------------------------------- Kamera

  private toScreen(x: number, y: number): [number, number] {
    return [(x - this.cam.x) * this.cam.k + this.w / 2, (y - this.cam.y) * this.cam.k + this.h / 2];
  }

  private toWorld(sx: number, sy: number): [number, number] {
    return [(sx - this.w / 2) / this.cam.k + this.cam.x, (sy - this.h / 2) / this.cam.k + this.cam.y];
  }

  private shown(n: GNode) {
    return this.focus.timeCut == null || n.time <= this.focus.timeCut;
  }

  private fitCam(only?: Set<string>): Cam | null {
    const nodes = this.model?.nodes.filter((n) => n.x != null && this.shown(n) && (!only || only.has(n.id))) ?? [];
    if (!nodes.length || !this.w) return null;
    let x0 = Infinity,
      y0 = Infinity,
      x1 = -Infinity,
      y1 = -Infinity;
    for (const n of nodes) {
      const r = radius(n, this.style.sizeBy) + (n.kind === "course" ? 22 : 8);
      x0 = Math.min(x0, n.x! - r);
      y0 = Math.min(y0, n.y! - r);
      x1 = Math.max(x1, n.x! + r);
      y1 = Math.max(y1, n.y! + r);
    }
    const availW = Math.max(200, this.w - this.insetRight - this.insetLeft - (only ? 360 : 60)); // Platz für Beschriftungen
    const availH = Math.max(200, this.h - 150); // oben Kopf, unten Legende/Zeitleiste
    const k = clamp(Math.min(availW / (x1 - x0), availH / (y1 - y0)), 0.2, 1.6);
    return { x: (x0 + x1) / 2 + (this.insetRight - this.insetLeft) / 2 / k, y: (y0 + y1) / 2 + 12 / k, k };
  }

  private moveCam(to: Cam, dur: number) {
    if (dur <= 0) {
      this.cam = to;
      this.camAnim = null;
    } else this.camAnim = { from: { ...this.cam }, to, t0: performance.now(), dur };
    this.request();
  }

  // -------------------------------------------------------------- Zeiger

  private hit(sx: number, sy: number): GNode | null {
    if (!this.model) return null;
    const [wx, wy] = this.toWorld(sx, sy);
    let best: GNode | null = null;
    let bestD = Infinity;
    for (const n of this.model.nodes) {
      if (n.x == null || (this.vis.get(n.id)?.a ?? 0) < 0.3) continue;
      if (n.kind === "term") {
        const [nx, ny] = this.toScreen(n.x, n.y!);
        const w = this.textWidth(n.label, 500, 11) + 16;
        if (Math.abs(sx - nx) <= w / 2 && Math.abs(sy - ny) <= 11) return n;
        continue;
      }
      const r = Math.max(radius(n, this.style.sizeBy), 1.2 / this.cam.k) + 4 / this.cam.k;
      const d = Math.hypot(n.x - wx, n.y! - wy);
      if (d <= r && d - r < bestD) {
        best = n;
        bestD = d - r;
      }
    }
    return best;
  }

  private pos(e: PointerEvent | WheelEvent) {
    const r = this.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  private onDown = (e: PointerEvent) => {
    const p = this.pos(e);
    this.pointers.set(e.pointerId, p);
    this.canvas.setPointerCapture(e.pointerId);
    if (this.pointers.size === 2) {
      const [a, b] = [...this.pointers.values()];
      this.drag = { node: null, sx: (a.x + b.x) / 2, sy: (a.y + b.y) / 2, cam: { ...this.cam }, moved: true, pinch: { d: Math.hypot(a.x - b.x, a.y - b.y), k: this.cam.k } };
      return;
    }
    const node = this.hit(p.x, p.y);
    this.drag = { node, sx: p.x, sy: p.y, cam: { ...this.cam }, moved: false };
  };

  private onMove = (e: PointerEvent) => {
    const p = this.pos(e);
    if (this.pointers.has(e.pointerId)) this.pointers.set(e.pointerId, p);
    const d = this.drag;
    if (!d) {
      const n = this.hit(p.x, p.y);
      if (n !== this.hovered) {
        this.hovered = n;
        this.canvas.style.cursor = n ? "pointer" : "default";
        this.cb.onHover(n);
        this.request();
      }
      return;
    }
    if (d.pinch && this.pointers.size >= 2) {
      const [a, b] = [...this.pointers.values()];
      const k = clamp(d.pinch.k * (Math.hypot(a.x - b.x, a.y - b.y) / d.pinch.d), 0.15, 6);
      this.zoomAt(d.sx, d.sy, k);
      return;
    }
    if (!d.moved && Math.hypot(p.x - d.sx, p.y - d.sy) < 4) return;
    d.moved = true;
    this.autoFit = false;
    this.camAnim = null;
    if (d.node) {
      const [wx, wy] = this.toWorld(p.x, p.y);
      d.node.fx = wx;
      d.node.fy = wy;
      this.canvas.style.cursor = "grabbing";
      if (this.sim) {
        if (this.style.reduced) {
          this.sim.alpha(0.1).tick(2);
          this.request();
        } else this.sim.alphaTarget(0.25).restart();
      }
    } else {
      this.canvas.style.cursor = "grabbing";
      this.cam = { ...d.cam, x: d.cam.x - (p.x - d.sx) / this.cam.k, y: d.cam.y - (p.y - d.sy) / this.cam.k };
      this.request();
    }
  };

  private onUp = (e: PointerEvent) => {
    this.pointers.delete(e.pointerId);
    const d = this.drag;
    if (!d) return;
    if (d.pinch) {
      if (this.pointers.size === 0) this.drag = null;
      return;
    }
    this.drag = null;
    this.canvas.style.cursor = this.hovered ? "pointer" : "default";
    if (d.node && d.moved) {
      d.node.fx = null;
      d.node.fy = null;
      this.sim?.alphaTarget(0);
      return;
    }
    if (d.moved) return;
    // Klick
    const n = d.node;
    const now = performance.now();
    if (n && this.lastClick?.id === n.id && now - this.lastClick.t < 350) {
      this.lastClick = null;
      this.cb.onOpen(n);
      return;
    }
    this.lastClick = n ? { id: n.id, t: now } : null;
    this.cb.onSelect(n);
  };

  private onLeave = () => {
    if (this.drag) return;
    if (this.hovered) {
      this.hovered = null;
      this.cb.onHover(null);
      this.request();
    }
  };

  /** Trackpad: zwei Finger verschieben, Zusammenziehen (ctrlKey) oder ⌘ + Scrollen zoomt. Mausrad ohne Trackpad zoomt. */
  private onWheel = (e: WheelEvent) => {
    e.preventDefault();
    this.autoFit = false;
    this.camAnim = null;
    const p = this.pos(e);
    const lines = e.deltaMode === 1;
    const mouseWheel = lines || (Math.abs(e.deltaY) >= 50 && e.deltaX === 0 && Number.isInteger(e.deltaY));
    if (e.ctrlKey || e.metaKey || mouseWheel) {
      const dy = lines ? e.deltaY * 16 : e.deltaY;
      this.zoomAt(p.x, p.y, clamp(this.cam.k * Math.exp(-dy * (e.ctrlKey ? 0.012 : 0.0022)), 0.15, 6));
    } else {
      this.cam = { ...this.cam, x: this.cam.x + e.deltaX / this.cam.k, y: this.cam.y + e.deltaY / this.cam.k };
      this.request();
    }
  };

  private zoomAt(sx: number, sy: number, k: number) {
    const [wx, wy] = this.toWorld(sx, sy);
    this.cam = { k, x: wx - (sx - this.w / 2) / k, y: wy - (sy - this.h / 2) / k };
    this.request();
  }

  // -------------------------------------------------------------- Zeichnen

  private request() {
    if (this.destroyed || this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.draw();
    });
  }

  private textWidth(text: string, weight: number, size: number) {
    const key = `${weight}|${size}|${text}`;
    let w = this.widths.get(key);
    if (w == null) {
      this.ctx.font = `${weight} ${size}px ${this.theme?.font ?? "sans-serif"}`;
      w = this.ctx.measureText(text).width;
      this.widths.set(key, w);
    }
    return w;
  }

  /** Runder, weicher Schein in einer Farbe (128 px, Mitte kräftig, Rand durchsichtig). Als Bild gecacht: billig zu zeichnen.
   *  Im Hellen aufgehellt: eine kräftige Farbe auf hellem Grund sähe aus wie ein Schatten, nicht wie Licht. */
  private glowOf(base: string): HTMLCanvasElement {
    const color = this.theme?.dark ? base : mix(base, "#ffffff", 0.5);
    let c = this.glows.get(color);
    if (c) return c;
    c = document.createElement("canvas");
    c.width = c.height = 128;
    const g = c.getContext("2d")!;
    const [r, gr, b] = rgb(color);
    const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    grad.addColorStop(0, `rgba(${r},${gr},${b},0.85)`);
    grad.addColorStop(0.28, `rgba(${r},${gr},${b},0.42)`);
    grad.addColorStop(0.6, `rgba(${r},${gr},${b},0.12)`);
    grad.addColorStop(1, `rgba(${r},${gr},${b},0)`);
    g.fillStyle = grad;
    g.fillRect(0, 0, 128, 128);
    this.glows.set(color, c);
    return c;
  }

  private fill(n: GNode, t: Theme): string {
    const c = t.course[n.color ?? "blue"];
    if (n.kind !== "file") return c.solid;
    switch (this.style.colorBy) {
      case "type":
        return typeColor(t, n.type);
      case "week":
        return n.weekN != null ? weekColor(t, n.weekN) : n.type === "exam" ? t.course.rose.solid : (t.gray ?? t.muted);
      case "age": {
        const days = (this.style.now - n.time) / 86_400_000;
        return mix(c.solid, c.soft, clamp(days / 100, 0, 1) * 0.82);
      }
      default:
        return c.solid;
    }
  }

  /** Knoten, die gerade hervorgehoben sind (überfahren oder ausgewählt, samt Nachbarn). */
  private focusSet(): Set<string> | null {
    const id = this.hovered?.id ?? this.focus.hover ?? this.focus.selected;
    if (!id || !this.model?.byId.has(id)) return null;
    const set = new Set<string>([id]);
    const n = this.model.byId.get(id)!;
    for (const m of this.model.neighbors.get(id) ?? []) {
      set.add(m);
      // Kurs/Woche: auch die Dateien darunter
      if (n.kind === "course" || n.kind === "week") {
        const child = this.model.byId.get(m);
        if (child && n.kind === "course" && child.kind === "week") for (const f of this.model.neighbors.get(m) ?? []) set.add(f);
      }
    }
    return set;
  }

  private draw() {
    const t = this.theme;
    const model = this.model;
    const ctx = this.ctx;
    if (!t || !model || !this.w) return;
    let animating = false;

    // Kamera
    if (this.camAnim) {
      const a = this.camAnim;
      const p = clamp((performance.now() - a.t0) / a.dur, 0, 1);
      const e = 1 - Math.pow(1 - p, 3);
      this.cam = { x: a.from.x + (a.to.x - a.from.x) * e, y: a.from.y + (a.to.y - a.from.y) * e, k: a.from.k + (a.to.k - a.from.k) * e };
      if (p >= 1) this.camAnim = null;
      else animating = true;
    } else if (this.autoFit && this.sim && this.sim.alpha() > 0.02) {
      const to = this.fitCam();
      if (to) {
        const f = this.style.reduced ? 1 : 0.1;
        this.cam = { x: this.cam.x + (to.x - this.cam.x) * f, y: this.cam.y + (to.y - this.cam.y) * f, k: this.cam.k + (to.k - this.cam.k) * f };
      }
    }

    // Sichtbarkeit und Hervorhebung (weich überblendet)
    const focus = this.focusSet();
    const hits = this.focus.hits;
    const step = this.style.reduced ? 1 : 0.2;
    for (const n of model.nodes) {
      let a = 1;
      if (!this.shown(n)) a = 0;
      else if (focus) a = focus.has(n.id) ? 1 : 0.13;
      else if (hits) a = hits.has(n.id) ? 1 : n.kind === "course" ? 0.55 : n.kind === "term" ? 0.3 : 0.11;
      const s = this.shown(n) ? 1 : 0;
      let v = this.vis.get(n.id);
      if (!v) {
        v = { a: this.style.reduced ? a : 0, s: this.style.reduced ? s : 0 };
        this.vis.set(n.id, v);
      }
      v.a += (a - v.a) * step;
      v.s += (s - v.s) * (this.style.reduced ? 1 : 0.16);
      if (Math.abs(a - v.a) < 0.004) v.a = a;
      if (Math.abs(s - v.s) < 0.004) v.s = s;
      if (v.a !== a || v.s !== s) animating = true;
    }
    const alpha = (n: GNode) => this.vis.get(n.id)?.a ?? 0;
    const scale = (n: GNode) => this.vis.get(n.id)?.s ?? 0;

    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, this.w, this.h);
    const k = this.cam.k;
    ctx.setTransform(this.dpr * k, 0, 0, this.dpr * k, this.dpr * (this.w / 2 - this.cam.x * k), this.dpr * (this.h / 2 - this.cam.y * k));

    // Linien
    const focusId = this.hovered?.id ?? this.focus.hover ?? this.focus.selected;
    for (const l of model.links) {
      const s = l.source as GNode;
      const e = l.target as GNode;
      if (s.x == null || e.x == null) continue;
      const lit = focusId != null && (s.id === focusId || e.id === focusId);
      let a = Math.min(alpha(s), alpha(e)) * Math.min(scale(s), scale(e));
      if (a < 0.01) continue;
      let color = t.muted;
      let width = 1;
      let dash: number[] = [];
      if (l.kind === "tree") a *= lit ? 0.6 : 0.26;
      else if (l.kind === "solution") {
        color = t.course[s.color ?? "blue"].solid;
        a *= lit ? 0.9 : 0.55;
        width = 1.3;
      } else if (l.kind === "topic") {
        color = l.cross ? t.text : t.muted;
        a *= lit ? 0.75 : l.cross ? 0.3 : 0.24 + l.w * 0.4;
        dash = l.cross ? [5, 4] : [3, 3];
      } else {
        a *= lit ? 0.7 : 0.22;
        dash = [2, 3];
      }
      if (lit && this.style.glow) {
        ctx.globalAlpha = a * 0.18;
        const glowLine = l.kind === "solution" || l.kind === "tree" ? t.course[s.color ?? "blue"].solid : color;
        ctx.strokeStyle = t.dark ? glowLine : mix(glowLine, "#ffffff", 0.5);
        ctx.lineWidth = 5 / k;
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(s.x, s.y!);
        ctx.lineTo(e.x, e.y!);
        ctx.stroke();
      }
      ctx.globalAlpha = a;
      ctx.strokeStyle = color;
      ctx.lineWidth = (lit ? width + 0.4 : width) / k;
      ctx.setLineDash(dash.map((d) => d / k));
      ctx.beginPath();
      ctx.moveTo(s.x, s.y!);
      ctx.lineTo(e.x, e.y!);
      ctx.stroke();
    }
    ctx.setLineDash([]);

    // Schein: im Dunkeln addiert (Gruppen leuchten stärker), im Hellen ein zarter farbiger Hof.
    // Stärker bei Kursen, Hervorgehobenem und Treffern; Punkte, die gerade erscheinen, blitzen kurz auf.
    if (this.style.glow) {
      ctx.globalCompositeOperation = t.dark ? "lighter" : "source-over";
      const base = t.dark ? 1 : 0.85;
      for (const n of model.nodes) {
        if (n.x == null || n.kind === "term") continue;
        const a = alpha(n);
        const sc = scale(n);
        if (a < 0.05 || sc < 0.01) continue;
        if (n.kind === "week" && !n.current) continue;
        const r = Math.max(radius(n, this.style.sizeBy), 1.3 / k) * sc;
        const lit = focus?.has(n.id) && focus.size < 60;
        const flash = this.style.reduced ? 0 : (1 - sc) * 1.6; // erscheint gerade
        let strength = n.kind === "course" ? 0.6 : n.kind === "week" ? 0.38 : n.isNew ? 0.4 : 0.3;
        if (lit) strength *= 1.9;
        if (this.hovered?.id === n.id || this.focus.selected === n.id || this.focus.hover === n.id) strength = Math.max(strength, 0.75);
        const size = r * (n.kind === "course" ? 2.9 : 3.5) + 2 / k;
        ctx.globalAlpha = Math.min(1, (strength + flash) * base * a);
        ctx.drawImage(this.glowOf(this.fill(n, t)), n.x - size, n.y! - size, size * 2, size * 2);
      }
      if (hits) {
        for (const [id, heat] of hits) {
          const n = model.byId.get(id);
          if (!n || n.x == null || n.kind === "term") continue;
          const r = Math.max(radius(n, this.style.sizeBy), 1.3 / k);
          const size = r * (3.4 + heat * 1.8) + 4 / k;
          ctx.globalAlpha = Math.min(1, (0.35 + heat * 0.45) * base * alpha(n) * scale(n));
          ctx.drawImage(this.glowOf(t.focus), n.x - size, n.y! - size, size * 2, size * 2);
        }
      }
      ctx.globalCompositeOperation = "source-over";
    }

    // Knoten: Dateien, Wochen, Kurse (Begriffe als Etiketten in Bildschirmgröße weiter unten)
    const order: GNode["kind"][] = ["file", "week", "course"];
    for (const kind of order) {
      for (const n of model.nodes) {
        if (n.kind !== kind || n.x == null) continue;
        const a = alpha(n);
        const sc = scale(n);
        if (a < 0.01 || sc < 0.01) continue;
        const hover = this.hovered?.id === n.id || this.focus.hover === n.id;
        const r = Math.max(radius(n, this.style.sizeBy), 1.3 / k) * sc * (hover ? 1.15 : 1);
        const fill = this.fill(n, t);
        ctx.globalAlpha = a;
        if (n.kind === "week") {
          ctx.beginPath();
          ctx.arc(n.x, n.y!, r, 0, Math.PI * 2);
          ctx.fillStyle = n.current ? fill : t.bg;
          ctx.fill();
          ctx.lineWidth = 1.5 / k;
          ctx.strokeStyle = fill;
          ctx.stroke();
          continue;
        }
        ctx.beginPath();
        ctx.arc(n.x, n.y!, r, 0, Math.PI * 2);
        ctx.fillStyle = fill;
        ctx.fill();
        // Neue Datei: feiner Ring mit Abstand
        if (n.kind === "file" && n.isNew) {
          ctx.beginPath();
          ctx.arc(n.x, n.y!, r + 2.6 / Math.max(k, 0.6), 0, Math.PI * 2);
          ctx.lineWidth = 1.2 / k;
          ctx.strokeStyle = fill;
          ctx.globalAlpha = a * 0.6;
          ctx.stroke();
        }
      }
    }

    // Treffer der Suche und Auswahl: scharfe Ringe (kein Leuchten)
    if (hits) {
      ctx.strokeStyle = t.focus;
      for (const [id, heat] of hits) {
        const n = model.byId.get(id);
        if (!n || n.x == null || n.kind === "term") continue;
        const a = alpha(n) * scale(n);
        if (a < 0.05) continue;
        const r = Math.max(radius(n, this.style.sizeBy), 1.3 / k);
        ctx.globalAlpha = a;
        ctx.lineWidth = (1.2 + heat * 1.4) / k;
        ctx.beginPath();
        ctx.arc(n.x, n.y!, r + (3 + heat * 3) / k, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
    const sel = this.focus.selected ? model.byId.get(this.focus.selected) : null;
    if (sel && sel.x != null && sel.kind !== "term") {
      const r = Math.max(radius(sel, this.style.sizeBy), 1.3 / k);
      ctx.globalAlpha = alpha(sel);
      ctx.strokeStyle = t.text;
      ctx.lineWidth = 2 / k;
      ctx.beginPath();
      ctx.arc(sel.x, sel.y!, r + 3.5 / k, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Bildschirm-Ebene: Begriffe und Beschriftungen
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.globalAlpha = 1;
    this.drawLabels(focus, alpha, scale);

    ctx.globalAlpha = 1;
    if (animating || this.drag?.node) this.request();
  }

  private drawLabels(focus: Set<string> | null, alpha: (n: GNode) => number, scale: (n: GNode) => number) {
    const t = this.theme!;
    const model = this.model!;
    const ctx = this.ctx;
    const k = this.cam.k;
    const hits = this.focus.hits;
    const placed: [number, number, number, number][] = [];
    // Punkte zählen als belegt (etwas kleiner, damit Beschriftungen dicht daneben stehen dürfen)
    const dots: [number, number, number, number, string][] = [];
    for (const n of model.nodes) {
      if (n.x == null || n.kind === "term" || alpha(n) * scale(n) < 0.25) continue;
      const r = Math.max(radius(n, this.style.sizeBy), 1.3 / k) * k * 0.85;
      if (r < 3) continue;
      const [sx, sy] = this.toScreen(n.x, n.y!);
      dots.push([sx - r, sy - r, sx + r, sy + r, n.id]);
    }
    let self = "";
    const free = (x: number, y: number, w: number, h: number, overDots = false) => {
      for (const [a, b, c, d] of placed) if (x < c && x + w > a && y < d && y + h > b) return false;
      if (overDots) return true;
      for (const [a, b, c, d, id] of dots) if (id !== self && x < c && x + w > a && y < d && y + h > b) return false;
      return true;
    };
    const ranked = hits ? [...hits.entries()].sort((a, b) => b[1] - a[1]).map(([id]) => id) : [];
    const topHits = hits ? new Set(ranked.slice(0, 12)) : null;
    const bestHits = new Set(ranked.slice(0, 3)); // immer beschriften, auch wenn es eng wird

    // Kleiner Graph (ein Kurs): Namen schon bei normalem Zoom
    const small = model.nodes.filter((n) => n.kind === "file" && alpha(n) > 0.25).length <= 40;
    type Cand = { n: GNode; pri: number };
    const cands: Cand[] = [];
    for (const n of model.nodes) {
      if (n.x == null) continue;
      const a = alpha(n) * scale(n);
      if (a < 0.25) continue;
      const lit = this.hovered?.id === n.id || this.focus.hover === n.id || this.focus.selected === n.id;
      const inFocus = focus?.has(n.id) ?? false;
      const hit = topHits?.has(n.id) ?? false;
      let pri = -1;
      if (lit) pri = 100;
      else if (n.kind === "course") pri = 90;
      else if (n.kind === "term") pri = 80;
      else if (hit) pri = 70 + (hits!.get(n.id) ?? 0);
      else if (n.kind === "week") {
        const show = this.style.labels === "all" || (this.style.labels === "auto" && k >= 1.05) || (inFocus && focus!.size < 40);
        if (show) pri = 40;
      } else if (n.kind === "file") {
        const r = radius(n, this.style.sizeBy);
        const show =
          this.style.labels === "all"
            ? k >= 0.55
            : this.style.labels === "auto"
              ? k >= 2.1 || (k >= 1.5 && r >= 8) || (small && k >= 0.8) || (inFocus && focus!.size < 40)
              : false;
        if (show) pri = 20 + r + (inFocus ? 15 : 0);
      }
      if (pri >= 0) cands.push({ n, pri });
    }
    cands.sort((a, b) => b.pri - a.pri);

    for (const { n } of cands) {
      self = n.id;
      const [sx, sy] = this.toScreen(n.x!, n.y!);
      const a = alpha(n) * scale(n);
      const lit = this.hovered?.id === n.id || this.focus.hover === n.id || this.focus.selected === n.id || (focus?.has(n.id) ?? false);

      if (n.kind === "term") {
        const w = this.textWidth(n.label, 500, 11) + 16;
        const x = sx - w / 2;
        const y = sy - 10;
        // Begriffe sind selbst Knoten: sie dürfen über Punkten liegen, nur nicht über anderen Beschriftungen
        if (!free(x, y, w, 20, true) && !lit) continue;
        placed.push([x, y, x + w, y + 20]);
        ctx.globalAlpha = a;
        ctx.beginPath();
        ctx.roundRect(x, y, w, 20, 10);
        ctx.fillStyle = t.surface;
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = lit ? t.text : t.line;
        ctx.stroke();
        ctx.font = `500 11px ${t.font}`;
        ctx.fillStyle = lit ? t.text : t.muted;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(n.label, sx, sy + 0.5);
        continue;
      }

      const r = Math.max(radius(n, this.style.sizeBy), 1.3 / k) * k;
      let text = n.label;
      let weight = 500;
      let size = 11.5;
      let color = t.text;
      if (n.kind === "course") {
        weight = 650;
        size = 12.5;
      } else if (n.kind === "week") {
        text = n.sub && (k >= 1.7 || (small && k >= 1) || lit) ? `${n.label} · ${n.sub}` : n.label;
        size = 11;
        color = t.muted;
      } else {
        text = displayName(n.label);
      }
      if (text.length > 38) text = `${text.slice(0, 36).trimEnd()}…`;
      const w = this.textWidth(text, weight, size);
      const h = size + 4;
      let x: number;
      let y: number;
      const ringed = this.focus.selected === n.id || (hits?.has(n.id) ?? false);
      const gap = r + (ringed ? 9 : 5);
      const right = this.w - this.insetRight - 8;
      if (n.kind === "course") {
        x = sx - w / 2;
        y = sy + r + 5;
      } else {
        x = sx + gap;
        y = sy - h / 2;
        if (x + w > right) x = sx - gap - w; // am rechten Rand (oder vor der Seitenleiste): links vom Punkt
      }
      if (sx > right + 4 && !lit) continue; // liegt unter der Seitenleiste
      // Kursnamen, Ausgewähltes und die besten Treffer stehen immer
      if (!free(x - 2, y, w + 4, h) && !((lit || bestHits.has(n.id) || n.kind === "course") && n.kind !== "week")) continue;
      placed.push([x - 2, y, x + w + 2, y + h]);
      ctx.globalAlpha = Math.min(1, a * (n.kind === "file" && !lit ? 0.92 : 1));
      ctx.font = `${weight} ${size}px ${t.font}`;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.lineJoin = "round";
      ctx.lineWidth = 3.5;
      ctx.strokeStyle = t.bg;
      ctx.strokeText(text, x, y + h / 2);
      ctx.fillStyle = color;
      ctx.fillText(text, x, y + h / 2);
    }
  }
}
