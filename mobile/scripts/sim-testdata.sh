#!/usr/bin/env bash
# Testdaten für den iPad-Simulator: kopiert die Daten der Mac-App (ohne Passwort, Tokens, Mails,
# Lernbereich) und die Uni-Dateien in den Datenordner der installierten iPad-App.
# So zeigt die App echte Kurse, Dateien und Fristen, ohne dass jemand sich anmelden muss.
# Ein Abruf geht damit nicht (kein Passwort im Simulator); damit die App nicht sofort einen startet,
# bekommt die Kopie einen frischen Eintrag „letzter Abruf“.
#
# Aufruf: bash mobile/scripts/sim-testdata.sh [Simulator-Id|booted]
# Nur für den Simulator auf diesem Mac. Die echten Mac-Daten werden nur gelesen.
set -euo pipefail

DEVICE="${1:-booted}"
BUNDLE=de.studihelfer.app
MAC_DATA="$HOME/Library/Application Support/Studi-Helfer"
CONTAINER="$(xcrun simctl get_app_container "$DEVICE" "$BUNDLE" data)"
DATA="$CONTAINER/Library/Application Support/Studi-Helfer"
FILES="$CONTAINER/Documents/Uni"

MAC_UNI="$(/usr/bin/python3 -c 'import json,sys,os; c=json.load(open(sys.argv[1])); print(c.get("targetDir") or os.path.expanduser("~/Uni"))' "$MAC_DATA/config.json")"
echo "Mac-Daten: $MAC_DATA"
echo "Uni-Ordner: $MAC_UNI"
echo "iPad-App:  $CONTAINER"

xcrun simctl terminate "$DEVICE" "$BUNDLE" 2>/dev/null || true
rm -rf "$DATA" "$FILES"
mkdir -p "$DATA" "$(dirname "$FILES")"
rsync -a --exclude Electron --exclude google-token.bin --exclude google-client.json --exclude unimail.json \
  --exclude 'learnmods*' --exclude logs --exclude versions --exclude mensa-thumbs --exclude study \
  --exclude .lock --exclude state.json "$MAC_DATA/" "$DATA/"
cp -c -R "$MAC_UNI" "$FILES" # APFS-Klon: sofort, kostet keinen Platz

/usr/bin/python3 - "$DATA" "$MAC_UNI" "$FILES" <<'EOF'
import json, sys, time, pathlib
data, mac_uni, files = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
# Pfade aus der Mac-Welt (~/Uni/…) auf den Uni-Ordner der iPad-App umschreiben
for p in data.rglob("*.json*"):
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        continue
    if mac_uni in text:
        p.write_text(text.replace(json.dumps(mac_uni)[1:-1], json.dumps(files)[1:-1]).replace(mac_uni, files), encoding="utf-8")
cfg_path = data / "config.json"
cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
cfg["targetDir"] = files
cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
# Frischer „letzter Abruf“, damit die App beim Öffnen keinen Abruf ohne Passwort startet
now = time.time()
run = {"id": f"test-{int(now)}", "start": now - 60, "end": now, "duration": 60, "trigger": "manual",
       "status": "ok", "added": [], "changed": [], "problems": []}
with open(data / "runs.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(run) + "\n")
print("Kurse:", sum(1 for c in cfg.get("courses", []) if c.get("selected")), "ausgewählt, Nutzer:", "ja" if cfg.get("username") else "nein")
EOF
echo "Dateien: $(find "$FILES" -type f | wc -l | tr -d ' ')"
