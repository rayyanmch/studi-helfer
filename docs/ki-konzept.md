# KI in Ordo: Konzept

Stand 2026-12-02 (Nachtschicht). Grundlage: Blindtests mit echten Dateien aus Rayyans Semester (`eval/study-models/`), Preise von Anthropic vom 01.12., Grenzen von Supabase. Kosten in ct$ (US-Cent) wie bei Anthropic, Monatswerte in € (1 € = 1,0894 $). Keine Rechts- oder Steuerberatung.

## Kurzfassung

1. **Niemand wartet auf das meiste:** Neue Dateien und Wochen-Einseiter laufen als Batch-Auftrag (halber Preis, meist < 1 h). Nur „Jetzt“, Lernzettel und Spickzettel laufen sofort mit Sonnet (25 s bis 2 min). Aufträge statt direkter Anfragen sind nötig, weil Supabase nach 150/400 s abbricht.
2. **Regelwerk statt 20/80-Mischung:** Übungsblätter → Haiku 5.5 „high“ (~0,45 ct$), sonstiger Lernstoff → Haiku 5.5 „max“ (~2,0 ct$), Einseiter/Lernzettel/Spickzettel → Sonnet 5.5. Jede Regel steht beim Auftrag (`route`), also leicht nachzuverfolgen.
3. **Belege:** Haiku max ist über 2 Dateisätze (40 Dateien) und beide Richter-Reihenfolgen in 85 % gleich gut oder besser als Sonnet, ohne Softwaretechnik 95 %, mit weniger Fehlern. Bestätigung an 20 neuen Dateien: 38/40 Urteile, Fehler 1:7 bzw. 6:12. Englisch-Regel nicht nötig.
4. **Kosten (KI je Monat):** fleißiger Studi heute 6,15 € → mit Batch 3,34 € → mit Regelwerk ~2,77 €; mäßig ~1,84 €. Größter Hebel ist Batch, dann Haiku bei Übungsblättern.
5. **Verworfen:** Haiku max für Einseiter (240 000 Denk-Token, 15 min, teurer als Sonnet), Haiku high für Einseiter (9/20), Einseiter aus Datei-Auswertungen (3/12, 15:0 Fehler).

**Offen (Nachtschicht vom Nutzungslimit gestoppt, 02.12. ~05:30):** Haiku „xhigh“ für Einseiter lag an 10 Wochen genau auf der Grenze (14/20, Fehler 7:6, 1,3 statt 4,6 ct$); 10 weitere Wochen sind angelegt (`sheet-models/cases.json` s11–s20), Lauf abgebrochen. Ebenso abgebrochen: Haiku „high“ für Übungsblätter am zweiten Satz, Klausur-Spickzettel mit vollem Text (Sonnet fertig, Haiku max offen), Mistral Medium 3.5 (Guthaben seit ~05:20 freigegeben). Fortsetzen: dieselben Befehle erneut starten, sie überspringen Fertiges.

**Bekannte Lücke des Richters:** Bei Übungsblättern sieht der Richter die Kurs-Vorlesungsliste nicht, die das Modell für „Read up“ bekommt, und wertet solche Verweise als erfunden (beide Modelle). Vor dem nächsten Test in `run.mjs` den Kurs-Kontext in die Richter-Eingabe aufnehmen.

## 1. Was die KI macht

| Aufgabe | Wann | Wartet jemand? |
|---|---|---|
| Datei auswerten (Zusammenfassung, Kernpunkte, Begriffe, Karteikarten) | sobald neue Vorlesungsfolien, Selbststudium, Begleittexte da sind | nein |
| Lernhilfe zu einem Übungsblatt (Aufgaben, Methode, Hinweis ohne Lösung) | sobald ein neues Blatt da ist | nein |
| Wochen-Einseiter je Modul | nach der letzten Veranstaltung der Woche bzw. Sonntagnacht | nein |
| „Jetzt auswerten“ (Datei, deren Auswertung noch nicht fertig ist) | auf Klick | ja, ~25 s |
| Lernzettel aus mehreren Dateien, Klausur-Spickzettel | auf Klick | ja, 1–2 min |
| Kleinkram (Wochentitel, Dokument-Art) | nebenbei | nein |

