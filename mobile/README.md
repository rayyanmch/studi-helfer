# Ordo für iPad

Capacitor-Hülle (8.6.2) um die Oberfläche aus `web/`, mit eingebettetem Python (CPython 3.14 von BeeWare), auf dem derselbe Helfer wie auf dem Mac läuft (`services/ilias-sync/studi_sync`). Version 1 ist nur fürs iPad (`TARGETED_DEVICE_FAMILY = 2`); ein iPhone-Begleiter kommt später.

## Aufbau

```
Oberfläche (web/, statischer Export nach web/.next-export)
   │  window.studi  ← web/src/lib/ios-backend.ts (gleiche Schnittstelle wie Electron, desktop.ts)
   ▼
OrdoCore (Swift, mobile/ios/App/App/OrdoCorePlugin.swift)   Dateien öffnen/teilen, Dateien-App, Mensa-Fotos
   │  call(method, args)
   ▼
OrdoPython (Objective-C, OrdoPython.m)   startet Python einmal, Modul _ordo_native (iOS-Schlüsselbund)
   │
   ▼
studi_sync.appapi (Python)   Python-Fassung der Mac-Schnittstelle: Login, Abruf (PFERD im selben Prozess),
                             Dateien, Fristen, Stundenplan, eigene Termine, Uni-Mail
```

- Daten: `Library/Application Support/Studi-Helfer` (gleiche Dateien wie auf dem Mac), Uni-Dateien in `Documents/Uni`. Der Ordner ist in der Dateien-App unter „Auf meinem iPad › Ordo“ zu sehen und nicht im iCloud-Backup (lässt sich neu laden).
- Uni-Passwort nur im iOS-Schlüsselbund (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`).
- Abruf: beim Öffnen der App, wenn der letzte älter ist als der gewählte Abstand (täglich: 6 h), und im Hintergrund, wenn iOS es erlaubt (`OrdoBackground.swift`, BGAppRefresh + BGProcessing). Neue Dateien im Hintergrund → Mitteilung. Erinnerungen vor Abgaben/Klausuren plant die Oberfläche als lokale Mitteilungen (`web/src/lib/reminders.ts`).
- Study auf dem iPad nur zum Lernen (`studi_sync/appapi/study.py`): Karten, Lernzettel und Glossar kommen per Ordo-Konto vom Mac (docs/sync.md); Erstellen braucht KI und bleibt auf dem Mac.
- Nicht auf dem iPad: Google-Konto, VPN-Assistent, Selbstlerneinheiten als PDF, Update-Knopf (kommt über den App Store).

## Einrichten (einmal)

Braucht Xcode mit iOS-Simulator und die venv des Helfers (`services/ilias-sync/setup.sh`).

```bash
cd mobile
npm install
bash scripts/python-deps.sh                     # Python.xcframework + Pakete für Gerät und Simulator (nicht im Repo)
python3 -m venv .cache/tools && .cache/tools/bin/pip install pbxproj==4.2.1
.cache/tools/bin/python scripts/setup-xcode.py  # nur nötig nach „cap add ios“ oder neuen nativen Dateien
```

## Bauen und starten

```bash
cd mobile
npm run sync     # Oberfläche exportieren und ins iOS-Projekt kopieren
npm run open     # Xcode öffnen, iPad-Simulator wählen, ▶
```

Ohne Xcode-Fenster:

```bash
cd mobile/ios/App
xcodebuild -project App.xcodeproj -scheme App -destination 'platform=iOS Simulator,name=iPad Air 11-inch (M4)' -derivedDataPath build build
xcrun simctl install booted build/Build/Products/Debug-iphonesimulator/App.app && xcrun simctl launch --console-pty booted de.studihelfer.app
```

`--console-pty` zeigt die Ausgaben der Oberfläche (`⚡️ [log]`). Python schreibt ins System-Log: `xcrun simctl spawn booted log show --last 5m --predicate 'process == "App"'`.

## Testen

- **Mit echten Daten ohne Anmeldung:** `bash scripts/sim-testdata.sh` kopiert die Daten der Mac-App (ohne Passwort, Tokens, Mails) und die Uni-Dateien in die installierte iPad-App im Simulator. Danach App neu starten. Ein Abruf geht so nicht (kein Passwort).
- **Python auf iOS:** `bash pyprobe/run.sh` (Prüfstand, siehe `pyprobe/README.md`).
- **Gleiches Verhalten wie auf dem Mac:** `bash parity/run.sh` vergleicht die Python-Fassung mit der Node-Fassung auf einer Datenkopie.
- **Echte Anmeldung und Abruf:** im Simulator oder auf dem iPad selbst anmelden.

## Weiteres

- Bundle-Id `de.studihelfer.app`, gleich wie die Mac-App (lässt sich bis zum ersten Hochladen ändern).
- App-Symbol und Startbild entstehen aus `web/public/brand/logo-1024.png`: `swift scripts/make-icons.swift` (aus dem Repo-Ordner).
- Datenschutz-Manifest: `ios/App/App/PrivacyInfo.xcprivacy` (keine Daten gesammelt, kein Tracking).
- App Store, TestFlight, Texte und Rechtliches: `APPSTORE.md`.
- Auf dem eigenen iPad lässt sich die App mit der kostenlosen Apple-ID testen (läuft dann 7 Tage). Für TestFlight und den App Store braucht es das Apple Developer Program.
