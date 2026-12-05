#!/usr/bin/env bash
# Schneidet die Karte für Places aus der Protomaps-Basiskarte (OpenStreetMap, ODbL) und legt sie in die App.
# Die App zeichnet sie selbst (MapLibre, components/PlacesMap.tsx): kein Kachelserver, keine Kosten, geht offline.
# Neu ausschneiden ein-, zweimal im Jahr reicht (Campus ändert sich kaum). Lädt nur den Ausschnitt (~5 MB), nicht den Planeten.
#
#   bash web/scripts/map-extract.sh                 # Köln, neuester Build
#   bash web/scripts/map-extract.sh koeln 20261201  # bestimmter Build
#
# Braucht: pmtiles (brew install pmtiles). Neue Uni: Zeile unten und in MAPS in PlacesMap.tsx ergänzen (gleiche bounds).
set -euo pipefail
cd "$(dirname "$0")/.."

uni="${1:-koeln}"
build="${2:-}"
case "$uni" in
  # West, Süd, Ost, Nord: ~10 x 9 km um die Uni (Places zeigt 1,5 km Umkreis, ganz herausgezoomt passt die Karte genau)
  koeln) bbox="6.8585,50.8883,6.9985,50.9683" ;;
  *) echo "Unbekannte Uni: $uni" >&2; exit 1 ;;
esac

command -v pmtiles >/dev/null || { echo "pmtiles fehlt: brew install pmtiles" >&2; exit 1; }
if [ -z "$build" ]; then
  # neuester Build der letzten 10 Tage
  for i in $(seq 0 10); do
    d=$(date -v-"$i"d +%Y%m%d)
    if curl -sfI "https://build.protomaps.com/$d.pmtiles" >/dev/null; then build="$d"; break; fi
  done
  [ -n "$build" ] || { echo "Kein Build gefunden" >&2; exit 1; }
fi

out="public/maps/$uni.pmtiles"
# maxzoom 14: Straßen, Gebäude und Namen sind drin; MapLibre vergrößert für die Nahansicht (z15 wäre doppelt so groß)
pmtiles extract "https://build.protomaps.com/$build.pmtiles" "$out.tmp" --bbox="$bbox" --maxzoom=14
mv "$out.tmp" "$out"
echo "$out aus Build $build ($(du -h "$out" | cut -f1))"
