# Ordo im App Store (iPad): Anleitung, Texte, Recht

**Stand: Entwurf vom 30.11.2026.** Alles hier ist ein sorgfältig recherchierter Entwurf, **keine Rechtsberatung**. Vor dem Einreichen prüfen; Datenschutzerklärung, Impressum und die Frage „dürfen wir ILIAS so nutzen“ sollte eine fachkundige Person (IT-/Datenschutzrecht) ansehen. Quellen stehen am Ende.

Version 1 erscheint **nur fürs iPad** (`TARGETED_DEVICE_FAMILY = 2` ist gesetzt). iPhone folgt später.

Platzhalter, die überall ersetzt werden müssen: `[NAME]`, `[ANSCHRIFT]`, `[E-MAIL]`, `[TELEFON]`, `[HOSTER]`, `[ANZAHL]`, `[DATUM]`, `[DOMAIN]`. Suchen:

```bash
grep -rnoE "\[(NAME|ANSCHRIFT|E-MAIL|TELEFON|HOSTER|ANZAHL|DATUM|DOMAIN)\]" site/src mobile/APPSTORE.md
```

---

## 0. Reihenfolge auf einen Blick

1. **Uni anfragen** (dauert am längsten): Erlaubnis bzw. Stellungnahme zur Nutzung von ILIAS durch die App, am besten mit Prüf-Konto für Apple (Entwurf der Mail in Abschnitt 13).
2. **Mit Mika klären**, wer Anbieter ist (Rechtsform, schriftliche Absprache), dann **Apple Developer Program** beitreten (Abschnitt 1).
3. **Website veröffentlichen** mit Datenschutz und Impressum, Platzhalter ersetzen (Abschnitt 12).
4. **In der App nachziehen** (andere Agenten, Abschnitt 14): Demo-Modus, Link zur Datenschutzerklärung, Quellenangaben/Lizenzen, Punkte im Datenschutz-Manifest und bei der Exportkontrolle.
5. **Archiv bauen, hochladen, TestFlight intern** (Abschnitte 2–4).
6. **TestFlight extern** mit ein paar Kommilitonen (Beta-Prüfung durch Apple).
7. **App Store Connect ausfüllen und einreichen** (Abschnitte 5–11).

---

## 1. Apple Developer Program

### Einzelperson oder Organisation

| | Einzelperson | Organisation |
|---|---|---|
| Kosten | 99 USD pro Jahr (wird in Landeswährung angezeigt) | gleich |
| Voraussetzung | volljährig, Apple-Account mit Zwei-Faktor-Anmeldung, echter Name, Anschrift (kein Postfach) | Rechtsträger, der Verträge schließen kann (keine Geschäftsbezeichnung, kein „DBA“), **D-U-N-S-Nummer**, öffentliche Website auf eigener Domain, E-Mail-Adresse dieser Domain, Person mit Vertretungsmacht |
| Im App Store als Anbieter zu sehen | **dein bürgerlicher Name** | Name der Organisation |
| Dauer | meist schnell | D-U-N-S bis ca. 5 Werktage, dann Prüfung durch Apple |

**Empfehlung für den Anfang:** Rayyan meldet sich als **Einzelperson** an (schnell, keine D-U-N-S-Nummer). Vorher mit Mika **schriftlich** festhalten, wem die App gehört und wer was darf, denn rechtlich ist dann Rayyan allein der Anbieter gegenüber Apple. Wichtig: Wer zu zweit ein gemeinsames Projekt betreibt, bildet unter Umständen ohne weiteres eine GbR. Das sollte bewusst entschieden werden (Abschnitt 14).

Später geht ein Wechsel: Eine Einzelmitgliedschaft lässt sich in eine Organisation umwandeln, und Apps lassen sich zwischen Konten übertragen. Ob Apple eine GbR als Organisation annimmt, vorher mit Apple bzw. D&B klären; eine UG (haftungsbeschränkt) wäre der sichere Weg, kostet aber Geld und Zeit.

Mika: In App Store Connect unter „Benutzer und Zugriff“ einladen (z. B. Rolle „App-Manager“), damit er TestFlight, Texte und Bildschirmfotos pflegen kann. Zertifikate und Vereinbarungen bleiben beim Kontoinhaber. Beim Einrichten prüfen, welche Rollen bei einer Einzelmitgliedschaft zur Verfügung stehen.

Anmeldung: <https://developer.apple.com/programs/enroll/>

### EU-Händlerstatus (Digital Services Act)

Beim ersten Einreichen fragt App Store Connect, ob du in der EU **Händler** („Trader“) bist. Das musst du **selbst einschätzen**; Apple entscheidet es nicht.

- Händler ist, wer für Zwecke seines Gewerbes, Geschäfts oder Berufs handelt. Anzeichen laut Apple: Einnahmen (Kaufpreis, In-App-Käufe, Werbung), Werbung für die App als Geschäft, Umsatzsteuer-Nummer, Entwicklung im beruflichen Rahmen. Wer eine App als Hobby ohne Absicht zur Vermarktung anbietet, ist eher kein Händler.
- **Ordo heute:** kostenlos, keine Werbung, keine Käufe, Studienprojekt → spricht eher für **„kein Händler“**. Sobald Geld ins Spiel kommt (Abo, Uni-Lizenz, Werbung) oder eine Firma gegründet wird: **Händler**.
- **Wenn Händler:** Apple zeigt auf der Produktseite in allen 27 EU-Ländern **Anschrift, Telefonnummer und E-Mail-Adresse** an. Einzelpersonen dürfen statt der Wohnanschrift ein Postfach angeben (mit Nachweis). Telefon und E-Mail werden per Code bestätigt, dazu ein aktuelles Dokument mit Name und Anschrift. Das betrifft nur die Anzeige, nicht die Mitgliedsdaten.
- **Wenn kein Händler:** Es wird nichts angezeigt; EU-Kunden sehen den Hinweis, dass Verbraucherrechte für Verträge mit dir nicht gelten. Die App ist trotzdem in der EU erhältlich.
- Achtung: Das Impressum auf der Website (§ 5 DDG) braucht eine **ladungsfähige Anschrift**, ein Postfach reicht dort nicht.

### Nach der Anmeldung

- In App Store Connect unter „Geschäft“ bzw. „Vereinbarungen“ die aktuelle Programmlizenz annehmen. Für eine **kostenlose** App ohne Käufe ist keine Vereinbarung für bezahlte Apps, kein Bankkonto und keine Steuerangabe nötig.

---

## 2. App-ID, Signierung, Version

1. **Bundle-Id registrieren:** developer.apple.com → Certificates, Identifiers & Profiles → Identifiers → „+“ → App IDs → App → Beschreibung „Ordo“, **Explicit** `de.studihelfer.app`. Zusätzliche Capabilities braucht die App nach jetzigem Stand nicht (Mitteilungen sind lokal, kein Push; der Schlüsselbund geht ohne Freigabe; Hintergrund-Abruf steht in der `Info.plist`). Xcode legt die ID bei automatischer Signierung auch selbst an.
   - Die Mac-App (Electron, Download über GitHub) nutzt dieselbe Id, braucht aber keine App-ID bei Apple. Kommt sie später in den Mac App Store, kann sie mit derselben Id zum selben Eintrag gehören („Universal Purchase“).
   - Die Id lässt sich nur bis zum ersten Hochladen ändern.