## 2. Ablauf: Aufträge statt Wartezeit

```
Mac/iPad  ──Text der Datei──▶  Ordo-Server (Supabase)  ──Batch──▶  Anthropic
   ▲                              │  Auftrag + Kosten                │
   └──── Ergebnis per Abgleich ◀──┴──────── Ergebnis abholen ◀──────┘
```

1. Die App liest den Text der PDF auf dem Gerät (wie heute). Uni-Passwort und Dateien verlassen das Gerät nie, nur der Text.
2. Sie legt beim Server einen **Auftrag** an (Art, Datei-Hash, Text, gewünschte Eile).
3. Der Server entscheidet nach festen Regeln, welches Modell den Auftrag bekommt (Abschnitt 4), und schickt ihn
   - **im Batch** (halber Preis, Antwort meist in Minuten bis wenigen Stunden, spätestens 24 h), wenn niemand wartet,
   - **sofort** (Sonnet, ~25 s bis 2 min, voller Preis), wenn der Studi auf „Jetzt“ drückt.
4. Ein Zeitplan (pg_cron, jede Minute) holt fertige Batch-Ergebnisse ab, speichert sie im Konto (Auswertungen je Datei-Hash, wie der Abgleich sie schon kennt) und stößt den Abgleich an. Mac und iPad haben das Ergebnis in ~1 s.

**Warum Aufträge statt direkter Anfrage:** Supabase bricht eine Anfrage nach 150 s ohne Antwort ab, die ganze Funktion nach 150 s (kostenlos) bzw. 400 s (bezahlt). Haiku auf höchstem Aufwand braucht 4–8 min je Datei. Mit Aufträgen ist die Dauer egal, jeder Auftrag hat Modell, Aufwand, Token und Kosten an einer Stelle (Nachverfolgung, Abschnitt 9), und ein abgebrochener Aufruf wird einfach wiederholt.

## 3. Was automatisch ausgewertet wird

Von 178 Dateien in 7 Wochen (Rayyans 5 Module) sind nur ~60 % echter Lernstoff:

| Art | Dateien | automatisch? |
|---|---|---|
| Vorlesungsfolien | 43 | ja |
| Übungsblätter / Fälle | 34 | ja (Lernhilfe) |
| Selbststudium (ILIAS-Lerneinheiten) | 15 | ja |
| Übungsfolien | 8 | ja |
| Begleittexte | 6 | ja |
| Orga, Infos, Literaturlisten | 44 | nein |
| handschriftliche Mitschriften (kein Text) | 12 | nein (bräuchten Bilder, teuer) |
| Lösungen | 7 | nein (gehören zum Blatt) |
| Altklausuren | 5 | auf Wunsch (Klausurvorbereitung) |
| eigene Abgaben | 4 | nie |

Regel: automatisch nur die Arten mit „ja“ (Dokument-Art gibt es schon ohne KI, `web/src/lib/doctype.ts`). Alles andere auf Klick. Spart ~40 % gegenüber „alles auswerten“.

## 4. Modellwahl: feste Regeln statt Zufallsmischung

Eine zufällige Aufteilung (z. B. 20 % Sonnet, 80 % Haiku) bringt nichts: Sie mischt nur die Qualität. Was wirkt, ist eine **feste Regel je Aufgabe und Dateiart**. Jede Regel ist eine Zeile in der Server-Konfiguration und steht bei jedem Auftrag im Feld `route` (Abschnitt 8), deshalb ist sie genauso leicht nachzuverfolgen wie ein einziges Modell.

