# Ordo für iPad und iPhone

Capacitor-Hülle (Version 8.6.2) um die Oberfläche aus `web/`. Die Oberfläche wird als statischer Export gebaut (`ORDO_EXPORT=1`, siehe `web/next.config.ts`) und liegt dann in `ios/App/App/public`.

**Stand (2026-11-30):** Erster Schritt. Die Oberfläche läuft mit Beispieldaten, wie im Browser (`getDesktop()` ist `null`). Es gibt noch keine echten Daten, keinen ILIAS-Login und keine Dateien.

## Starten

Braucht **Xcode** (App Store), danach einmal `sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`.

```bash
cd mobile
npm install
npm run sync   # baut den Export und kopiert ihn ins iOS-Projekt
npm run open   # öffnet Xcode, dort iPad-Simulator wählen und ▶
```

Ohne Xcode zeigt eine Vorschau in iPad-Größe, wie es aussieht: In `.claude/launch.json` gibt es den Eintrag `ipad-export`, der `web/out` lokal ausliefert (zuerst `npm run web`).

## Hinweise

- Bundle-Id `de.studihelfer.app`, gleich wie die Mac-App. Lässt sich bis zum ersten Hochladen in App Store Connect noch ändern.
- App-Symbol: Bisher steht dort das Symbol aus der Capacitor-Vorlage. Für iOS braucht es ein quadratisches Bild ohne Transparenz, denn iOS rundet die Ecken selbst (`web/public/brand/logo-1024.png` hat freigestellte Ecken).
- Auf dem eigenen iPad lässt sich die App mit der kostenlosen Apple-ID testen, sie läuft dann 7 Tage. Für Tester über TestFlight und für den App Store braucht es das Apple Developer Program.
