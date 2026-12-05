"use client";

// Karte rund um die Uni mit eigenen, mitgelieferten Kartendaten: ein Ausschnitt aus OpenStreetMap (Protomaps-Basiskarte,
// ODbL) liegt als eine Datei in public/maps/ und wird mit MapLibre gezeichnet. Kein Kachelserver, kein Schlüssel, keine
// Kosten, kein Abruf bei Dritten, läuft auch ohne Internet. (tile.openstreetmap.org ist für verteilte Apps nicht erlaubt,
// die kommerziellen Anbieter kosten Geld.) Neuer Ausschnitt / neue Uni: scripts/map-extract.sh.
// Pins und Uni-Punkt zeichnen wir selbst über der Karte; ohne Karte (kein WebGL, Datei fehlt) stehen sie trotzdem richtig.

import { useEffect, useRef, useState } from "react";
import { Minus, Plus } from "lucide-react";
import type { Map as MapLibreMap, StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { UNI, type Place } from "@/lib/places";

/** Mitgelieferte Ausschnitte je Uni. bounds = [West, Süd, Ost, Nord], wie beim Ausschneiden (scripts/map-extract.sh). */
const MAPS: Record<string, { file: string; bounds: [number, number, number, number] }> = {
  koeln: { file: "koeln.pmtiles", bounds: [6.8585, 50.8883, 6.9985, 50.9683] },
};

// Zoom wie bei klassischen Kacheln (256 px): Karten-Zoom 15 = MapLibre-Zoom 14 (MapLibre rechnet mit 512 px)
const MIN_ZOOM = 11.5;
const MAX_ZOOM = 17.5;

// ------------------------------------------------------------------ Laden (einmal je Fenster)

type Libs = {
  maplibre: typeof import("maplibre-gl");
  basemaps: typeof import("@protomaps/basemaps");
};
let libs: Promise<Libs> | null = null;

/** MapLibre, PMTiles und die Basiskarte erst laden, wenn die Karte gebraucht wird (über 1 MB JavaScript). */
function loadLibs(file: string): Promise<Libs> {
  libs ??= (async () => {
    const [maplibre, pm, basemaps] = await Promise.all([import("maplibre-gl"), import("pmtiles"), import("@protomaps/basemaps")]);
    // Die ganze Datei einmal lesen (wenige MB, lokal) und aus dem Speicher bedienen: so braucht es keine Range-Anfragen,
    // die weder der Server der Mac-App noch das iPad (capacitor://) zuverlässig beantworten.
    const blob = await fetch(`/maps/${file}`).then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))));
    // Der Worker liegt neben MapLibre im Paket; Turbopack legt ihn über new URL(…, import.meta.url) mit ins Build
    maplibre.setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).href);
    const protocol = new pm.Protocol();
    protocol.add(new pm.PMTiles(new pm.FileSource(new File([blob], file))));
    maplibre.addProtocol("pmtiles", protocol.tile);
    return { maplibre, basemaps };
  })();
  libs.catch(() => {
    libs = null; // beim nächsten Öffnen neu versuchen
  });
  return libs;
}

// ------------------------------------------------------------------ Aussehen