2. **Xcode:** `mobile/ios/App/App.xcodeproj` öffnen (`npm run open` in `mobile/`) → Ziel „App“ → „Signing & Capabilities“ → **Team** wählen. „Automatically manage signing“ bleibt an (`CODE_SIGN_STYLE = Automatic`). Xcode schreibt dabei `DEVELOPMENT_TEAM` ins Projekt; diese Änderung gehört zu `mobile/ios` und wird von dort committet.
3. **Version:** `MARKETING_VERSION = 1.0`, `CURRENT_PROJECT_VERSION = 1`. Jeder Upload braucht eine höhere Build-Nummer (Xcode kann das beim Verteilen selbst hochzählen).
4. **App-Symbol:** 1024 × 1024, **ohne Transparenz** (iOS rundet selbst). Vor dem ersten Upload kontrollieren, dass das Symbol im Asset-Katalog keinen Alphakanal hat.
5. Apple verlangt seit 28.04.2026 Builds mit **Xcode 26 oder neuer** (iPadOS-26-SDK). Auf diesem Mac ist Xcode 27.2 installiert, das passt.

---

## 3. Archiv bauen und hochladen

```bash
# einmalig bzw. wenn sich die Python-Pakete ändern (braucht services/ilias-sync/.venv, sonst zuerst services/ilias-sync/setup.sh)
bash mobile/scripts/python-deps.sh

cd mobile
npm install
npm run sync     # baut den statischen Export der Oberfläche und kopiert ihn ins iOS-Projekt
npm run open     # Xcode
```

In Xcode: Schema **App**, Ziel **Any iOS Device (arm64)** → **Product → Archive**. Danach öffnet sich der Organizer → **Distribute App** → **App Store Connect** (bzw. „TestFlight & App Store“) → **Upload**. Nach 5–30 Minuten erscheint der Build in App Store Connect unter TestFlight.

**Meldungen, mit denen zu rechnen ist:**

- **Fehlende Begründung im Datenschutz-Manifest (ITMS-91053, „Missing API declaration“):** Das eingebettete Python ruft `statfs`/`fstatfs` auf (geprüft mit `nm` am `Python.framework`). Das gehört zur Kategorie **Speicherplatz** (`NSPrivacyAccessedAPICategoryDiskSpace`), die in `mobile/ios/App/App/PrivacyInfo.xcprivacy` noch fehlt. Dateizeitstempel (`stat`), Systemlaufzeit (`mach_absolute_time`) und UserDefaults sind schon eingetragen. Vor dem Upload ergänzen (Agent für `mobile/ios`); passende Begründung aus Apples Liste wählen, z. B. `E174.1` (prüfen, ob genug Platz zum Schreiben von Dateien da ist), wenn das zutrifft.
- **Exportkontrolle:** siehe Abschnitt 9, bevor der erste Build an TestFlight geht.

---

## 4. TestFlight

- **Intern:** bis zu 100 Personen, die in App Store Connect eingeladen sind (Rayyan, Mika). Keine Prüfung durch Apple, Builds sind nach der Verarbeitung sofort da.
- **Extern:** bis zu 10.000 Personen per E-Mail oder **öffentlichem Link**. Der erste Build jeder Version geht durch die **Beta-Prüfung** von Apple (meist 1–2 Tage). Dafür in „Testinformationen“ ausfüllen: Beschreibung des Tests, Feedback-E-Mail, Datenschutz-URL, Kontakt und **Anmeldedaten bzw. Demo-Hinweis** (gleicher Text wie in Abschnitt 10).
- Builds laufen nach **90 Tagen** ab.
- Tester melden sich mit ihrem eigenen Uni-Konto an. Hinweis an Tester: Absturzberichte und Feedback, das sie über TestFlight schicken, sehen wir (steht so in der Datenschutzerklärung).
- Vorschlag Testtext (EN): „Thanks for testing Ordo on iPad. Please try: sign in, pick your courses, wait for the first download, check deadlines and reminders, connect your uni mail. Send feedback with a screenshot (take a screenshot, then tap Share Beta Feedback).“

---

## 5. App Store Connect ausfüllen

**Neue App** (Apps → „+“): Plattform iOS, Name (Abschnitt 6), Hauptsprache **Englisch (USA)** (die App ist englisch), Bundle-Id `de.studihelfer.app`, SKU z. B. `ordo-ipad`, Benutzerzugriff „Vollständig“. Danach Lokalisierung **Deutsch** hinzufügen.

**App-Informationen**
- Name, Untertitel (je Sprache), Datenschutz-URL (je Sprache): EN `https://[DOMAIN]/privacy`, DE `https://[DOMAIN]/de/datenschutz`
- Kategorie: primär **Bildung** (Education), sekundär **Produktivität** (Productivity)
- **Inhaltsrechte:** „Enthält, zeigt oder greift die App auf Inhalte Dritter zu?“ → **Ja** (Kursdateien aus ILIAS, Mails, Speiseplan, Karte, Wetter). Danach muss bestätigt werden, dass die nötigen Rechte vorliegen. **Diese Frage erst beantworten, wenn die Rückmeldung der Uni da ist** (Abschnitt 10, Richtlinie 5.2.2).
- Altersfreigabe: Abschnitt 8
- Lizenzvertrag: Apple-Standard-EULA

**Preise und Verfügbarkeit**
- Preis: **kostenlos**
- Verfügbarkeit: Vorschlag **nur Deutschland** für Version 1 (Ordo kann nur die Uni Köln; außerdem entfällt so die französische Verschlüsselungs-Erklärung, Abschnitt 9).
- „iPhone- und iPad-Apps auf Mac mit Apple Chip“: Vorschlag **aus** (es gibt die eigene Mac-App, und Dateien/Hintergrund-Abruf sind auf dem Mac nicht getestet). „Apple Vision Pro“: **aus**.

**App-Datenschutz:** Abschnitt 7.

**Version 1.0 (iPad)**
- Bildschirmfotos 13-Zoll-iPad (Abschnitt 11)
- Werbetext, Beschreibung, Schlüsselwörter (Abschnitt 6)
- Support-URL: EN `https://[DOMAIN]/imprint#contact`, DE `https://[DOMAIN]/de/impressum#kontakt` (Kontakt mit E-Mail genügt laut Richtlinie 1.5; eine eigene Hilfeseite wäre schöner)
- Marketing-URL (optional): `https://[DOMAIN]/` bzw. `https://[DOMAIN]/de`
- Copyright: `2026 [NAME]`
- Informationen für die App-Prüfung: Kontakt `[NAME]`, `[TELEFON]`, `[E-MAIL]`; „Anmeldung erforderlich“ **an**; Anmeldedaten bzw. Notiz siehe Abschnitt 10; ggf. Anhang (Stellungnahme der Uni, Bildschirmvideo der echten Anmeldung)
- Veröffentlichung: **manuell** nach Freigabe (dann entscheidet ihr den Zeitpunkt)

---

## 6. Texte für den App-Store-Eintrag

Längen geprüft (Name/Untertitel max. 30 Zeichen, Werbetext max. 170, Beschreibung max. 4000, Schlüsselwörter max. 100). Name und Untertitel werden von der Suche schon erfasst, deshalb stehen ihre Wörter nicht noch einmal in den Schlüsselwörtern.

### Name

