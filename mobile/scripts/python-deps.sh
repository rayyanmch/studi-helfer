#!/usr/bin/env bash
# Holt Python für iOS und die Pakete des Helfers, getrennt für echtes Gerät und Simulator.
# Ergebnis (nicht im Repo, siehe mobile/ios/.gitignore):
#   mobile/ios/App/Python.xcframework              (BeeWare Python-Apple-support)
#   mobile/ios/App/python/app_packages.iphoneos      (Pakete fürs Gerät)
#   mobile/ios/App/python/app_packages.iphonesimulator
# Der Build-Schritt „Install Python“ im Xcode-Projekt kopiert davon das Passende in die App.
# Aufruf: bash mobile/scripts/python-deps.sh   (erneut aufrufen, wenn sich requirements ändern)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
MOBILE="$(cd "$HERE/.." && pwd)"
REPO="$(cd "$MOBILE/.." && pwd)"
APP="$MOBILE/ios/App"
PY="$REPO/services/ilias-sync/.venv/bin/python"
PYVER=3.14
BUILD=b14 # erschienen 2026-10-26
TARBALL="Python-$PYVER-iOS-support.$BUILD.tar.gz"
CACHE="$MOBILE/.cache"

if [ ! -x "$PY" ]; then
  echo "Python-venv fehlt: zuerst services/ilias-sync/setup.sh ausführen." >&2
  exit 1
fi

mkdir -p "$CACHE"
if [ ! -f "$CACHE/$TARBALL" ]; then
  echo "Lade $TARBALL (ca. 37 MB) von github.com/beeware/Python-Apple-support …"
  curl -sSfL -o "$CACHE/$TARBALL.part" "https://github.com/beeware/Python-Apple-support/releases/download/$PYVER-$BUILD/$TARBALL"
  mv "$CACHE/$TARBALL.part" "$CACHE/$TARBALL"
fi

if [ ! -f "$APP/Python.xcframework/.ordo-$BUILD" ]; then
  echo "Entpacke Python.xcframework …"
  rm -rf "$CACHE/support" "$APP/Python.xcframework"
  mkdir -p "$CACHE/support"
  tar -xzf "$CACHE/$TARBALL" -C "$CACHE/support"
  cp -R "$CACHE/support/Python.xcframework" "$APP/Python.xcframework"
  touch "$APP/Python.xcframework/.ordo-$BUILD"
fi

echo "Baue PFERD als Paket …"
rm -rf "$CACHE/wheels"
"$PY" -m pip wheel -q --no-deps --wheel-dir "$CACHE/wheels" "PFERD @ git+https://github.com/Garmelon/PFERD@v3.10.1"

# Gleiche Pakete wie services/ilias-sync/requirements.txt (+ Abhängigkeiten von PFERD).
PACKAGES=(aiohttp beautifulsoup4 rich keyring certifi requests pypdf tzdata) # tzdata: Zeitzonen, falls das Gerät keine liefert

for SDK in iphoneos iphonesimulator; do
  OUT="$APP/python/app_packages.$SDK"
  echo "Pakete für $SDK …"
  rm -rf "$OUT"
  "$PY" -m pip install -q --target "$OUT" --only-binary=:all: \
    --platform "ios_13_0_arm64_$SDK" --python-version "$PYVER" --implementation cp \
    --abi "cp${PYVER/./}" --abi none \
    "${PACKAGES[@]}" "$CACHE"/wheels/pferd-*.whl
  # Nur für Entwickler-Werkzeuge gedacht, auf dem iPad unnötig
  rm -rf "$OUT"/bin "$OUT"/*/__pycache__
  find "$OUT" -name "__pycache__" -type d -prune -exec rm -rf {} +
  echo "  $(du -sh "$OUT" | cut -f1), kompilierte Teile: $(find "$OUT" -name '*.so' | wc -l | tr -d ' ')"
done

echo "Fertig."
