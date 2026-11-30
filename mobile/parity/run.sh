#!/usr/bin/env bash
# Paritätstest Node ↔ Python (iPad-Fassung von window.studi). Arbeitet nur auf Kopien, siehe README.md.
#   bash mobile/parity/run.sh                 alles außer ILIAS
#   PARITY_LIVE=1 bash mobile/parity/run.sh   zusätzlich listCourses einmal echt bei ILIAS
#   PARITY_KEEP=1 …                           Kopien danach nicht löschen; PARITY_VERBOSE=1 zeigt stderr
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY="$REPO/services/ilias-sync/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "Python-Umgebung fehlt: $PY (einmal services/ilias-sync/setup.sh ausführen)" >&2
  exit 2
fi
command -v node >/dev/null || { echo "node fehlt" >&2; exit 2; }
# Erst der Haupttest, dann Abgleich + Study (sync_parity.py, nur ausgedachte Daten); beide laufen immer
set +e
"$PY" "$HERE/parity.py" "$@"; main=$?
"$PY" "$HERE/sync_parity.py"; sync=$?
[ "$main" -eq 0 ] && [ "$sync" -eq 0 ]