function isDark(): boolean {
  const t = document.documentElement.getAttribute("data-theme");
  if (t === "dark") return true;
  if (t === "light") return false;
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

/** Schlicht grau wie der Rest der App (Flächen aus den App-Farben, Straßen hell bzw. dunkel). */
function styleFor(basemaps: Libs["basemaps"], file: string, dark: boolean): StyleSpecification {
  const base = basemaps.namedFlavor(dark ? "black" : "grayscale");
  const flavor = dark
    ? { ...base, background: "#191d22", earth: "#1b1f24", park_a: "#1e2427", park_b: "#1e2427", wood_a: "#1e2427", wood_b: "#1e2427", scrub_a: "#1e2427", scrub_b: "#1e2427", water: "#12161a", buildings: "#23282e", other: "#2a3037", minor_a: "#2a3037", minor_service: "#262b31", major: "#323941", highway: "#3a424b", railway: "#2f353c", roads_label_minor: "#6b737c", roads_label_major: "#78818b", subplace_label: "#6b737c" }
    : { ...base, background: "#e9ecf0", earth: "#eceef1", park_a: "#e2e7e4", park_b: "#e2e7e4", wood_a: "#e2e7e4", wood_b: "#e2e7e4", scrub_a: "#e2e7e4", scrub_b: "#e2e7e4", water: "#cdd4dc", buildings: "#dfe2e6", other: "#ffffff", minor_a: "#ffffff", minor_service: "#fafbfc", major: "#ffffff", highway: "#ffffff", railway: "#c9ced4", roads_label_minor: "#8b929b", roads_label_major: "#7d848d", subplace_label: "#7d848d" };
  // Pfeile, Autobahnschilder und Ortspunkte bräuchten ein Symbolbild; die Pins der App reichen
  const layers = basemaps
    .layers("protomaps", flavor, { lang: "de" })
    .filter((l) => l.id !== "roads_oneway" && l.id !== "roads_shields")
    .map((l) => (l.type === "symbol" && l.layout && "icon-image" in l.layout ? { ...l, layout: { ...l.layout, "icon-image": "" } } : l));
  return {
    version: 8,
    glyphs: `${window.location.origin}/maps/fonts/{fontstack}/{range}.pbf`,
    sources: { protomaps: { type: "vector", url: `pmtiles://${file}` } },
    layers,
  } as StyleSpecification;
}

// ------------------------------------------------------------------ Rechnen ohne Karte (Ersatz)

/** Lage → Pixel bei diesem Zoom (Web-Mercator, 256-px-Kacheln), falls MapLibre nicht läuft. */
function world(lat: number, lon: number, z: number) {
  const n = 256 * 2 ** z;
  const s = Math.sin((lat * Math.PI) / 180);
  return { x: ((lon + 180) / 360) * n, y: (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n };
}

export function PlacesMap({
  places,
  selected,
  onSelect,
  height,
  zoom: startZoom = 14,
  controls = false,
}: {
  places: Place[];
  selected: string | null;
  onSelect: (id: string) => void;
  height: number;
  zoom?: number;
  controls?: boolean;
}) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvasBox = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MapLibreMap | null>(null); // erst gesetzt, wenn die Karte geladen ist
  const [w, setW] = useState(300);
  const [, setFrame] = useState(0); // neu zeichnen, wenn die Karte sich bewegt
  const [dragging, setDragging] = useState(false);
  const spec = MAPS[UNI.id];

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(120, Math.round(el.clientWidth))));
    ro.observe(el);
    setW(Math.max(120, Math.round(el.clientWidth)));
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!spec || !canvasBox.current) return;
    let map: MapLibreMap | null = null;
    let stop = false;
    let unwatch = () => {};
    void loadLibs(spec.file)
      .then(({ maplibre, basemaps }) => {
        if (stop || !canvasBox.current) return;
        let dark = isDark();
        const [w0, s0, e0, n0] = spec.bounds;
        map = new maplibre.Map({
          container: canvasBox.current,
          style: styleFor(basemaps, spec.file, dark),
          center: [UNI.lon, UNI.lat],
          zoom: startZoom - 1,
          minZoom: MIN_ZOOM,
          maxZoom: MAX_ZOOM,
          maxBounds: [
            [w0, s0],
            [e0, n0],
          ],
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
          renderWorldCopies: false,
          fadeDuration: 0,
        });
        map.touchZoomRotate.disableRotation();
        map.keyboard.disableRotation();
        const redraw = () => setFrame((f) => (f + 1) % 1_000_000);
        map.on("move", redraw);
        map.on("resize", redraw);
        map.on("dragstart", () => setDragging(true));
        map.on("dragend", () => setDragging(false));
        map.once("load", () => setMap(map));
        // Hell/Dunkel folgt der App (Wahl im Menü oder dem Mac)
        const restyle = () => {
          const d = isDark();
          if (d === dark || !map) return;
          dark = d;
          map.setStyle(styleFor(basemaps, spec.file, d));
        };
        const mo = new MutationObserver(restyle);
        mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
        const mq = window.matchMedia("(prefers-color-scheme: dark)");
        mq.addEventListener("change", restyle);
        unwatch = () => {
          mo.disconnect();
          mq.removeEventListener("change", restyle);
        };
      })
      .catch(() => {
        // Kein WebGL oder Kartendatei fehlt: grauer Grund, Pins nach der Ersatzrechnung
      });
    return () => {
      stop = true;
      unwatch();
      map?.remove();
      setMap(null);
    };
  }, [spec, startZoom]);

  // Scrollen mit zwei Fingern scrollt die Seite, Zusammenziehen (ctrlKey) zoomt die Karte
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey) e.stopPropagation();
    };
    el.addEventListener("wheel", onWheel, { capture: true });
    return () => el.removeEventListener("wheel", onWheel, { capture: true });
  }, []);

  const center = world(UNI.lat, UNI.lon, startZoom);
  const at = (lat: number, lon: number): readonly [number, number] => {
    if (map) {
      const p = map.project([lon, lat]);
      return [p.x, p.y] as const;
    }
    const p = world(lat, lon, startZoom);
    return [p.x - center.x + w / 2, p.y - center.y + height / 2] as const;
  };
  const [ux, uy] = at(UNI.lat, UNI.lon);

  return (
    <div
      ref={wrap}
      className={`no-drag relative touch-none select-none overflow-hidden rounded-[12px] bg-sunken shadow-[inset_0_0_0_1px_var(--line)] ${dragging ? "cursor-grabbing" : "cursor-grab"}`}
      style={{ height }}
    >
      {/* Lage per style: MapLibre setzt am Container .maplibregl-map { position: relative }, das schlägt die Klasse */}
      <div ref={canvasBox} aria-hidden style={{ position: "absolute", inset: 0 }} />

      <span
        aria-hidden
        className="pointer-events-none absolute z-[1] size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] border-[var(--accent)] bg-white shadow-[0_0_0_6px_rgba(22,32,42,0.15)]"
        style={{ left: ux, top: uy }}
        title={UNI.name}
      />
      {places.slice(0, 60).map((p, i) => {
        const [x, y] = at(p.lat, p.lon);
        if (x < -20 || y < -20 || x > w + 20 || y > height + 20) return null;
        const on = selected === p.id;
        return (
          <button
            key={p.id}
            onClick={() => onSelect(p.id)}
            title={p.name}
            aria-label={p.name}
            className={`absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-accent text-[10px] font-bold text-on-accent shadow-[0_1px_4px_rgba(0,0,0,0.35)] transition-transform hover:scale-110 ${on ? "z-[3] size-[30px] shadow-[0_0_0_4px_rgba(22,32,42,0.28)]" : "z-[2] size-[22px]"}`}
            style={{ left: x, top: y }}
          >
            {i + 1}
          </button>
        );
      })}

      {controls && (
        <div className="absolute right-2 top-2 z-[4] flex flex-col overflow-hidden rounded-[9px] bg-surface shadow-[0_1px_6px_rgba(0,0,0,0.25)]">
          <button aria-label="Zoom in" disabled={!map} onClick={() => map?.zoomIn()} className="press flex size-8 items-center justify-center hover:bg-hover disabled:opacity-40">
            <Plus size={16} aria-hidden />
          </button>
          <span aria-hidden className="h-px bg-line-soft" />
          <button aria-label="Zoom out" disabled={!map} onClick={() => map?.zoomOut()} className="press flex size-8 items-center justify-center hover:bg-hover disabled:opacity-40">
            <Minus size={16} aria-hidden />
          </button>
        </div>
      )}
      <span className="pointer-events-none absolute bottom-0 right-0 z-[4] rounded-tl-md bg-white/80 px-1.5 py-px text-[10px] text-[#444]">© OpenStreetMap contributors</span>
    </div>
  );
}