| | Text | Zeichen |
|---|---|---|
| EN | `Ordo: Uni, sorted` | 17 |
| DE | `Ordo: Uni, sortiert` | 19 |

Ein App-Name muss im App Store eindeutig sein. „Ordo“ allein ist sehr wahrscheinlich belegt (es gibt u. a. eine Kalender-/To-do-App „Shared Calendar & To-Do – Ordo“), daher der Zusatz. Siehe auch Markenprüfung in Abschnitt 14.

### Untertitel

| | Text | Zeichen |
|---|---|---|
| EN | `Your courses, files, deadlines` | 30 |
| DE | `Kurse, Dateien und Fristen` | 26 |

Alternative mit Suchwort: EN `Files and deadlines from ILIAS` (30), DE `Dateien und Fristen aus ILIAS` (29). „ILIAS“ ist der Name einer fremden Software; im Untertitel nur beschreibend, nicht als würde Ordo dazugehören (Richtlinien 2.3.7, 5.2.1). Die Variante ohne „ILIAS“ ist die vorsichtigere.

### Werbetext (kann jederzeit ohne neue Version geändert werden)

EN (166 Zeichen):
```
New slides land in a folder on your iPad, deadlines and exams land in your week, and your uni mail sits right next to them. For students at the University of Cologne.
```

DE (161 Zeichen):
```
Neue Folien landen in einem Ordner auf deinem iPad, Fristen und Klausuren in deiner Woche, und deine Uni-Mail liegt gleich daneben. Für Studierende der Uni Köln.
```

### Beschreibung

Nur Funktionen, die die iPad-Fassung 1.0 hat (kein Study, keine KI, kein Google). Vor dem Einreichen gegen die fertige App prüfen.

EN (ca. 2.190 Zeichen):
```
Ordo keeps your semester in order. Sign in once with your University of Cologne account, tap your courses, and Ordo takes care of the rest.

YOUR FILES, SORTED
• New slides, exercise sheets and solutions from ILIAS land in a folder on your iPad, one folder per course. Lecture, exercise and your tutorial group become one course.
• Find everything in the Files app under On My iPad › Ordo, preview it in Ordo, or share it to your note-taking app.
• “New” shows what arrived since you last looked.

DEADLINES AND EXAMS IN YOUR WEEK
• Ordo reads your ILIAS calendar and your exercise sheets and puts submission deadlines and exam dates into your week. Every date shows where it was found.
• Lecture and tutorial times come from the course slides. Pick your tutorial group and it appears in your calendar.
• Add your own events, hide what you don't need, tick off what you've handed in.
• A reminder the evening before a deadline and three hours before. A week before each exam and the day before.

YOUR UNI MAIL
• Read and answer your University of Cologne email in Ordo, with the same login. No extra password.
• If a mail says a class is cancelled or moved, Ordo shows a hint right at that class.

TODAY
• One page for your day: your classes, the next deadline, the weather in Cologne and new mail.

CAMPUS
• Mensa: this week's menus from the Kölner Studierendenwerk, with prices and vegan and vegetarian filters.
• Places: libraries and canteens around campus on a map, with opening hours and what's open now.
• Progress: how much material each course has this week, and which weeks you have covered before the exam.

PRIVATE BY DESIGN
• Your password stays in your iPad's Keychain and is only sent to the University of Cologne.
• Files, deadlines and mail stay on your iPad. Deadlines are found with simple rules on your iPad, not by AI.
• No account with us, no ads, no tracking.

GOOD TO KNOW
• Ordo currently works with the ILIAS of the University of Cologne.
• iPadOS decides when Ordo may check for new files in the background.
• Ordo is an independent project by two students in Cologne. It is not an official app of the University of Cologne.
```

DE (ca. 2.390 Zeichen):
```
Ordo bringt Ordnung in dein Semester. Einmal mit deinem Uni-Köln-Konto anmelden, Kurse antippen, den Rest erledigt Ordo.

DEINE DATEIEN, SORTIERT
• Neue Folien, Übungsblätter und Lösungen aus ILIAS landen in einem Ordner auf deinem iPad, ein Ordner pro Kurs. Vorlesung, Übung und deine Übungsgruppe werden zu einem Kurs.
• Alles findest du in der Dateien-App unter „Auf meinem iPad › Ordo“, als Vorschau in Ordo oder per Teilen in deiner Notiz-App.
• „New“ zeigt, was seit deinem letzten Blick dazugekommen ist.

FRISTEN UND KLAUSUREN IN DEINER WOCHE
• Ordo liest deinen ILIAS-Kalender und deine Übungsblätter und trägt Abgabefristen und Klausurtermine in deine Woche ein. Bei jedem Termin steht, wo er gefunden wurde.
• Vorlesungs- und Übungszeiten kommen aus den Folien des Kurses. Wähl deine Übungsgruppe, dann steht sie in deinem Kalender.
• Eigene Termine eintragen, Unnötiges ausblenden, Abgegebenes abhaken.
• Erinnerung am Abend vor einer Abgabe und drei Stunden vorher. Eine Woche vor jeder Klausur und am Tag davor.

DEINE UNI-MAIL
• Lies und beantworte deine Mails der Uni Köln direkt in Ordo, mit derselben Anmeldung. Kein zweites Passwort.
• Steht in einer Mail, dass ein Termin ausfällt oder verlegt wird, zeigt Ordo das direkt am Termin.

HEUTE
• Eine Seite für deinen Tag: deine Veranstaltungen, die nächste Abgabe, das Wetter in Köln und neue Mails.

CAMPUS
• Mensa: Speisepläne der Woche vom Kölner Studierendenwerk, mit Preisen und Filter für vegan und vegetarisch.
• Places: Bibliotheken und Mensen rund um den Campus auf einer Karte, mit Öffnungszeiten und was gerade offen ist.
• Progress: wie viel Stoff jeder Kurs diese Woche hat und welche Wochen du bis zur Klausur schon nachbereitet hast.

PRIVAT VON ANFANG AN
• Dein Passwort bleibt im Schlüsselbund deines iPads und geht nur an die Universität zu Köln.
• Dateien, Fristen und Mails bleiben auf deinem iPad. Fristen findet Ordo mit einfachen Regeln auf dem iPad, nicht per KI.
• Kein Konto bei uns, keine Werbung, kein Tracking.

GUT ZU WISSEN
• Ordo funktioniert derzeit mit dem ILIAS der Universität zu Köln.
• Die App ist englisch.
• Wann Ordo im Hintergrund nach neuen Dateien suchen darf, entscheidet iPadOS.
• Ordo ist ein unabhängiges Projekt von zwei Studierenden in Köln und keine offizielle App der Universität zu Köln.
```

### Schlüsselwörter (durch Komma, ohne Leerzeichen)

EN (97 Zeichen):
```
ilias,cologne,koeln,student,deadline,exam,lecture,timetable,mensa,semester,course,homework,campus
```

DE (94 Zeichen, 96 Byte):
```
ilias,köln,studium,abgabe,klausur,vorlesung,stundenplan,mensa,semester,kurs,übungsblatt,campus
```

Vorsicht: „ilias“ und „köln/cologne“ beschreiben, wofür die App ist, sind aber fremde Namen (Richtlinie 2.3.7: keine fremden Marken, um die Suche zu beeinflussen). Lehnt Apple das ab, die beiden Wörter durch `study,files` bzw. `dateien,uni-mail` ersetzen.

### Copyright

