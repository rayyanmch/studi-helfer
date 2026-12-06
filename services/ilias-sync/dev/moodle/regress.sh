#!/usr/bin/env bash
# Volle Regression des Moodle-Loops (docs/moodle/LOOP.md, „Werkzeuge und Befehle“), immer gegen die Momentaufnahmen,
# nie gegen ~/Uni oder den echten Datenordner. Schreibt je Schritt ein Log und summary.txt (Befehl, rc, Dauer).
#
#   bash services/ilias-sync/dev/moodle/regress.sh <Log-Ordner> [--build]
#
# --build baut zusätzlich den Helfer (services/ilias-sync/build.sh) und startet ihn mit leerem Datenordner
# (Befehl pdf-shapes: lädt Module, fragt aber den Schlüsselbund nicht ab; LOOP.md Regel 7).
set -uo pipefail

OUT="${1:?Log-Ordner fehlt}"
BUILD="${2:-}"
REPO="$(cd "$(dirname "$0")/../../../.." && pwd)"
DEV="${ORDO_MOODLE_DEV:-$HOME/ordo-moodle-dev}"
UNI="$DEV/uni-snapshot"
DATA="$DEV/data-snapshot"
[ -d "$UNI" ] && [ -f "$DATA/config.json" ] || { echo "Momentaufnahmen fehlen in $DEV (siehe LOOP.md, Runde 0)" >&2; exit 2; }
mkdir -p "$OUT"
: > "$OUT/summary.txt"
cd "$REPO"
# Kopfzeile: Commit, dazu „+Änderungen“, wenn der Arbeitsstand davon abweicht (Skeptiker R33: sonst führt sie in die Irre)
DIRTY="$(git status --porcelain --untracked-files=normal | grep -q . && echo '+Änderungen' || true)"
echo "Repo: $REPO @ $(git rev-parse --short HEAD)$DIRTY, uni=$UNI, data=$DATA" | tee -a "$OUT/summary.txt"

step() {
  local name=$1; shift
  local s rc
  s=$(date +%s)
  ( "$@" ) > "$OUT/$name.log" 2>&1
  rc=$?
  echo "$name rc=$rc $(( $(date +%s) - s ))s :: $*" | tee -a "$OUT/summary.txt"
}

PY="services/ilias-sync/.venv/bin/python"
# Moodle-Tests laufen immer mit (Test-Moodle muss laufen, sonst scheitern sie; Beleg zeigt skipped=0)
step unittest env MOODLE_TEST_URL="${MOODLE_TEST_URL:-http://localhost:8360}" bash -c "cd services/ilias-sync && .venv/bin/python -m unittest discover -s tests -t . -v"
step eval-py env EVAL_UNI_DIR="$UNI" timeout 1200 "$PY" eval/run.py --no-save
step eval-web env EVAL_UNI_DIR="$UNI" timeout 600 node eval/run-web.mjs --no-save
step parity env PARITY_DATA="$DATA" timeout 1800 bash mobile/parity/run.sh
step session timeout 900 "$PY" mobile/parity/session_test.py
step web-lint bash -c "cd web && timeout 600 npm run lint"
step web-build bash -c "cd web && timeout 900 npm run build"

if [ "$BUILD" = "--build" ]; then
  step helper-build timeout 1200 bash services/ilias-sync/build.sh
  EMPTY=$(mktemp -d "$OUT/empty-data.XXXX")
  mkdir -p "$EMPTY/Uni"
  : > "$EMPTY/schedule-set"
  printf '{"schedule":{"enabled":false},"notifications":false,"targetDir":"%s","courses":[]}\n' "$EMPTY/Uni" > "$EMPTY/config.json"
  step helper-run env STUDI_DATA_DIR="$EMPTY" services/ilias-sync/dist/studi-sync/studi-sync pdf-shapes
  # Moodle-Befehl im fertigen Helfer (Importe erst im Befehl, R26): öffentliche Konfiguration des Test-Moodles,
  # leerer Schlüsselbund (wird nicht gebraucht), Ergebnis muss die Anmeldeart enthalten
  step helper-moodle bash -c "printf '%s' '{\"url\": \"${MOODLE_TEST_URL:-http://localhost:8360}\"}' | env STUDI_DATA_DIR='$EMPTY' PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring services/ilias-sync/dist/studi-sync/studi-sync moodle-check | tee /dev/stderr | grep -q '\"login\": \"password\"'"
  # moodle-courses lädt courses und run (ohne Konto: not_logged_in), moodle-logout lädt credentials (ok)
  step helper-moodle-courses bash -c "env STUDI_DATA_DIR='$EMPTY' PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring services/ilias-sync/dist/studi-sync/studi-sync moodle-courses < /dev/null | tee /dev/stderr | grep -q '\"code\": \"not_logged_in\"'"
  step helper-moodle-logout bash -c "printf '%s' '{\"url\": \"http://localhost:8360\", \"username\": \"x\"}' | env STUDI_DATA_DIR='$EMPTY' PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring services/ilias-sync/dist/studi-sync/studi-sync moodle-logout | tee /dev/stderr | grep -q '\"ok\": true'"
  # moodle-sso-start lädt sso (R38), ohne Anmeldung und ohne Schlüsselbund: Startadresse für das Anmeldefenster, oder
  # (Test-Moodle normal auf typeoflogin 1 ohne OAuth2) sso_unavailable – beides geht nur mit geladenem Modul
  step helper-moodle-sso bash -c "printf '%s' '{\"url\": \"http://localhost:8360\"}' | env STUDI_DATA_DIR='$EMPTY' PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring services/ilias-sync/dist/studi-sync/studi-sync moodle-sso-start | tee /dev/stderr | grep -qE 'launch.php[?]service=moodle_mobile_app|\"code\": \"sso_unavailable\"'"
fi
echo "Ergebnis: $(grep -c ' rc=0 ' "$OUT/summary.txt") grün, $(grep -c ' rc=[1-9]' "$OUT/summary.txt") rot" | tee -a "$OUT/summary.txt"
