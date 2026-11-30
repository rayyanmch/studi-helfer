# Ordo für iPad und iPhone

Capacitor-Hülle (Version 8.6.2) um die Oberfläche aus `web/`. Die Oberfläche wird als statischer Export gebaut (`ORDO_EXPORT=1`, siehe `web/next.config.ts`) nach `web/.next-export`. Dieser Ordner ist bewusst getrennt von `.next`: Mit gemeinsamem Cache kam veraltetes CSS heraus. `cap sync` kopiert ihn nach `ios/App/App/public`.

**Stand (2026-11-30):** Erster Schritt. Die Oberfläche läuft mit Beispieldaten, wie im Browser (`getDesktop()` ist `null`). Es gibt noch keine echten Daten, keinen ILIAS-Login und keine Dateien.

## Starten

Braucht **Xcode** (App Store), danach einmal `sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`.

```bash
cd mobile
npm install
npm run sync   # baut den Export und kopiert ihn ins iOS-Projekt
npm run open   # öffnet Xcode, dort iPad-Simulator wählen und ▶
```

Direkt starten ohne Xcode-Fenster (Simulator-Id mit `xcrun simctl list devices` suchen):

```bash
cd mobile/ios/App
xcodebuild -project App.xcodeproj -scheme App -destination 'platform=iOS Simulator,name=iPad Air 11-inch (M4)' -derivedDataPath build build
xcrun simctl install booted build/Build/Products/Debug-iphonesimulator/App.app && xcrun simctl launch booted de.studihelfer.app
```

Vorschau im Browser in iPad-Größe: In `.claude/launch.json` liefert der Eintrag `ipad-export` den Ordner `web/.next-export` lokal aus (zuerst `npm run web`).

## Hinweise

- Bundle-Id `de.studihelfer.app`, gleich wie die Mac-App. Lässt sich bis zum ersten Hochladen in App Store Connect noch ändern.
- App-Symbol: Bisher steht dort das Symbol aus der Capacitor-Vorlage. Für iOS braucht es ein quadratisches Bild ohne Transparenz, denn iOS rundet die Ecken selbst (`web/public/brand/logo-1024.png` hat freigestellte Ecken).
- Auf dem eigenen iPad lässt sich die App mit der kostenlosen Apple-ID testen, sie läuft dann 7 Tage. Für Tester über TestFlight und für den App Store braucht es das Apple Developer Program.
