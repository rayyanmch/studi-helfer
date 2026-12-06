#!/usr/bin/env bash
# Test-Moodle für die Moodle-Anbindung von Ordo: aufsetzen, starten, prüfen, stoppen.
# Nur lokal (http://localhost:8360), nur Dummy-Zugangsdaten. Rührt keine anderen Container an (Projekt ordo-moodle).
#
#   bash moodle.sh setup     Quellcode holen (falls nötig), starten, installieren, einrichten, Token prüfen
#   bash moodle.sh up        nur starten (nach einem Neustart des Macs)
#   bash moodle.sh check     Token für student1 holen und gekürzt zeigen
#   bash moodle.sh testdata  Ordo-Testkurse neu anlegen, Manifest nach $ORDO_MOODLE_DEV/testdata/manifest.json
#   bash moodle.sh status    Container und Moodle-Version
#   bash moodle.sh down      stoppen (Daten bleiben)
#   bash moodle.sh reset     stoppen und Daten des Test-Moodles löschen (nur Volumes von ordo-moodle)
#   bash moodle.sh php <datei.php> [VAR=wert …]   eigenes PHP-CLI-Skript im Container ausführen (per stdin)
#   bash moodle.sh cli <skript.php> [args …]      Moodles CLI-Skript aus admin/cli ausführen (z. B. maintenance.php --enable)
#
# Umgebung: ORDO_MOODLE_DEV (Standard ~/ordo-moodle-dev), MOODLE_DIR (Standard $ORDO_MOODLE_DEV/moodle),
#           ORDO_MOODLE_PORT (Standard 8360).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DEV="${ORDO_MOODLE_DEV:-$HOME/ordo-moodle-dev}"
export MOODLE_DIR="${MOODLE_DIR:-$DEV/moodle}"
export ORDO_MOODLE_PORT="${ORDO_MOODLE_PORT:-8360}"
URL="http://localhost:$ORDO_MOODLE_PORT"
MOODLE_TAG="v4.5.17"           # Moodle 4.5 LTS, fest für reproduzierbare Tests
MOODLE_RELEASE="4.5.17"        # muss zu MOODLE_TAG passen; ein vorhandener Klon wird dagegen geprüft
CONFIG_MARK="Erzeugt von Ordo services/ilias-sync/dev/moodle/moodle.sh"

# Dummy-Zugangsdaten, nur für dieses lokale Test-Moodle (stehen bewusst im Repo)
ADMIN_USER="admin"
ADMIN_PASS="ordo-test-ADMIN-1"
STUDENT_USER="student1"
STUDENT_PASS="ordo-test-PW-1"

compose() { docker compose -p ordo-moodle -f "$HERE/compose.yml" "$@"; }
in_web() { compose exec -T -u www-data web "$@"; }

need_tools() {
  command -v docker >/dev/null || { echo "docker fehlt (colima)" >&2; exit 2; }
  docker compose version >/dev/null 2>&1 || {
    echo "docker compose fehlt: brew install docker-compose && mkdir -p ~/.docker/cli-plugins && ln -sfn \"\$(brew --prefix)/opt/docker-compose/bin/docker-compose\" ~/.docker/cli-plugins/docker-compose" >&2
    exit 2
  }
  docker info >/dev/null 2>&1 || { echo "Docker läuft nicht (colima start)" >&2; exit 2; }
}

fetch_source() {
  if [ ! -f "$MOODLE_DIR/version.php" ]; then
    mkdir -p "$(dirname "$MOODLE_DIR")"
    git clone -q --depth 1 -b "$MOODLE_TAG" https://github.com/moodle/moodle.git "$MOODLE_DIR"
  fi
  local release
  release=$(sed -n "s/^\$release *= *'\([^']*\)'.*/\1/p" "$MOODLE_DIR/version.php")
  case "$release" in
    "$MOODLE_RELEASE "*|"$MOODLE_RELEASE") echo "Moodle-Quellcode: $release ($MOODLE_DIR)" ;;
    *) echo "Unerwartete Moodle-Version in $MOODLE_DIR: $release (erwartet $MOODLE_RELEASE). Klon löschen oder MOODLE_DIR auf einen frischen Ordner setzen, dann setup." >&2; exit 2 ;;
  esac
  # Eigene, produktionsnahe config.php (liegt im Moodle-Klon außerhalb des Repos, von Moodles .gitignore erfasst).
  # Eine fremde config.php (z. B. von moodle-docker) wird nie überschrieben.
  if [ -f "$MOODLE_DIR/config.php" ] && ! grep -q "$CONFIG_MARK" "$MOODLE_DIR/config.php"; then
    echo "$MOODLE_DIR/config.php stammt nicht von moodle.sh. Bitte einen eigenen Moodle-Klon für Ordo nehmen (MOODLE_DIR)." >&2
    exit 2
  fi
  cat > "$MOODLE_DIR/config.php" <<'PHP'