```
2026 [NAME]
```

---

## 7. App-Datenschutz („App Privacy“)

**Antwort: „Nein, wir erheben keine Daten mit dieser App“ → Anzeige „Keine Daten erfasst“ (Data Not Collected).** Zusätzlich die Datenschutz-URL eintragen.

Begründung (für euch und falls Apple fragt):

- Apple definiert „erheben“ (collect) als Übertragen von Daten vom Gerät, **sodass ihr oder eure Drittanbieter-Partner darauf länger zugreifen können**, als für die Anfrage in Echtzeit nötig ist. Partner meint Analyse-, Werbe- und SDK-Anbieter, deren Code ihr einbaut. Ordo hat keinen eigenen Server, keine Analyse, keine Werbung, kein SDK eines Dritten mit Datenübertragung.
- Daten, die **nur auf dem Gerät** verarbeitet werden, gelten ausdrücklich nicht als erhoben. Das gilt für Dateien, Fristen, Stundenplan, eigene Termine, Einstellungen und den Mail-Zwischenspeicher.
- Kennung und Passwort gehen nur an die Universität zu Köln (ILIAS, Uni-Postfach), so wie bei einem Browser oder einer Mail-App. Die Uni ist der Dienst der Nutzerin bzw. des Nutzers, nicht euer Partner; ihr habt keinen Zugriff.
- Speiseplan (CloudMensa), Wetter (Bright Sky, Daten des DWD): Es gehen nur Anfragen ohne Personenbezug raus (Mensa und Zeitraum, feste Koordinaten der Uni). Karte und Lernorte sind seit 05.12. in die App eingebaut (keine Abrufe). Die IP-Adresse wird von euch nicht gespeichert; Apple: Eine IP-Adresse, die bei einem Aufruf mitgeht und nicht gespeichert wird, muss nicht angegeben werden.
- Daten, die **Apple** erhebt (Absturzberichte und Statistik bei Einwilligung der Nutzer, TestFlight), müsst ihr laut Apple nicht angeben.
- Graubereich, ehrlich: Apple schreibt bei In-App-Nachrichten „E-Mails oder Textnachrichten angeben“. Das zielt auf Apps, die Nachrichten über eigene Server laufen lassen. Bei Ordo laufen Mails nur zwischen Gerät und Mailserver der Uni. „Keine Daten erfasst“ ist daher vertretbar; fragt Apple nach, so erklären.
- Das Datenschutz-Manifest (`PrivacyInfo.xcprivacy`) sagt dasselbe: kein Tracking, keine erhobenen Datentypen. Ergänzung Speicherplatz siehe Abschnitt 3.

**Tracking:** keins → kein App-Tracking-Transparency-Dialog nötig.

---

## 8. Altersfreigabe (Fragebogen in App Store Connect)

| Bereich | Antwort |
|---|---|
| In-App-Steuerung: Kindersicherung, Altersnachweis | Nein, Nein |
| Fähigkeiten: Uneingeschränkter Webzugriff | **Nein** (Links wie „Open in ILIAS“ öffnen Safari, es gibt keinen Browser in der App) |
| Nutzergenerierte Inhalte, Social Media | Nein |
| **Nachrichten und Chat** | **Ja**: Mit dem Uni-Postfach können Nutzer einander E-Mails schreiben. Ergibt laut Apple für sich **4+** (in Brasilien A12). |
| Geteilter Standort, Werbung | Nein, Nein |
| Reife Themen, Medizin/Wellness, Sexualität/Nacktheit, Gewalt | jeweils „Keine“ |
| Glücksspiel, simuliertes Glücksspiel, Wettbewerbe, Lootboxen | Nein |
| „Für Kinder gemacht“ | Nein |

Erwartetes Ergebnis: **4+**. (Wer Mail nicht als „Chat“ wertet, kann Nein antworten; Ja ist die ehrlichere Antwort und ändert die Einstufung nicht.)

---

## 9. Exportkontrolle (Verschlüsselung)

**Befund (wichtig, erledigt: Schlüssel entfernt):** In `Info.plist` stand `ITSAppUsesNonExemptEncryption = NO`. Das passt laut Apple, wenn die App **nur die Verschlüsselung des Betriebssystems** nutzt (z. B. HTTPS über `URLSession`). Ordo enthält aber im eingebetteten Python ein **eigenes OpenSSL** (im `_ssl`-Modul fest eingebaut, Version 3.5.9, geprüft am `Python.xcframework`). Darüber laufen die Anmeldung bei ILIAS, die Downloads und das Uni-Postfach (IMAP/SMTP mit TLS). Die WebView (Mensa, Wetter) nutzt dagegen die Verschlüsselung von iOS.

Laut Apples Tabelle gilt für „Industriestandard-Algorithmus, nicht vom Apple-Betriebssystem bereitgestellt“: **französische Verschlüsselungs-Erklärung hochladen, aber nur bei Vertrieb in Frankreich.** Eine US-Klassifizierung (CCATS) ist nur bei eigenen, nicht standardisierten Verfahren nötig, was bei Ordo nicht der Fall ist. Die meisten jährlichen Selbstklassifizierungs-Berichte an die US-Behörde BIS sind seit einer Regeländerung im März 2021 entfallen; Apples Dokumentation erwähnt sie trotzdem noch („might be required“).

**Empfehlung:**
1. Version 1 **nur in Deutschland** anbieten (Abschnitt 5). Dann ist keine Dokumentation nötig.
2. Für den **ersten Upload** den Schlüssel `ITSAppUsesNonExemptEncryption` aus der `Info.plist` **entfernen** (Datei gehört zu `mobile/ios`, Agent dort), damit App Store Connect die Fragen stellt, und ehrlich antworten:
   - Art der Verschlüsselung: **„Standardverschlüsselungsalgorithmen anstelle von oder zusätzlich zur Verschlüsselung im Apple-Betriebssystem“** (OpenSSL in Python, nur für HTTPS/TLS zu ILIAS und zum Mailserver).
   - Vertrieb in Frankreich: **Nein**.
3. Ergibt das „keine Dokumentation erforderlich“, kann der Schlüssel danach passend gesetzt werden, damit die Frage nicht bei jedem Build kommt.
4. Soll Ordo später EU-weit inkl. Frankreich erscheinen: französische Erklärung bei der ANSSI vorbereiten.

Im Zweifel bei Apple nachfragen oder eine fachkundige Person fragen; dies ist keine Rechtsauskunft.

---

## 10. Hinweise für die App-Prüfung

### Warum ein Demo-Modus nötig ist

Apple verlangt bei Apps mit Anmeldung ein **funktionierendes Demo-Konto**. Nur wenn das aus rechtlichen oder Sicherheitsgründen nicht geht, ist ein **eingebauter Demo-Modus** erlaubt, und zwar **mit vorheriger Zustimmung von Apple** (Richtlinie 2.1). Uni-Konten bekommen nur eingeschriebene Studierende, und die ILIAS-Nutzungsvereinbarung der Uni verbietet die Weitergabe der Zugangsdaten an Dritte. Deshalb:

- **Beste Lösung:** Die Uni (CompetenceCenter E-Learning) richtet ein **Prüf-Konto** mit einem Beispielkurs ein. Dann gibt es ein echtes Demo-Konto, und gleichzeitig ist die Erlaubnis der Uni dokumentiert (Abschnitt 13).
- **Sonst:** Demo-Modus „Look around with sample data“ auf dem Anmeldebildschirm (zeigt die ganze App mit Beispieldaten, ohne Anmeldung) **und** vor dem Einreichen über das Kontaktformular von App Review (<https://developer.apple.com/contact/app-store/>) um Zustimmung bitten. Ein kurzes Bildschirmvideo der echten Anmeldung mit eigenem Konto (Passwort nicht sichtbar) als Link in den Notizen hilft zusätzlich.
- Der Demo-Modus muss **alle Funktionen** zeigen und darf keine echten Personen oder Marken enthalten. In den heutigen Beispieldaten (`web/src/lib/mail-data.ts`, `mock-data.ts`) stehen Absender mit `@uni-koeln.de`-Adressen und gängigen Nachnamen, „DHL“ und ein Gmail-Postfach: für den Demo-Modus durch eindeutig erfundene Namen und `example.org` ersetzen, Gmail auf dem iPad weglassen.

### Text für „Notes“ (Informationen für die App-Prüfung), Englisch

Variante A gilt mit Prüf-Konto der Uni, Variante B ohne. Platzhalter ersetzen, Nichtzutreffendes löschen.

```
ABOUT ORDO
Ordo is a free study organizer for students of the University of Cologne (Universität zu Köln), Germany. Students sign in with their own university account to ILIAS, the university's official learning management system (https://www.ilias.uni-koeln.de). Ordo downloads the student's own course files into the app's Documents folder (visible in the Files app under On My iPad › Ordo › Uni), finds submission deadlines and exam dates in the student's ILIAS calendar and exercise sheets using on-device rules, and reminds the student with local notifications. Optionally, students can read and answer their university email (standard IMAP/SMTP with the same university account).

SIGN-IN
[A] The university's e-learning team has provided a review account with a sample course:
    Username: [USERNAME]   Password: [PASSWORD]
    Sign in, select the course "[KURSNAME]", tap "Get courses" and wait about a minute for the first download.
[B] University accounts are issued only to enrolled students, and the university's ILIAS terms of use do not allow sharing credentials with third parties, so we cannot provide a demo account. Ordo has a built-in demo mode: on the sign-in screen, tap "Look around with sample data". It shows the complete app with sample data (courses, files, deadlines, timetable, mail, canteen menu, places) without signing in; "Sign in" at the bottom leads back to the sign-in screen. We asked App Review for approval of the demo mode on [DATUM]. A screen recording of the real sign-in and first download with a student account: [LINK].

THIRD-PARTY CONTENT (5.2.2)
- ILIAS: Ordo only accesses the signed-in student's own account and the same pages and files the student can open in a browser, for their own studies. Files are stored only on the device and never uploaded or shared. [Attached: statement from the University of Cologne, [STELLE], dated [DATUM].]
- University email: standard IMAP/SMTP with the student's own account, using the server settings the university publishes for mail apps.
- Canteen menu: public menu of the Kölner Studierendenwerk (via CloudMensa), shown with their written permission. [Attached: permission from the Kölner Studierendenwerk, dated [DATUM].] Map data © OpenStreetMap contributors, built into the app (attribution shown in the app). Weather: Deutscher Wetterdienst open data (CC BY 4.0) via Bright Sky.
- Ordo is an independent student project and is not affiliated with the University of Cologne; the app and its listing say so.

NATIVE FUNCTIONALITY (4.2)
Ordo is not a website wrapper and there is no web version. The app bundles a Python-based sync engine (all code is inside the app bundle; nothing is downloaded or executed at runtime) that signs in, downloads files into the Files app and reads PDFs on the device. It uses background tasks (BGTaskScheduler) to check for new files, local notifications for deadline reminders, the iOS Keychain for the password, Quick Look for previews and the share sheet to open files in other apps.

PRIVACY (5.1.1)
No account with us, no server of ours, no analytics, no ads, no tracking. The password is stored only in the iOS Keychain and is sent only to the University of Cologne (ILIAS and, if connected, the university mail server). Files, deadlines and mail stay on the device. Signing out deletes the password from the Keychain. Ordo does not create accounts, so there is no account to delete. Privacy policy: https://[DOMAIN]/privacy (also linked in the app under Settings › Privacy).

PERMISSIONS
Notifications are optional; the app works without them. Background refresh can be turned off in Settings.

CONTACT
[NAME], [E-MAIL], [TELEFON]
```

### Richtlinien und ehrliche Risiken

| Richtlinie | Worum es geht | Stand bei Ordo | Risiko / was vorher tun |
|---|---|---|---|
| **2.1** App-Vollständigkeit | Demo-Konto bei Login; Demo-Modus nur mit vorheriger Zustimmung von Apple, muss alle Funktionen zeigen | Demo-Modus geplant | **hoch**, bis Prüf-Konto oder Zustimmung da ist. Prüf-Konto bei der Uni anfragen; sonst Apple vorher fragen. Demo-Modus vollständig testen. |
| **5.2.2** Dienste Dritter | Wer Inhalte eines fremden Dienstes nutzt oder zeigt, braucht dessen ausdrückliche Erlaubnis nach dessen Nutzungsbedingungen; Nachweis auf Anfrage | ILIAS-Nutzungsvereinbarung der Uni regelt Apps/automatischen Zugriff nicht, verbietet aber Weitergabe von Zugangsdaten an Dritte (tut Ordo nicht) und private oder kommerzielle Nutzung außerhalb der Uni-Zwecke | **hoch**. Schriftliche Stellungnahme der Uni (CompetenceCenter E-Learning, ggf. ITCC) einholen und als Anhang beilegen. Ordo kostenlos und fürs Studium lassen. Für den Speiseplan schriftliche Erlaubnis vom Kölner Studierendenwerk (die CloudMensa-Schnittstelle ist nicht öffentlich dokumentiert, Fotos sind geschützt; Mail-Entwurf Abschnitt 13). Wetter und Karte sind seit 05.12. ohne Erlaubnis nutzbar (DWD-Daten CC BY 4.0, Karte eingebaut). |
| **5.2.1** Geistiges Eigentum | keine fremden Marken/Namen ohne Erlaubnis, keine irreführenden Namen | „ILIAS“, „Universität zu Köln“, „Kölner Studierendenwerk“ werden beschreibend genannt; Hinweis „nicht offiziell“ steht in Beschreibung und Impressum | mittel. Kein Uni-Logo verwenden; in der Mail an die Uni fragen, ob „for students of the University of Cologne“ in Ordnung ist. |
| **4.2** Mindestfunktion | mehr als eine verpackte Website, „app-like“ | Capacitor-Hülle, aber mit eingebettetem Python-Abruf, Dateien-App, Hintergrund-Abruf, lokalen Mitteilungen, Schlüsselbund, Quick Look, Teilen | gering bis mittel. Die nativen Teile in den Notizen und Bildschirmfotos zeigen (Dateien-App, Mitteilung). |
| **2.5.2** Code im Bundle | kein Nachladen/Ausführen von Code, der Funktionen ändert | Python und alle Pakete liegen im Bundle, nichts wird nachgeladen | gering. So in den Notizen sagen. |
| **5.1.1** Datenschutz | Datenschutzerklärung im Store **und in der App leicht erreichbar**; Datensparsamkeit; Login nur, wenn Kernfunktion kontobasiert; Konto-Löschung, wenn Konten angelegt werden | Erklärung als Entwurf da; **in der App fehlt noch der Link**; keine Konten bei uns | mittel, bis der Link in der App ist (Settings › Privacy, gern auch Anmeldebildschirm). Mensa/Orte/Wetter wären ohne Login nutzbar; der Demo-Modus deckt „ohne Anmeldung ausprobieren“ ab. |
| **4.8** Anmeldedienste | Sign in with Apple, wenn fremder Login das Hauptkonto ist | Ausnahme greift: Bildungs-App, die ein bestehendes Konto der Bildungseinrichtung verlangt | gering. |
| **2.5.4** Hintergrund | Hintergrunddienste nur für ihren Zweck | Abruf neuer Dateien per BGTaskScheduler | gering. |
| **2.3** Metadaten | Bildschirmfotos zeigen die App in Benutzung, keine fremden Marken in Schlüsselwörtern | siehe Abschnitte 6 und 11 | gering bis mittel (Schlüsselwort „ilias“). |

---

## 11. Bildschirmfotos

**Pflicht für iPad:** 13-Zoll-iPad, **2064 × 2752** (hoch) oder **2752 × 2064** (quer); 2048 × 2732 geht auch. 1 bis 10 Bilder, PNG oder JPEG, **ohne Transparenz**. Kleinere iPads bekommen verkleinerte Bilder. iPhone-Bilder sind für Version 1 nicht nötig, weil die App nur fürs iPad ist. Für die spätere iPhone-Fassung: 6,9 Zoll, 1320 × 2868 (hoch); dann die aktuelle Liste bei Apple prüfen.

**So aufnehmen** (Simulator „iPad Pro 13-inch“, liefert 2064 × 2752):

```bash
xcrun simctl status_bar booted override --time 9:41 --batteryState charged --batteryLevel 100 --wifiBars 3
xcrun simctl io booted screenshot ordo-01.png
sips -s format jpeg ordo-01.png --out ordo-01.jpg   # entfernt einen evtl. Alphakanal
```

Nur **Demo-Daten** zeigen, keine echten Mails, Namen oder Kurse anderer. Querformat wirkt auf dem iPad meist besser; alle Bilder gleich ausrichten.

**Vorschlag (Reihenfolge = Wichtigkeit), Bildunterschrift EN / DE:**

1. **Today** – „Your day on one page“ / „Dein Tag auf einer Seite“
2. **Next 4 days bzw. Kalender-Woche** mit Abgaben und Klausur – „Deadlines and exams in your week“ / „Fristen und Klausuren in deiner Woche“
3. **Termin-Fenster** mit „Found in Uebungsblatt_04.pdf“ – „Every date says where it was found“ / „Bei jedem Termin steht, wo er gefunden wurde“
4. **Kursseite „By week“** mit Dateien und Arten – „Every course, sorted by week“ / „Jeder Kurs, nach Wochen sortiert“
5. **Mail** mit Hinweis am Termin (nur Beispieldaten) – „Your uni mail, next to your classes“ / „Deine Uni-Mail, gleich neben den Kursen“
6. **Mensa** – „Today's menu, vegan at a glance“ / „Was es heute gibt, vegan auf einen Blick“
7. **Places** (Karte mit OSM-Hinweis sichtbar) – „Where to study right now“ / „Wo du gerade lernen kannst“
8. **Settings › Privacy** – „Your password stays on your iPad“ / „Dein Passwort bleibt auf deinem iPad“
9. optional: **Dateien-App** mit „Auf meinem iPad › Ordo › Uni“ – zeigt die echte Ablage (stärkt 4.2); Apple will aber vor allem die App selbst sehen, daher nicht als erstes Bild.

---

## 12. Rechtstexte auf der Website

Neu in `site/` (statischer Export, gleicher Stil wie die Startseite, ohne Entwurfs-Banner):

| Seite | Datei |
|---|---|
| `/privacy` (EN, Datenschutz-URL für den englischen Eintrag) | `site/src/app/(en)/privacy/page.tsx` |
| `/de/datenschutz` (DE, maßgeblich) | `site/src/app/(de)/de/datenschutz/page.tsx` |
| `/imprint` (EN) | `site/src/app/(en)/imprint/page.tsx` |
| `/de/impressum` (DE, maßgeblich) | `site/src/app/(de)/de/impressum/page.tsx` |

Dazu: gemeinsames Gerüst `site/src/components/Legal.tsx`, Gestaltung `.legal` in `site/src/app/globals.css`, Links im Fuß (Datenschutz, Impressum, Kontakt → `#contact`/`#kontakt`, Sprachlink führt zur selben Seite in der anderen Sprache), Texte für Titel und Adressen in `site/src/lib/i18n.ts` (`legal`, `footer`). `npm run build` in `site/` läuft durch.

**Aufgaben:**
- [ ] **Entwurf prüfen (lassen) und Platzhalter ersetzen** (`[NAME]`, `[ANSCHRIFT]`, `[E-MAIL]`, `[TELEFON]`, `[HOSTER]`, `[ANZAHL]`, `[DATUM]`). Der Hinweis „Entwurf“ steht nur als Kommentar oben in jeder Seiten-Datei; die Platzhalter sind auf der Seite bewusst sichtbar.
- [ ] Hoster wählen. Anbieter mit Sitz in der EU und Vertrag zur Auftragsverarbeitung macht es einfach; bei Anbietern in den USA Abschnitt „Drittländer“ anpassen. Speicherdauer der Server-Protokolle beim Hoster nachsehen (`[ANZAHL]`).
- [ ] Prüfen, ob die Website weiterhin **keine Cookies, keine fremden Inhalte** lädt (geprüft am 30.11.2026: Schrift wird beim Bauen eingebettet, keine fremden Skripte oder Bilder; einziger lokaler Eintrag ist `ordo.lang` im localStorage nach einer Sprachwahl). Kommen Analyse, eingebettete Videos o. Ä. dazu, Erklärung anpassen.
- [ ] Datenschutzerklärung aktuell halten, wenn die App neue Dienste anspricht (die Texte zählen jeden Dienst einzeln auf).

Was ein Mensch/Anwalt besonders ansehen sollte: Rechtsgrundlagen für die App (Art. 6 Abs. 1 lit. b; ob ihr bei rein lokaler Verarbeitung überhaupt Verantwortliche seid), die Darstellung des Lernbereichs „Study“ (Mac, über Claude Code und das eigene Claude-Konto), Drittland-Abschnitt, Impressumspflicht und Angaben bei GbR/Einzelperson, Hinweis zur Verbraucherschlichtung.

---

## 13. Entwürfe für Anfragen

Nur Entwürfe; abschicken entscheidet Rayyan.

### An die Universität (ILIAS, ggf. Kopie ITCC)

Empfänger laut ILIAS-Nutzungsvereinbarung: CompetenceCenter E-Learning, `elearning-ilias(at)uni-koeln.de`. Für Uni-Konten und Mail ist das ITCC (früher RRZK) zuständig.

```
Betreff: Studierenden-App „Ordo“ für ILIAS – Bitte um Stellungnahme vor Veröffentlichung im App Store

Guten Tag,

wir sind zwei Studierende der Universität zu Köln und haben „Ordo“ entwickelt, eine kostenlose App für Mac und iPad, die Studierenden hilft, den Überblick über ihre Kurse zu behalten.

So funktioniert Ordo:
- Studierende melden sich mit ihrer eigenen Uni-Kennung bei ILIAS an. Das Passwort liegt nur im Schlüsselbund ihres Geräts und geht ausschließlich an ILIAS bzw. den Mailserver der Uni.
- Ordo lädt die Dateien der Kurse, in denen die Person Mitglied ist, auf ihr Gerät und liest Abgabe- und Klausurtermine aus ihrem ILIAS-Kalender und ihren Übungsblättern. Das geschieht auf dem Gerät; wir betreiben keinen Server und erhalten keine Daten.
- Es werden nur Seiten und Dateien abgerufen, die die Person auch im Browser öffnen kann. Neue Dateien sucht die App einige Male am Tag (Häufigkeit einstellbar).
- Optional lassen sich Uni-Mails über IMAP/SMTP mit derselben Kennung lesen und beantworten.

Wir möchten Ordo im App Store anbieten. Apple verlangt dafür, dass die Nutzung eines fremden Dienstes von dessen Betreiber gestattet ist, und kann einen Nachweis anfordern. Deshalb unsere Bitte:

1. Bestehen aus Ihrer Sicht Einwände gegen diese Nutzung von ILIAS durch die App? Über eine kurze schriftliche Bestätigung, die wir Apple vorlegen dürfen, würden wir uns sehr freuen.
2. Dürfen wir im App-Store-Eintrag schreiben, dass Ordo „für Studierende der Universität zu Köln“ ist (mit dem Hinweis, dass es keine offizielle App der Universität ist)?
3. Apple prüft Apps mit Anmeldung mit einem Testzugang. Wäre es möglich, für die App-Prüfung ein Gast- oder Testkonto mit einem Beispielkurs einzurichten?
4. Haben Sie Wünsche zur Abrufhäufigkeit oder zur Kennung der App gegenüber dem Server?

Gern zeigen wir Ordo auch persönlich.

Viele Grüße
[NAME]
[E-MAIL] · [TELEFON]
```

### An das Kölner Studierendenwerk (Speiseplan)

Empfänger: Kölner Studierendenwerk (Hochschulgastronomie bzw. Kommunikation, Adresse auf kstw.de), in Kopie CloudMensa (`info@cloudmensa.io`, Deutsche Hochschulwerbung und -vertriebs GmbH, Siegen), weil der Speiseplan über deren Software kommt. Stand 05.12.: Ordo plant ein Abo, deshalb steht das so in der Mail (nicht „kostenlos“). Apple verlangt nach 5.2.2 eine Erlaubnis, die man auf Nachfrage vorlegen kann, also um eine **schriftliche** Antwort bitten.

```
Betreff: Speiseplan und Mensa-Fotos in der Studierenden-App „Ordo“ – Bitte um Erlaubnis

Guten Tag,

wir sind zwei Studierende der Universität zu Köln und entwickeln „Ordo“, eine App für Mac und iPad, die Studierenden den Überblick über Kurse, Fristen und den Uni-Alltag gibt. Ein Teil davon ist der Speiseplan Ihrer Mensen.

So nutzt Ordo den Speiseplan heute:
- Die App zeigt die Gerichte, Preise, Ausgaben, Kennzeichnungen (vegan, vegetarisch, Allergene) und die Fotos der Gerichte, so wie Sie sie auf kstw.de/speiseplan über CloudMensa veröffentlichen.
- Die Daten werden direkt auf dem Gerät der Studierenden abgerufen, höchstens etwa alle 30 Minuten, und dort zwischengespeichert. Über die Nutzer wird nichts übertragen.
- Als Quelle nennen wir das Kölner Studierendenwerk, mit dem Hinweis, dass Allergene und Preise ohne Gewähr sind.

Ordo soll künftig über ein Abo finanziert werden. Bevor es so weit ist, möchten wir sicher sein, dass die Nutzung für Sie in Ordnung ist. Apple verlangt außerdem für den App Store eine Erlaubnis des Anbieters, die wir auf Nachfrage vorlegen können. Deshalb unsere Fragen:

1. Dürfen wir den Speiseplan (Gerichte, Preise, Kennzeichnungen) in Ordo anzeigen?
2. Dürfen wir die Fotos der Gerichte zeigen? Falls die Rechte bei CloudMensa oder einem Fotografen liegen: An wen sollen wir uns wenden?
3. Gibt es einen Weg, den Sie für Apps bevorzugen (z. B. eine offizielle Schnittstelle oder einen Export), und Bedingungen, etwa zur Abrufhäufigkeit oder zur Quellenangabe?

Über eine kurze schriftliche Antwort würden wir uns sehr freuen. Gern zeigen wir Ihnen die App auch persönlich.

Viele Grüße
[NAME]
[E-MAIL] · [TELEFON]
```

---

## 14. Offene Punkte vor dem Einreichen

Ehrliche Liste, ungefähr nach Dringlichkeit.

**Konto und Anbieter**
- [ ] **Rechtsform und Absprache mit Mika:** Wer ist Anbieter (Einzelperson Rayyan, GbR, UG)? Schriftlich festhalten: Rechte an Code, Name und Logo, wer Entscheidungen trifft, was bei Ausstieg passiert, Kosten (99 USD/Jahr). Davon hängen Impressum, Datenschutz-Verantwortlicher, Apple-Konto und Händlerstatus ab.
- [ ] **Apple Developer Program** beitreten (Abschnitt 1), Mika in App Store Connect einladen.
- [ ] **Mit Abo (Stand 02.12.):** Gewerbe, Steuern, Verträge, Händlerstatus „ja“ und Rechtstexte für Bezahl-Abos stehen in `docs/launch-formalitaeten.md`; darum kümmert sich Mika.
- [ ] **DSA-Händlerstatus** entscheiden; falls Händler: welche Anschrift/Telefonnummer öffentlich erscheinen soll.

**Erlaubnis und Rechte**
- [ ] **Stellungnahme der Uni** (ILIAS, Name im Eintrag) und möglichst **Prüf-Konto** (Mail-Entwurf Abschnitt 13). Ohne das ist eine Ablehnung nach 5.2.2/2.1 wahrscheinlich.
- [ ] **Speiseplan:** schriftliche Erlaubnis Kölner Studierendenwerk (in Kopie CloudMensa), vor allem für die **Fotos** (Mail-Entwurf Abschnitt 13). Ohne Erlaubnis zum Start: Fotos ausschalten (die App hat Symbole als Ersatz), nur Gerichte, Preise und Kennzeichnungen zeigen.
- [ ] **Markenprüfung „Ordo“:** Register von DPMA, EUIPO und WIPO für Klassen 9 (Software) und 41/42 durchsehen; im App Store gibt es bereits Apps mit „Ordo“ im Namen, darunter eine Kalender-/To-do-App. Bei Konflikt lieber vor dem Start umbenennen.
- [x] **Open-Meteo:** kostenloser Zugang nur für nicht-kommerzielle Nutzung (Ordo: kostenlos, ohne Werbung, passt); Quellenangabe nach CC BY 4.0 steht jetzt in Settings › Acknowledgements („Weather data by Open-Meteo.com (CC BY 4.0)“). Bei Geld mit Ordo: bezahlter Zugang nötig.
- [ ] **OpenStreetMap-Kacheln:** Quellenangabe ist da, die WebView hängt jetzt „Ordo/1.0“ an ihre Kennung (`appendUserAgent` in `mobile/capacitor.config.json`; mit Domain ergänzen: „Ordo/1.0 (+https://[DOMAIN])“). Kein Offline-Vorladen. Für viele Nutzer langfristig einen eigenen oder bezahlten Kachel-Dienst nehmen.
- [ ] **Open-Source-Lizenzen:** Settings › Acknowledgements nennt die Bausteine. Offen: die vollständigen Lizenztexte (Python/PSF, OpenSSL/Apache 2.0, PFERD/MIT, aiohttp, pypdf, Beautiful Soup, keyring, Capacitor, React/Next.js, lucide …) mitliefern, z. B. als Datei, die Settings öffnet.

**In der App**
- [x] **Demo-Modus** gebaut und im Simulator getestet: Anmeldebildschirm › „Look around with sample data“, Leiste „You’re looking at sample data · Sign in“. Zeigt nur, was die iPad-App kann (kein Study/VPN/Google), Daten in die aktuelle Woche gerückt, Absender mit erfundener Domain. Vor dem Einreichen bei App Review um Zustimmung bitten (Abschnitt 10).
- [ ] **Link zur Datenschutzerklärung in der App:** eingebaut (Settings › Privacy › „Privacy policy“), erscheint, sobald in `web/src/lib/links.ts` die Adresse steht (`PRIVACY_URL = "https://[DOMAIN]/privacy"`).
- [x] **Datenschutz-Manifest:** Kategorie Speicherplatz (E174.1) ergänzt.
- [x] **Exportkontrolle:** `ITSAppUsesNonExemptEncryption` ist entfernt; beim Hochladen die Fragen in App Store Connect beantworten (Abschnitt 9).
- [x] App-Symbol ohne Alphakanal, Startbild (`mobile/scripts/make-icons.swift`).
- [ ] **Sign in with Apple** (Ordo-Konto, docs/sync.md): Der native Teil ist gebaut (`OrdoCore.appleSignIn` in `OrdoCorePlugin.swift`, gibt `idToken` für Supabase `signInWithIdToken` zurück), die Fähigkeit fehlt aber noch, bis das Apple-Konto da ist. Ohne sie meldet Apple einen Fehler, die App zeigt dann „Use your email instead“. Schritte: (1) developer.apple.com › Identifiers › `de.studihelfer.app` › Capability „Sign in with Apple“ an; (2) in Xcode Ziel „App“ › Signing & Capabilities › „+ Capability“ › „Sign in with Apple“ (legt `App.entitlements` mit `com.apple.developer.applesignin` an); (3) Services-ID und Schlüssel für Supabase anlegen, Apple-Anbieter in Supabase Auth einschalten (docs/sync.md, „Einrichten“ Punkt 6); (4) beim Bauen `NEXT_PUBLIC_APPLE_SIGNIN=1` setzen, erst dann zeigt die Oberfläche den Knopf. Guideline 4.8 betrifft nur Anmeldungen über Drittanbieter (Google, Facebook …); mit eigenem Konto per E-Mail-Code ist Sign in with Apple freiwillig.

**Website und Texte**
- [ ] Website mit eigener Domain veröffentlichen (`[DOMAIN]`), Hoster mit Auftragsverarbeitungsvertrag.
- [ ] **Platzhalter ersetzen** in `site/src/app/(en)/privacy`, `imprint`, `site/src/app/(de)/de/datenschutz`, `impressum` und in dieser Datei; Datum der Fassung setzen.
- [ ] Rechtstexte von einer fachkundigen Person prüfen lassen (Abschnitt 12).
- [ ] App-Store-Texte gegen die fertige iPad-Fassung prüfen (nur Funktionen, die es wirklich gibt).

**Einreichen**
- [ ] **Bildschirmfotos** im Demo-Modus aufnehmen (Abschnitt 11).
- [ ] TestFlight intern, dann extern mit ein paar Kommilitonen (echte Anmeldung, erster Abruf, Hintergrund-Abruf über Nacht, Mitteilungen, Uni-Mail senden/empfangen).
- [ ] Inhaltsrechte, App-Datenschutz, Altersfreigabe, Exportkontrolle, Händlerstatus in App Store Connect beantworten.
- [ ] Prüfhinweise (Abschnitt 10) mit Variante A oder B einfügen, ggf. Stellungnahme der Uni anhängen.

---

## Quellen

Apple (abgerufen 30.11.2026):
- App Review Guidelines (2.1, 2.3.7, 2.5.2, 2.5.4, 4.2, 4.8, 5.1.1, 5.1.2, 5.2.1, 5.2.2, 1.5): <https://developer.apple.com/app-store/review/guidelines/>
- Programm-Anmeldung, Kosten, Einzelperson/Organisation, D-U-N-S: <https://developer.apple.com/programs/enroll/>
- EU Digital Services Act, Händler-Angaben: <https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-european-union-digital-services-act-trader-requirements/>
- App Privacy Details (Definition „collect“, nur auf dem Gerät, von Apple erhobene Daten): <https://developer.apple.com/app-store/app-privacy-details/>
- Exportkontrolle: <https://developer.apple.com/documentation/security/complying-with-encryption-export-regulations> und <https://developer.apple.com/help/app-store-connect/reference/app-information/export-compliance-documentation-for-encryption/> sowie <https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/>
- Bildschirmfoto-Größen: <https://developer.apple.com/help/app-store-connect/reference/screenshot-specifications/>
- Altersfreigaben (Fragebogen, Definitionen): <https://developer.apple.com/help/app-store-connect/reference/app-information/age-ratings-values-and-definitions/>
- SDK-Mindestanforderung (Xcode 26 ab 28.04.2026): <https://developer.apple.com/news/upcoming-requirements/>

Exportrecht USA:
- BIS, Massenmarkt-Verschlüsselung: <https://www.bis.gov/learn-support/encryption-controls/mass-market>; Zusammenfassung der Regeländerung vom 29.03.2021 z. B. <https://www.wsgr.com/en/insights/us-department-of-commerces-bureau-of-industry-and-security-relaxes-several-classification-and-reporting-requirements-for-encryption-items.html>

Universität zu Köln und Dienste:
- ILIAS-Nutzungsvereinbarung (Weitergabe von Zugangsdaten, Nutzungszweck, Kontakt): <https://www.ilias.uni-koeln.de/ilias/goto.php/usr/agreement>
- ILIAS Impressum und Datenschutz (Betreiber: Universität zu Köln, CompetenceCenter E-Learning): <https://www.ilias.uni-koeln.de/ilias/goto_uk_impr_0.html>
- ITCC (Zusammenschluss u. a. aus dem RRZK): <https://itcc.uni-koeln.de/en/the-itcc>
- OpenStreetMap-Kachelregeln: <https://operations.osmfoundation.org/policies/tiles/>
- Open-Meteo-Bedingungen: <https://open-meteo.com/en/terms>

Deutsches Recht:
- § 5 DDG (Impressum): <https://www.gesetze-im-internet.de/ddg/__5.html>
- Abschaltung der EU-Plattform zur Online-Streitbeilegung (20.07.2025), z. B. IHK: <https://www.ihk.de/osnabrueck/recht-und-fair-play/recht/internetrecht/einstellung-os-plattform-6474562>
- Aufsichtsbehörde NRW (LDI NRW), Kontakt: <https://www.ldi.nrw.de/kontakt>
