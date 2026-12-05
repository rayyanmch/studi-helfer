# Launch: Formalitäten (Mikas Aufgabe)

**Stand 02.12.2026.** Rayyan hat Mika gebeten, sich um das Formale zu kümmern, damit Ordo bald mit Abo starten kann. Das hier ist eine Checkliste, **keine Rechtsberatung**. Vor dem Start mit einer Fachperson prüfen (siehe „Hilfe holen“).

Ergänzt `mobile/APPSTORE.md` (Abschnitt 13: Mail-Entwurf an die Uni, Abschnitt 14: offene Punkte). Diese Datei ging noch von einer **kostenlosen** App aus. Mit dem Abo (`docs/abo-modelle.md`: Basis 2,99 €, Plus 8,99 €) kommt der geschäftliche Teil dazu: Gewerbe, Steuern, Verträge, Zahlungen.

Haken setzen, wenn erledigt. Fragen an Rayyan unter „Nachrichten“ in `NOTIZEN.md`.

## 1. Zuerst zusammen entscheiden (Mika + Rayyan)

Davon hängt fast alles andere ab: Impressum, Apple-Konto, Bankkonto, Steuern.

- [x] **Rechtsform.** *Entschieden 02.12.2026 (Mika): Start als **GbR**, 50/50, Code und Name gehören der GbR; UG später, wenn viele zahlende Nutzer oder nennenswerter Gewinn.* Wer zu zweit ein Projekt mit Gewinnabsicht betreibt, ist automatisch eine **GbR**, auch ohne Vertrag. Also bewusst entscheiden:
  - **GbR:** formfrei, kein Startkapital, einfache Buchhaltung (Einnahmen-Überschuss-Rechnung). Aber beide haften **persönlich und unbegrenzt**, auch für Fehler des anderen.
  - **UG (haftungsbeschränkt):** Haftung nur mit dem Firmenvermögen. Dafür Notar und Handelsregister (einige hundert Euro), Bilanz, Jahresabschluss, mehr Aufwand.
  - **Einzelperson** (einer ist Anbieter, der andere bekommt per Vertrag einen Anteil): am einfachsten, aber rechtlich trägt einer alles.
  - Tendenz zum Prüfen: GbR mit schriftlichem Vertrag zum Start, UG, sobald nennenswert Geld fließt. Weil Ordo mit Uni-Logins und Mails zu tun hat, die Haftungsfrage bei der Beratung ausdrücklich ansprechen.
- [ ] **Wer hält das Apple-Konto?** Als **Organisation** braucht Apple eine eigene Rechtsperson und eine **D-U-N-S-Nummer** (bei der UG sicher möglich, ob eine GbR reicht, klären). Sonst meldet sich einer als **Einzelperson** an und ist gegenüber Apple allein Anbieter.
- [ ] **Wie zahlen Mac-Nutzer?** Mac App Store (Apple kassiert und führt die Umsatzsteuer ab) oder Verkauf über unsere Website. Bei der Website am besten über einen „Merchant of Record“ (z. B. Paddle), der die Umsatzsteuer in allen Ländern übernimmt. Direkt über Stripe wird die Steuer deutlich komplizierter.

## 2. Anmelden

- [ ] **Gewerbe anmelden** beim Gewerbeamt Köln (geht online, kleine Gebühr). App-Abos verkaufen ist Gewerbe, nicht freiberuflich. Bei einer GbR meldet **jeder Gesellschafter** an. Danach kommt automatisch Post von IHK (bei kleinem Gewinn meist beitragsfrei) und Finanzamt.
- [ ] **Fragebogen zur steuerlichen Erfassung** über ELSTER, innerhalb eines Monats nach Beginn → Steuernummer. Darin:
  - **Kleinunternehmerregelung** (§ 19 UStG): keine Umsatzsteuer ausweisen, solange der Umsatz im Vorjahr höchstens 25.000 € und im laufenden Jahr höchstens 100.000 € beträgt. Für den Anfang wahrscheinlich sinnvoll, mit der Beratung abstimmen.
  - Gewerbesteuer fällt bei GbR und Einzelperson erst ab 24.500 € Gewinn im Jahr an (Freibetrag).
- [ ] **Steuer bei App-Store-Erlösen** klären lassen: Apple verkauft im eigenen Namen und führt die Umsatzsteuer der Käufer ab. Wir rechnen gegenüber Apple ab (Firma in Irland).
- [ ] **Geschäftskonto** eröffnen (bei GbR/UG auf die Gesellschaft).
- [ ] **Belege ab jetzt sammeln:** Apple-Mitgliedschaft, Supabase, KI-Kosten, Domain. Kosten vor dem Start sind später absetzbar.
- [ ] **Krankenkasse und ggf. BAföG** (beide): Gewinn aus Ordo zählt als Einkommen. Bei der Familienversicherung und beim BAföG gibt es Grenzen, vorher nachfragen.
- [ ] **Domain und E-Mail-Adresse** auf eigener Domain (braucht Apple bei Organisationen, die Website und das Impressum sowieso).

## 3. Apple

Ablauf steht in `mobile/APPSTORE.md` Abschnitt 1. Neu durch das Abo:

- [ ] Vereinbarung für **bezahlte Apps** in App Store Connect annehmen, Bankkonto und Steuerformulare (für die USA: W-8BEN bzw. W-8BEN-E) eintragen.
- [ ] **EU-Händlerstatus (Digital Services Act): mit Abo „ja“.** Apple zeigt dann in der EU **Anschrift, Telefon und E-Mail** auf der Produktseite. Einzelpersonen dürfen statt der Wohnadresse ein Postfach angeben, das Impressum braucht trotzdem eine echte Anschrift.
- [ ] Bei Abos verlangt Apple einen Link zu **Nutzungsbedingungen** (Apples Standard-EULA reicht) und zur **Datenschutzerklärung**, in der App und im App-Store-Eintrag.

## 4. Verträge und Rechte

- [ ] **Vertrag zwischen Mika und Rayyan** (auch bei GbR schriftlich; schon fest: 50/50, Code und Name gehören der GbR): Anteile und Gewinnverteilung, wem Code, Name „Ordo“ und Logo gehören (am besten der Gesellschaft), wer was entscheiden darf, Kosten, was beim Ausstieg eines von beiden passiert.
- [ ] **Marke „Ordo“:** Register von DPMA, EUIPO und WIPO durchsuchen (Klassen 9 Software, 41/42). Im App Store gibt es schon Apps mit „Ordo“ im Namen. Bei Konflikt lieber vor dem Start umbenennen. Eigene Anmeldung beim DPMA kostet online 290 € für bis zu drei Klassen.
- [ ] **Uni Köln:** Stellungnahme zu ILIAS-Zugriff und Namensnennung einholen (Mail-Entwurf in `mobile/APPSTORE.md` Abschnitt 13). **Vor dem ersten bezahlten Abo**, weil Geld die Lage ändert. Für jede weitere Uni (auch Moodle-Unis) gilt dasselbe.
- [ ] **Datenquellen, die bei kommerzieller Nutzung etwas brauchen:**
  - Speiseplan: **schriftliche Erlaubnis** vom Kölner Studierendenwerk, in Kopie CloudMensa (Mail-Entwurf in `mobile/APPSTORE.md` Abschnitt 13). Stand 05.12.: Ordo liest die nicht dokumentierte Schnittstelle von CloudMensa (Deutsche Hochschulwerbung und -vertriebs GmbH, Siegen; keine Nutzungsbedingungen, keine öffentliche API). Gerichte und Preise sind Fakten (eher geringes Risiko), die **Fotos sind geschützt** (§ 72 UrhG) und das größte Risiko. Ohne Erlaubnis zum bezahlten Start die Fotos ausschalten. OpenMensa ist keine Alternative: Der Kölner Feed liest dieselbe Schnittstelle (Freiwilligen-Projekt).
  - ~~Wetter~~ erledigt 05.12.: Bright Sky mit Daten des Deutschen Wetterdienstes (frei, auch kommerziell, CC BY 4.0).
  - ~~Karte~~ erledigt 05.12.: eigene Kartendatei in der App (OpenStreetMap über Protomaps, ODbL), Orte aus mitgelieferter Liste.
  - Gmail: Für alle Nutzer braucht die Google-Anmeldung Googles Prüfung (heute Testmodus, höchstens 100 Testnutzer). Bei Gmail-Zugriff gelten strenge Regeln; ob zusätzlich ein kostenpflichtiges Sicherheitsgutachten nötig ist, hängt davon ab, ob Mail-Daten über einen Server laufen (bei Ordo nicht). Bei Google klären oder Gmail zum Start weglassen.

## 5. Rechtstexte

Entwürfe gibt es schon (`site/src/app/(en)/imprint`, `privacy`, `site/src/app/(de)/de/impressum`, `datenschutz`, Platzhalter `[DOMAIN]` usw.).

- [ ] **Impressum** mit ladungsfähiger Anschrift (kein Postfach), bei GbR beide Gesellschafter, bei UG Registernummer.
- [ ] **Datenschutzerklärung erweitern** um: Ordo-Konto und Abgleich (Supabase), Zahlungen (Apple, ggf. RevenueCat, ggf. Paddle), KI-Anbieter (Anthropic, ggf. OpenAI), Mail-Versand, Nutzungsstatistik (`docs/telemetry.md`).
- [ ] **Auftragsverarbeitungsverträge** mit allen Diensten, die Nutzerdaten verarbeiten: Supabase, Anthropic, ggf. OpenAI, RevenueCat, Mail-Dienst, Website-Hoster.
- [ ] **Verkauf über die eigene Website** (falls Entscheidung 1.3 so ausfällt): AGB, Widerrufsbelehrung, Kündigungsknopf für Abos („Verträge hier kündigen“, Pflicht seit 2022), Preisangaben.
- [ ] **KI-Hinweis:** In der App klar zeigen, dass Lernzettel und Karten von KI erstellt sind. Transparenzpflichten der KI-Verordnung bei der Beratung kurz ansprechen.
- [ ] Alles von einer **Fachperson für IT-Recht** prüfen lassen (eine Erstberatung reicht für den Anfang).

## Hilfe holen

- **Gateway**, der Gründungsservice der Uni Köln: kostenlose Beratung für Studierende, hilft auch bei Rechtsform und Finanzierung.
- **IHK Köln**, Gründungsberatung: kostenlos, Fragen zu Gewerbe und Steuern.
- **Steuerberater:** ein Erstgespräch zu Rechtsform, Kleinunternehmerregelung und App-Store-Erlösen.