<?php  // Erzeugt von Ordo services/ilias-sync/dev/moodle/moodle.sh. Nur für das lokale Test-Moodle.
unset($CFG);
global $CFG;
$CFG = new stdClass();
$CFG->dbtype    = 'pgsql';
$CFG->dblibrary = 'native';
$CFG->dbhost    = 'db';
$CFG->dbname    = 'moodle';
$CFG->dbuser    = 'moodle';
$CFG->dbpass    = 'ordo-test-db';
$CFG->prefix    = 'mdl_';
$CFG->dboptions = [];
$CFG->wwwroot   = getenv('ORDO_MOODLE_WWWROOT') ?: 'http://localhost:8360';
$CFG->dataroot  = '/var/www/moodledata';
$CFG->admin     = 'admin';
$CFG->directorypermissions = 02777;
$CFG->noemailever = true;   // Test-Moodle verschickt nie Mails
require_once(__DIR__ . '/lib/setup.php');
PHP
}

up() {
  compose up -d --wait
  echo "Container laufen: $URL"
}

# Stand der Installation: none (leer), partial (abgebrochen), done (rolesactive = 1 setzt Moodle erst ganz am Ende)
install_state() {
  sql() { compose exec -T db psql -U moodle -d moodle -v ON_ERROR_STOP=1 -tAc "$1"; }
  # Zwei Abfragen: Postgres prüft Tabellennamen schon beim Planen, eine einzige Abfrage scheitert ohne mdl_config.
  if [ "$(sql "SELECT to_regclass('mdl_config') IS NOT NULL")" != "t" ]; then
    echo none
  elif [ "$(sql "SELECT count(*) FROM mdl_config WHERE name = 'rolesactive' AND value = '1'")" = "1" ]; then
    echo done
  else
    echo partial
  fi
}

install() {
  case "$(install_state)" in
    done) echo "Moodle ist schon installiert."; return ;;
    partial) echo "Eine frühere Installation wurde abgebrochen. Erst 'bash moodle.sh reset', dann 'bash moodle.sh setup'." >&2; exit 1 ;;
  esac
  echo "Installiere Moodle (dauert einige Minuten) …"
  in_web php admin/cli/install_database.php --agree-license --lang=en \
    --fullname="Ordo Test-Moodle" --shortname="ordotest" --summary="Lokales Test-Moodle für Ordo" \
    --adminuser="$ADMIN_USER" --adminpass="$ADMIN_PASS" --adminemail="admin@example.com"
}