| Aufgabe | Regel | Warum (Messung) | ct$ je Stück (Batch) |
|---|---|---|---|
| Übungsblatt → Lernhilfe | **Haiku 5.5, Aufwand high** | 10/10 gleich gut oder besser als Sonnet, weniger Fehler (15:20) | ~0,45 |
| Vorlesung, Selbststudium, Begleittext, Übungsfolien → Auswertung | **Haiku 5.5, Aufwand max** | 19/20 gleich gut oder besser, deutlich weniger Fehler (3:10); darunter reicht es nicht (xhigh 11/20, high 11/20) | ~2,0 |
| Unterlagen nicht auf Deutsch (bei Rayyan: Softwaretechnik) | **Sonnet 5.5** | Haiku verliert auf jeder Stufe (max 3/10) | ~2,8 |
| Ergebnis fällt durch die Formprüfung / Zeitüberschreitung | einmal mit **Sonnet** wiederholen | Sicherheitsnetz | |
| „Jetzt auswerten“ (Studi wartet) | **Sonnet 5.5 sofort** | ~25 s statt 4–8 min bei Haiku max | ~5,7 (voller Preis) |
| Wochen-Einseiter | **Sonnet 5.5, voller Text, Batch** | Haiku max: 15 min und teurer als Sonnet (240 000 Denk-Token); Haiku high 9/20; aus den Datei-Auswertungen 3/12 und 15:0 Fehler | ~4,6 |
| Lernzettel (Klick) | Sonnet 5.5 sofort | Qualität sichtbar, Studi wartet | ~21 (voller Preis) |
| Klausur-Spickzettel (Klick) | [Messung läuft] | | |

Gemessen mit `eval/study-models/` (20 echte Dateien aus 5 Modulen, Einseiter an 10 echten Wochen), Richter Opus 5.5 blind und in beiden Reihenfolgen; Werte über beide Reihenfolgen. „Gleich gut oder besser“ = Richter bevorzugt nicht Sonnet. Bestätigung an 20 weiteren Dateien: [läuft].

**Aufwand ist der eigentliche Regler, nicht das Modell.** Haiku 5.5 auf Aufwand medium (Standard) ist nur in 25 % der Fälle gleich gut, auf max in 75 % (ohne englische Unterlagen 90 %). Der Preis dafür ist Nachdenken: Bei max sind 92 % der Ausgabe Denk-Token (~63 000 je Datei, sichtbar nur ~5 000). Deshalb ist Haiku max bei Vorlesungen nur ~28 % billiger als Sonnet, bei Übungsblättern (high) dagegen ~80 %.

## 5. Kosten je Studi

[folgt]

## 6. Wartezeiten

| Was | Wie lange | Wartet der Studi? |
|---|---|---|
| Neue Folien/Blätter auswerten (Batch) | Rechenzeit 1–8 min, dazu Batch-Warteschlange: laut Anthropic meist unter 1 h, höchstens 24 h | nein, es ist da, wenn er lernen will |
| Wochen-Einseiter | nachts erzeugt | nein, morgens fertig |
| „Jetzt auswerten“ | ~25 s (Sonnet) | ja, mit Fortschritt |
| Lernzettel aus mehreren Dateien | 1–1,5 min (Sonnet) | ja, mit Fortschritt, App bleibt bedienbar |
| Klausur-Spickzettel | [Messung läuft] | ja |

Realistisch: Wer Folien am Vormittag bekommt und abends lernt, wartet nie. Wer direkt nach dem Hochladen lernen will, drückt „Jetzt“ (kostet 2 statt 1 Credit, Abschnitt 5).

## 7. Datenschutz

Stand der offiziellen Seiten am 01.12.2026 (Quellen unten). Keine Rechtsberatung, vor dem Start prüfen lassen.

