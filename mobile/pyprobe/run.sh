#!/usr/bin/env bash
# Prüft, ob der Python-Helfer (studi_sync + PFERD) eingebettet im iOS-Simulator läuft.
# Aufruf: bash mobile/pyprobe/run.sh ["iPad Air 11-inch (M4)"]
# Braucht Xcode mit iOS-Simulator und die venv aus services/ilias-sync (setup.sh).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY="$REPO/services/ilias-sync/.venv/bin/python"
SIM="${1:-iPad Air 11-inch (M4)}"
WORK="$HERE/.work"
PYVER=3.14
BUILD=b14 # BeeWare Python-Apple-support, erschienen 2026-10-26
TARBALL="Python-$PYVER-iOS-support.$BUILD.tar.gz"

mkdir -p "$WORK"
if [ ! -d "$WORK/support/testbed" ]; then
  echo "Lade $TARBALL (ca. 37 MB) von github.com/beeware/Python-Apple-support …"
  curl -sSL -o "$WORK/$TARBALL" "https://github.com/beeware/Python-Apple-support/releases/download/$PYVER-$BUILD/$TARBALL"
  mkdir -p "$WORK/support"
  tar -xzf "$WORK/$TARBALL" -C "$WORK/support"
fi

rm -rf "$WORK/pkgs" "$WORK/wheels" "$WORK/tb" "$WORK/probe"

echo "Pakete für den iOS-Simulator zusammenstellen …"
"$PY" -m pip wheel -q --no-deps --wheel-dir "$WORK/wheels" "PFERD @ git+https://github.com/Garmelon/PFERD@v3.10.1"
"$PY" -m pip install -q --target "$WORK/pkgs" --only-binary=:all: \
  --platform ios_13_0_arm64_iphonesimulator --python-version "$PYVER" --implementation cp \
  --abi "cp${PYVER/./}" --abi none \
  aiohttp beautifulsoup4 rich keyring certifi requests pypdf "$WORK"/wheels/pferd-*.whl

echo "Test-PDFs erzeugen und auf dem Mac vorrechnen …"
mkdir -p "$WORK/probe"
cp -R "$HERE/ordo_probe" "$WORK/probe/"
"$PY" -I "$HERE/gen.py" "$REPO" "$WORK/probe/ordo_probe"
rm -rf "$WORK/probe/ordo_probe/_data"

echo "Testbed anlegen …"
"$PY" -I "$WORK/support/testbed" clone --app "$WORK/probe/ordo_probe" --app "$REPO/services/ilias-sync/studi_sync" "$WORK/tb"
# Testbed b14 legt den App-Code nach Testbed/app statt nach iOSTestbed/app
if [ -d "$WORK/tb/Testbed/app" ]; then
  mv "$WORK/tb/Testbed/app/"* "$WORK/tb/iOSTestbed/app/"
fi
find "$WORK/tb/iOSTestbed/app" -name __pycache__ -type d -prune -exec rm -rf {} +
cp -R "$WORK/pkgs/." "$WORK/tb/iOSTestbed/app_packages/"

echo "Im Simulator „$SIM“ ausführen (Bauen dauert 1–2 min) …"
"$PY" -I "$WORK/tb" run --simulator "$SIM" -- ordo_probe > "$WORK/run.log" 2>&1 || true
grep -E "^PROBE|TEST EXECUTE" "$WORK/run.log" | grep -v "^PROBE ok   import" || true
grep -q "PROBE RESULT ok" "$WORK/run.log"