run_php() {
  if [ $# -lt 1 ] || [ ! -f "$1" ]; then
    echo "Aufruf: bash moodle.sh php <datei.php> [VAR=wert …]" >&2
    exit 1
  fi
  local file="$1"; shift
  local envs=()
  for kv in "$@"; do envs+=(-e "$kv"); done
  compose exec -T -u www-data ${envs[@]+"${envs[@]}"} web php < "$file"
}

configure() {
  in_web php admin/cli/maintenance.php --disable >/dev/null   # falls ein abgebrochener Fixture-Lauf sie anließ
  run_php "$HERE/php/configure.php" "ORDO_STUDENT_PASS=$STUDENT_PASS"
}

check() {
  # 1. öffentliche App-Konfiguration (ohne Anmeldung), 2. Token per Passwort, 3. echter REST-Aufruf mit dem Token.
  # Das Token steht nur in Shell-Variablen und geht per stdin an curl (nicht in Argumenten), gezeigt wird es gekürzt.
  local cfg tokjson tok info
  cfg=$(curl -fsS -X POST -H 'Content-Type: application/json' \
    --data '[{"index":0,"methodname":"tool_mobile_get_public_config","args":{}}]' \
    "$URL/lib/ajax/service-nologin.php?info=tool_mobile_get_public_config")
  echo "$cfg" | python3 -c 'import json,sys
d = json.load(sys.stdin)[0]["data"]
print("public_config:", {k: d.get(k) for k in ("wwwroot","sitename","enablemobilewebservice","typeoflogin")})
sys.exit(0 if d.get("enablemobilewebservice") == 1 and str(d.get("typeoflogin")) == "1" else 1)' \
    || { echo "FEHLER: Mobile-Dienst aus oder typeoflogin nicht 1" >&2; exit 1; }
  tokjson=$(printf 'username=%s&password=%s&service=moodle_mobile_app' "$STUDENT_USER" "$STUDENT_PASS" \
    | curl -fsS --data @- "$URL/login/token.php")
  tok=$(echo "$tokjson" | python3 -c 'import json,sys
d = json.load(sys.stdin)
t = d.get("token")
if not t:
    print("FEHLER token.php:", {k: d.get(k) for k in ("errorcode","error")}, file=sys.stderr); sys.exit(1)
print(t)') || exit 1
  echo "token.php: token ${tok:0:4}…${tok: -2} (Länge ${#tok})"
  info=$(printf 'wstoken=%s&wsfunction=core_webservice_get_site_info&moodlewsrestformat=json' "$tok" \
    | curl -fsS --data @- "$URL/webservice/rest/server.php")
  echo "$info" | python3 -c 'import json,sys
d = json.load(sys.stdin)
if "exception" in d or "errorcode" in d:
    print("FEHLER REST:", {k: d.get(k) for k in ("errorcode","message")}, file=sys.stderr); sys.exit(1)
print("REST core_webservice_get_site_info:", {"username": d.get("username"), "release": d.get("release"),
      "functions": len(d.get("functions") or []), "userprivateaccesskey": "ja" if d.get("userprivateaccesskey") else "nein"})' \
    || exit 1
}

status() {
  compose ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}'
  if [ -f "$MOODLE_DIR/version.php" ]; then
    sed -n "s/^\$release *= *'\([^']*\)'.*/Moodle \1/p" "$MOODLE_DIR/version.php"
  else
    echo "Kein Moodle-Quellcode in $MOODLE_DIR"
  fi
}

testdata() {
  local out="$DEV/testdata" tmp
  mkdir -p "$out"
  tmp=$(mktemp "$out/manifest.XXXX")
  if ! run_php "$HERE/php/testdata.php" > "$tmp"; then
    rm -f "$tmp"; echo "Testdaten fehlgeschlagen" >&2; exit 1
  fi
  python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); print("Testdaten:", ", ".join("%s (%d Dateien)" % (c["key"], len(c["files"])) for c in m["courses"]))' "$tmp" \
    || { echo "Manifest ist kein JSON (siehe $tmp)" >&2; exit 1; }
  mv "$tmp" "$out/manifest.json"
  echo "Manifest: $out/manifest.json"
}

cmd="${1:-}"
# Befehle, die das Test-Moodle neu aufbauen oder abschalten, laufen unter der Sperre allein (moodlelock.py): parallele
# Testläufe warten dann, statt halbe Testdaten zu sehen (ergänzt R18). ORDO_MOODLE_LOCKED verhindert die Schleife.
case "$cmd" in
  setup|testdata|reset|down)
    if [ "${ORDO_MOODLE_LOCKED:-}" != "1" ]; then
      exec python3 -I "$HERE/moodlelock.py" run -- env ORDO_MOODLE_LOCKED=1 bash "$0" "$@"
    fi ;;
esac
[ $# -gt 0 ] && shift
case "$cmd" in
  setup) need_tools; fetch_source; up; install; configure; check ;;
  up) need_tools; fetch_source; up ;;
  check) check ;;
  testdata) need_tools; testdata ;;
  status) need_tools; status ;;
  down) need_tools; compose down ;;
  reset) need_tools; compose down -v ;;
  php) need_tools; run_php "$@" ;;
  cli)
    need_tools
    [ $# -ge 1 ] && [[ "$1" =~ ^[a-z_]+\.php$ ]] || { echo "Aufruf: bash moodle.sh cli <skript.php> [args …] (aus admin/cli)" >&2; exit 1; }
    script="$1"; shift
    in_web php "admin/cli/$script" "$@" ;;
  *) sed -n '2,16p' "$0"; exit 1 ;;
esac
