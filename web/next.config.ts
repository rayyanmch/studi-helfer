import type { NextConfig } from "next";

// iPad/iPhone (mobile/, Capacitor): ORDO_EXPORT=1 baut die Oberfläche als reine Dateien nach out/.
// Ohne die Variable bleibt alles wie bisher (Mac-App).
const exportBuild = process.env.ORDO_EXPORT === "1";

const nextConfig: NextConfig = {
  // Für die Mac-App: "next build" legt zusätzlich .next/standalone an (eigener kleiner Server),
  // den desktop/ mitliefert und lokal startet. Ändert nichts an "next dev".
  output: exportBuild ? "export" : "standalone",
  // Beim Export nur .tsx als Seiten: Die KI-Route (api/…/route.ts) braucht einen Server und fällt dann weg.
  // Eigener Build-Ordner: Teilt sich der Export den Cache in .next mit dem Mac-Build, kam veraltetes CSS heraus.
  ...(exportBuild ? { pageExtensions: ["tsx"], distDir: ".next-export" } : {}),
  // Das runde „N“ unten links verdeckt in der Mac-App den Sync-Status. Fehler zeigt Next trotzdem an.
  devIndicators: false,
  // Beides braucht einen Server (PPR); der Export läuft ohne, die App nutzt kein "use cache".
  cacheComponents: !exportBuild,
  partialPrefetching: !exportBuild,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