- **Was rausgeht:** nur der Text der Datei und unsere Anweisung. Kein Uni-Passwort, keine Datei selbst, keine Mails. Eigene Abgaben werden nie ausgewertet (Abschnitt 3).
- **Anthropic direkt (unser Plan):** Anthropic trainiert nicht mit Kundendaten ([Commercial Terms](https://www.anthropic.com/legal/commercial-terms)); Ein- und Ausgaben werden spätestens nach 30 Tagen gelöscht ([Privacy Center](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)), Batch-Daten bis 29 Tage ([Batch](https://platform.claude.com/docs/en/build-with-claude/batch-processing)); Auftragsverarbeitung über das [DPA](https://www.anthropic.com/legal/data-processing-addendum) mit EU-Standardvertragsklauseln. **Verarbeitung nicht nur in der EU**: Es gibt nur „global“ und „us“ ([Data residency](https://platform.claude.com/docs/en/manage-claude/data-residency)). Muss in die Datenschutzerklärung (Empfänger Anthropic, Drittland USA, Rechtsgrundlage Vertrag, Standardvertragsklauseln).
- **Falls EU-Verarbeitung Pflicht wird** (z. B. eine Uni als Kunde): Claude über Google Cloud Vertex AI, Region „eu“, +10 % ([Preise](https://cloud.google.com/model-garden/partner-models/pricing)); Batch-Preise sind dort gelistet, ob Batch in „eu“ läuft, ist nicht bestätigt. Amazon Bedrock hat EU-Routing, aber **keinen Batch** für Haiku 5.5 / Sonnet 5.5 ([Modellkarte](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-5-5.html)) → doppelter Preis. Beides ist ein anderer Auftragsverarbeiter (Google bzw. AWS).
- **Kennzeichnung:** In der App steht bei jedem KI-Ergebnis „Made with AI, check against your slides“, und Settings → Privacy nennt Anthropic (gibt es schon). Ob der AI Act für Lernzettel mehr verlangt, prüfen lassen.

## 8. Qualität und Kosten im Betrieb verfolgen

Die Sorge „Mischbetrieb ist schwer nachzuverfolgen“ löst die Auftragstabelle: Jeder KI-Aufruf ist eine Zeile.

- **Tabelle `ai_jobs`** (Server, nur service_role): `id, user_id, kind` (file/help/week/sheet/exam), `file_sha, route` (welche Regel hat entschieden, z. B. `batch-default`, `english→sonnet`, `user-now`), `model, effort, batch_id, status` (queued/sent/done/failed/retried), `input_tokens, output_tokens, cost_usd, seconds, created_at, done_at`. Kein Dateitext, kein Ergebnis (das liegt verschlüsselt im Abgleich wie heute).
- **Auswertung im Supabase-Dashboard** (Ansichten wie bei der Statistik, `docs/telemetry.md`): Kosten je Tag × Modell × Art, Kosten je Nutzer im Monat (Ausreißer über 2 €), Anteil Wiederholungen, Wartezeit Batch (p50/p90). So sieht man nach 2–4 Wochen Beta die echten Zahlen statt Schätzungen.
- **Qualität ohne Inhalte zu lesen:**
  1. Formprüfung bei jedem Ergebnis (Pflichtfelder, Seitenzahlen im Bereich, Kartenzahl): fällt sie durch, wiederholt der Server einmal automatisch mit Sonnet (`route = retry→sonnet`).
  2. Daumen runter an Karte, Zusammenfassung und Lernzettel (Telemetrie-Ereignis `study.feedback` mit `kind` und `model`, nie Inhalt; nur mit Einwilligung). Steigt die Quote bei einem Modell, Regel ändern.
  3. Stichprobe mit dem Richter: Jede neue Modell- oder Anweisungsfassung läuft erst durch die Blindtests in `eval/study-models/` (Dateien: `run.mjs` + `rejudge.mjs`, Einseiter: `sheet-eval.mjs`), beide Reihenfolgen, und erst dann in die App. Regel: in mindestens 70 % gleich gut oder besser und nicht mehr Fehler als die bisherige Fassung.
- **Schalter auf dem Server:** Modell und Aufwand je Art stehen in einer Konfigurationstabelle, nicht in der App. Ändert Anthropic Preise oder kommt ein besseres Modell, ändern wir eine Zeile, ohne App-Update.

## 9. Nächste Schritte

[folgt]
