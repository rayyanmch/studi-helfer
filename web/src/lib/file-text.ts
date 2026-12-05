// Volltext aller PDFs, geteilt von der Suche (⌘F) und der Graph-Ansicht, ohne KI. Den Index baut der Python-Helfer
// (textindex.py; auf dem Mac kurz nach dem Start und nach jedem Abruf, siehe desktop/lib/graph.js). Hier wird er
// einmal geladen (ca. 2 MB) und bleibt im Speicher, bis sich etwas ändert. Im Browser: Beispieldaten.

import { useEffect, useMemo, useSyncExternalStore } from "react";
import type { Course } from "./mock-data";
import { getDesktop, type GraphBackendApi } from "./desktop";
import { isIos } from "./platform";
import { TextIndex } from "./graph-text";
import { demoTextFiles } from "./graph-data";

export type TextProgress = { done: number; total: number } | null;

export interface FileText {
  /** null = noch nicht geladen (oder es gibt noch keinen Index) */
  index: TextIndex | null;
  /** Index wird gerade erstmals gebaut */
  progress: TextProgress;
  error: string | null;
}

let state: FileText = { index: null, progress: null, error: null };
const listeners = new Set<() => void>();
const emit = (change: Partial<FileText>) => {
  state = { ...state, ...change };
  for (const l of listeners) l();
};
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
const snapshot = () => state;

let wanted = false; // jemand hat gesucht: nach Änderungen neu laden
let wired = false;
let loading = false;
let stale = false; // während des Ladens geändert: danach noch einmal
let checked = false; // iPad: einmal je Start nach neuen PDFs sehen (der Mac macht das nach jedem Abruf selbst)

function wire(api: GraphBackendApi) {
  if (wired) return;
  wired = true;
  api.onProgress((p) => emit({ progress: p }));
  api.onChanged(() => {
    if (wanted) load(api);
  });
}

function load(api: GraphBackendApi) {
  if (loading) {
    stale = true;
    return;
  }
  loading = true;
  void (async () => {
    try {
      let res = await api.index();
      if (res.built == null) {
        // Noch nie gelesen (frisch eingerichtet oder auf dem iPad): jetzt bauen, sonst auf den laufenden Bau warten
        if (!(await api.progress())) {
          emit({ progress: { done: 0, total: 0 } });
          const built = await api.build();
          if (!built.ok && built.code !== "busy") {
            emit({ progress: null, error: built.message });
            return;
          }
        }
        res = await api.index();
        if (res.built == null) return; // baut noch: onChanged lädt nach
      }
      emit({ index: new TextIndex(res.files), error: null });
      if (isIos() && !checked) {
        checked = true;
        void api.build(); // neue PDFs seit dem letzten Mal; liest es etwas, kommt onChanged
      }
    } catch {
      emit({ error: "Could not search inside your files." });
    } finally {
      loading = false;
      if (stale) {
        stale = false;
        load(api);
      }
    }
  })();
}

/** Volltext laden, sobald `enabled` (jemand sucht). Bleibt danach für die ganze Sitzung aktuell. */
export function useFileText(enabled: boolean, courses: Course[]): FileText {
  const api = typeof window === "undefined" ? null : (getDesktop()?.graph ?? null);
  const snap = useSyncExternalStore(subscribe, snapshot, snapshot);
  const demo = useMemo(() => (!api && enabled ? new TextIndex(demoTextFiles(courses)) : null), [api, enabled, courses]);
  useEffect(() => {
    if (!enabled || !api) return;
    wanted = true;
    wire(api);
    if (!state.index) load(api);
  }, [enabled, api]);
  return api ? snap : { index: demo, progress: null, error: null };
}
