/*
 * ENTWURF – vor Veröffentlichung prüfen (lassen) und alle Platzhalter ersetzen:
 *   [NAME], [ANSCHRIFT], [E-MAIL], [HOSTER], [ANZAHL], [DATUM], [BACKUP-TAGE], [LOG-TAGE]
 * Mail-Dienst für den Anmeldecode: vorerst Gmail; beim Wechsel (z. B. Resend) beide Seiten anpassen.
 * Sorgfältiger Entwurf, keine Rechtsberatung. Vor dem Veröffentlichen von einer fachkundigen Person
 * (Datenschutz/IT-Recht) prüfen lassen. Prüfliste und offene Punkte: mobile/APPSTORE.md.
 * Die englische Fassung (app/(en)/privacy/page.tsx) inhaltlich gleich halten.
 * Bei neuen Funktionen der App, die Daten an andere Dienste schicken, hier ergänzen.
 */
import type { Metadata } from "next";
import { LegalPage, Service } from "@/components/Legal";
import { dict } from "@/lib/i18n";

const t = dict.de.legal.privacy;
export const metadata: Metadata = { title: t.meta, description: t.description };

export default function Page() {
  return (
    <LegalPage lang="de" kind="privacy" updated="[DATUM]">
      <p>
        Ordo ist eine App für Studierende der Universität zu Köln, für iPad und Mac. Hier steht, welche Daten dabei
        wo verarbeitet werden. Ordo ist ein unabhängiges Projekt und kein Angebot der Universität zu Köln.
      </p>

      <ul className="summary">
        <li>
          Ordo funktioniert ohne Konto. Nur wenn du ein freiwilliges Ordo-Konto anlegst, gleicht Ordo deine App-Daten
          über unseren Server in Stockholm (EU) zwischen deinen Geräten ab. Ohne Konto erhalten wir von der App keine
          Daten über dich, außer du stimmst der freiwilligen Nutzungsstatistik zu.
        </li>
        <li>
          Dein Uni-Passwort liegt nur im Schlüsselbund deines Geräts und wird nur an die Universität zu Köln geschickt
          (ILIAS und, wenn du es verbindest, das Uni-Postfach).
        </li>
        <li>
          Die Dateien deiner Kurse und deine Mails bleiben immer auf deinem Gerät. Fristen und Stundenplan erkennt Ordo
          mit festen Regeln auf dem Gerät, ohne KI.
        </li>
        <li>
          Keine Werbung und keine Analyse-Werkzeuge von Dritten. Nutzungsstatistik schickt die App nur, wenn du
          zustimmst, und du kannst sie jederzeit abschalten. Die Website setzt keine Cookies.
        </li>
        <li>
          Für einzelne Funktionen verbindet sich die App direkt mit den unten genannten Diensten, etwa für den
          Speiseplan, das Wetter und die Karte.
        </li>
      </ul>

      <h2>1. Verantwortlicher</h2>
      <p>Verantwortlich im Sinne der Datenschutz-Grundverordnung (DSGVO) für diese Website und die App Ordo:</p>
      <address>
        [NAME]
        <br />
        [ANSCHRIFT]
        <br />
        E-Mail: [E-MAIL]
      </address>
      <p>Einen Datenschutzbeauftragten haben wir nicht benannt, weil wir dazu nicht verpflichtet sind.</p>

      <h2>2. Die App Ordo</h2>
      <p>
        Ordo gibt es für iPad und Mac. Was hier steht, gilt für beide Fassungen. Abschnitt 2.8 nennt, was nur die
        Mac-Fassung tut, Abschnitt 2.4 das freiwillige Ordo-Konto, die Abschnitte 2.5 bis 2.7 Nutzungszahlen und die
        freiwillige Nutzungsstatistik.
      </p>

      <h3>2.1 Was auf deinem Gerät bleibt</h3>
      <p>Folgende Daten speichert Ordo nur auf deinem Gerät:</p>
      <ul>
        <li>deine Uni-Kennung und dein Passwort, im Schlüsselbund von iPadOS bzw. macOS,</li>
        <li>
          die Dateien deiner Kurse im Ordner „Uni“ (auf dem iPad in der Dateien-App unter „Auf meinem iPad › Ordo“, auf
          dem Mac im gewählten Ordner, anfangs „Uni“ in deinem Benutzerordner),
        </li>
        <li>deine Kurse, Fristen, deinen Stundenplan, eigene Termine, Erledigt-Markierungen und Einstellungen,</li>
        <li>die Mails deines Uni-Postfachs, wenn du es verbindest (als Zwischenspeicher).</li>
      </ul>
      <p>
        Ohne Ordo-Konto werden diese Daten nicht an uns übertragen, und wir haben keinen Zugriff darauf. Mit Konto
        gilt Abschnitt 2.4.
      </p>
      <p>
        Fristen, Klausurtermine und Stundenplan liest Ordo mit festen Regeln aus deinem ILIAS-Kalender und deinen
        Kursdateien, direkt auf dem Gerät. Ebenso prüft Ordo deine Mails mit festen Regeln auf Hinweise wie abgesagte
        oder verlegte Termine. Dabei wird nichts an eine KI oder an uns geschickt.
      </p>
      <p>
        Erinnerungen vor Abgaben und Klausuren plant Ordo als Mitteilungen auf deinem Gerät ein. Einen Push-Server gibt
        es dafür nicht. Ob Ordo Mitteilungen zeigen darf, entscheidest du in den Einstellungen deines Geräts.
      </p>

      <h3>2.2 Verbindungen der App</h3>
      <p>
        Für ihre Funktionen ruft die App Daten direkt bei den folgenden Diensten ab. Dabei erhält der jeweilige Anbieter
        technisch bedingt deine IP-Adresse und übliche Verbindungsdaten, etwa Zeitpunkt, angefragte Adresse und eine
        Kennung von App oder System. Wir erhalten diese Daten nicht. Für die Verarbeitung beim Anbieter ist dieser
        selbst verantwortlich; es gilt seine Datenschutzerklärung. Die Verbindungen sind verschlüsselt (HTTPS bzw.
        TLS); nur bei Kalender-Abos hängt das von dem Link ab, den du einträgst.
      </p>

      <Service name="ILIAS der Universität zu Köln" host="www.ilias.uni-koeln.de">
        <p>
          Zweck: Anmeldung mit deiner Uni-Kennung, Liste deiner Kurse, Herunterladen deiner Kursdateien und Termine aus
          deinem ILIAS-Kalender. Übertragen werden deine Kennung, dein Passwort und dieselben Anfragen, die auch dein
          Browser bei ILIAS stellen würde. Die Abo-Adresse deines ILIAS-Kalenders liest Ordo bei jedem Abruf neu und
          speichert sie nicht. Wenn du es eingeschaltet hast, sucht Ordo auch im Hintergrund nach neuen Dateien; auf
          dem iPad bestimmt iPadOS, wann. Anbieter: Universität zu Köln.
        </p>
      </Service>

      <Service name="Uni-Postfach, nur wenn du es verbindest" host="imap.uni-koeln.de, smtp-auth.uni-koeln.de">
        <p>
          Zweck: Mails lesen, beantworten und schreiben. Ordo meldet sich mit derselben Uni-Kennung und demselben
          Passwort an, lädt deine Mails und verschickt die Mails, die du schreibst. Anbieter: Universität zu Köln (IT
          Center, früher RRZK).
        </p>
      </Service>

      <Service name="Kalender-Abos, nur wenn du einen Link einträgst">
        <p>
          Zweck: Termine aus Kalendern, die du selbst per Link hinzufügst, etwa aus KLIPS oder Google Kalender. Ordo
          ruft dafür die eingetragene Adresse ab. Anbieter: der Dienst, von dem der Link stammt.
        </p>
      </Service>

      <Service name="Speiseplan: CloudMensa" host="app.cloudmensa.io">
        <p>
          Zweck: Speiseplan und Fotos der Mensen des Kölner Studierendenwerks, das seinen Speiseplan über CloudMensa
          veröffentlicht. Übertragen wird nur die Anfrage nach dem Speiseplan (Mensa und Zeitraum), keine Angaben über
          dich. Deine Vorlieben, etwa vegan, bleiben auf dem Gerät.
        </p>
      </Service>

      <Service name="Wetter: Open-Meteo" host="api.open-meteo.com">
        <p>
          Zweck: Wettervorhersage für Köln. Übertragen werden die festen Koordinaten der Universität, nicht dein
          Standort.
        </p>
      </Service>

      <Service name="Karte und Orte: OpenStreetMap" host="tile.openstreetmap.org, overpass-api.de, overpass.kumi.systems">
        <p>
          Zweck: Karte und Lernorte (Bibliotheken, Mensen) rund um die Uni. Die Kartenbilder kommen von der
          OpenStreetMap Foundation, die Ortsdaten von Overpass-Servern. Übertragen werden der Kartenausschnitt bzw. das
          Gebiet um die Uni. Ordo fragt deinen Standort nicht ab.
        </p>
      </Service>

      <Service name="Apple">
        <p>
          Ordo bekommst du über den App Store; dafür ist Apple verantwortlich. Tippst du auf „Route“, öffnet Ordo Apple
          Karten mit dem Ziel, Webseiten wie „Open in ILIAS“ öffnen sich in deinem Browser; dort gelten deren
          Datenschutzbestimmungen.
        </p>
        <p>
          Hast du in den Einstellungen deines Geräts erlaubt, Analysedaten mit App-Entwicklern zu teilen, stellt Apple
          uns Absturzberichte und zusammengefasste Nutzungszahlen ohne Namen bereit. Nimmst du über TestFlight an einem
          Test teil, sehen wir die Angaben, mit denen du eingeladen wurdest (Name, E-Mail-Adresse), sowie
          Absturzberichte und Rückmeldungen, die du selbst schickst.
        </p>
      </Service>

      <h3>2.3 Speicherdauer</h3>
      <p>Die Daten auf deinem Gerät bleiben dort, bis du sie löschst:</p>
      <ul>
        <li>
          Meldest du dich in Ordo ab, löscht Ordo dein Passwort aus dem Schlüsselbund und beendet den automatischen
          Abruf. Heruntergeladene Dateien bleiben in deinem Ordner, bis du sie löschst.
        </li>
        <li>
          Löschst du die App auf dem iPad, entfernt iPadOS ihre Daten einschließlich des Ordo-Ordners. Einträge im
          Schlüsselbund kann iPadOS auf dem Gerät behalten; melde dich deshalb vorher ab, wenn du sicher gehen willst.
        </li>
        <li>
          Auf dem Mac liegen die Daten der App unter „Library/Application Support/Studi-Helfer“ in deinem
          Benutzerordner und die Dateien in deinem Uni-Ordner. Du kannst beides jederzeit löschen.
        </li>
      </ul>
      <p>
        Ohne Ordo-Konto wird bei uns aus der App nichts über dich gespeichert, außer der freiwilligen
        Nutzungsstatistik, wenn du zugestimmt hast (Abschnitt 2.7).
      </p>

      <h3>2.4 Ordo-Konto und Abgleich (freiwillig)</h3>
      <p>
        Du kannst Ordo ohne Konto nutzen. Willst du auf Mac und iPad denselben Stand haben, kannst du mit deiner
        E-Mail-Adresse ein Ordo-Konto anlegen. Dann speichert Ordo in deinem Konto auf unserem Server:
      </p>
      <ul>
        <li>deine E-Mail-Adresse, eine Nutzer-ID und deine Geräte (Gerätename, Art, App-Version, letzter Abgleich),</li>
        <li>
          Erledigt-Markierungen, eigene und ausgeblendete Termine, gewählte Übungstermine, Namen und Farben deiner
          Kurse, welche Dateien du schon gesehen hast, und Kalender-Links, die du eingefügt hast,
        </li>
        <li>
          deine Lerndaten: Stand und Anzahl der Karteikarten-Abfragen, Zusammenfassungen und Karteikarten zu deinen
          Dateien, Lernzettel und Spickzettel (mit PDF), Glossar-Einträge und Wochentitel,
        </li>
        <li>Einstellungen der App, etwa deine Mensa-Vorlieben oder wie Listen gruppiert sind.</li>
      </ul>
      <p>
        Nie auf unserem Server: dein Uni-Passwort, die Dateien deiner Kurse, deine Mails und dein Google-Konto. Ordo
        überträgt nur Änderungen, immer verschlüsselt (HTTPS).
      </p>
      <p>
        Wir nutzen dafür Supabase (Supabase, Inc., USA) als Auftragsverarbeiter mit Servern in Stockholm (Schweden, EU). Mit
        Supabase besteht ein Vertrag zur Auftragsverarbeitung (Art. 28 DSGVO) einschließlich der
        EU-Standardvertragsklauseln. Den Anmeldecode verschicken wir per E-Mail über den Maildienst von Google (Gmail, Google Ireland Limited); Google erhält dabei deine E-Mail-Adresse und den Code.
      </p>
      <p>
        Wir speichern diese Daten, solange du das Konto hast. Du kannst es jederzeit in der App löschen (Einstellungen
        › Account › Delete account). Dann wird sofort alles gelöscht, was dazu auf unserem Server liegt; Sicherungen
        werden spätestens nach [BACKUP-TAGE] Tagen überschrieben. Abmelden oder Löschen des Kontos ändert nichts an den
        Daten auf deinen Geräten.
      </p>

      <h3>2.5 Update-Abfrage der Mac-App</h3>
      <p>
        Solange die Mac-App läuft, fragt sie etwa einmal pro Stunde nach, ob es eine neue Fassung gibt. Diese Abfrage
        geht an unseren Server bei Supabase in Stockholm (Schweden, EU) (Abschnitt 2.4). Er holt die Angaben zur neuesten
        Fassung bei GitHub und gibt sie unverändert an die App weiter. Die App schickt dabei nur die Plattform („mac“),
        den Update-Kanal und ihre Versionsnummer.
      </p>
      <p>
        Wir zählen je Stunde, wie viele Abfragen mit welcher Plattform, welchem Kanal und welcher Version ankommen.
        Eine Kennung, deine IP-Adresse oder andere Merkmale deines Geräts speichern wir dabei nicht; einzelne Geräte
        lassen sich in diesen Zahlen nicht unterscheiden. Ist unser Server nicht erreichbar, fragt die App direkt bei
        GitHub nach. Das Update selbst lädt die App immer von GitHub (Abschnitt 2.8).
      </p>

      <h3>2.6 Nutzungszahlen aus dem Ordo-Konto</h3>
      <p>
        Für den Abgleich speichert dein Konto ohnehin, wann jedes deiner Geräte zuletzt abgeglichen hat (Abschnitt
        2.4). Daraus berechnet unser Server einmal am Tag Summen: wie viele Geräte und Konten in den letzten 1, 7 und
        30 Tagen aktiv waren, aufgeteilt nach Plattform und App-Version. Gespeichert werden nur diese Summen, kein
        Verlauf je Gerät oder Konto. Sie zeigen uns, wie viele Menschen Ordo nutzen und welche Fassungen noch im
        Einsatz sind.
      </p>

      <h3>2.7 Freiwillige Nutzungsstatistik</h3>
      <p>
        Nur wenn du zustimmst, schickt die App Nutzungsstatistik an unseren Server bei Supabase in Stockholm (Schweden, EU).
        Gefragt wirst du am Ende der Einrichtung oder einmal auf der Startseite; „Share stats“ und „No thanks“ sind
        gleichwertig, voreingestellt ist nichts. In den Einstellungen unter „Privacy“ kannst du die Statistik
        jederzeit ein- und ausschalten („Share anonymous usage stats“). Sie hängt nicht vom Ordo-Konto oder von
        anderen Funktionen ab.
      </p>
      <p>
        Mit deiner Zustimmung erzeugt die App eine zufällige Statistik-Kennung. Sie ist nicht mit deinem Ordo-Konto,
        der Geräte-ID des Abgleichs, deinem Namen oder deiner Uni-Kennung verknüpft. Zusammen mit dieser Kennung
        schickt die App:
      </p>
      <ul>
        <li>
          App-Version, Plattform (Mac oder iPad), die Version des Betriebssystems ohne Unterversion (z. B. „macOS
          26.1“) und deine Uni („uni-koeln“),
        </li>
        <li>dass die App an einem Tag geöffnet wurde (einmal pro Tag),</li>
        <li>welche Bereiche du öffnest, etwa „Mail“ oder „Calendar“ (je Bereich höchstens einmal pro Stunde),</li>
        <li>
          ob der Abruf aus ILIAS geklappt hat: Ergebnis, ein Fehlercode, Dauer, wodurch er ausgelöst wurde und wie
          viele neue Dateien es gab,
        </li>
        <li>
          welche Lernfunktionen du nutzt (etwa Karteikarten lernen, Lernzettel öffnen oder erstellen, Glossar,
          Export), dass du dich beim Ordo-Konto an- oder abmeldest oder es löschst (ohne Adresse), und Fehlercodes bei
          unerwarteten Fehlern.
        </li>
      </ul>
      <p>
        Nie dabei: Namen von Kursen und Dateien, Inhalte von Mails, Suchbegriffe, deine Uni-Kennung oder
        E-Mail-Adresse, Speicherorte auf deinem Gerät und freie Texte. Die App schickt nur feste Wörter und Zahlen,
        unser Server verwirft alles andere. Deine IP-Adresse speichern wir dabei nicht.
      </p>
      <p>
        Bis zum Senden liegen die Angaben in einer Warteschlange auf deinem Gerät; die App schickt sie gebündelt etwa
        alle fünf Minuten. Die einzelnen Angaben löschen wir nach 90 Tagen, danach bleiben nur Tagessummen ohne
        Kennung (etwa „so viele Geräte haben heute den Kalender geöffnet“). Schaltest du die Statistik aus, löscht die
        App die Kennung und die Warteschlange auf deinem Gerät und lässt die Kennung samt allen Angaben dazu auf
        unserem Server löschen; ist dein Gerät gerade offline, holt sie das nach. Tagessummen ohne Kennung bleiben.
      </p>
      <p>
        Für die Abschnitte 2.4 bis 2.7 gilt außerdem: Wie bei jedem Server protokolliert Supabase Anfragen kurzzeitig
        für Betrieb und Sicherheit, dabei auch die IP-Adresse. Diese technischen Protokolle werden nach [LOG-TAGE]
        Tagen gelöscht; wir werten sie nicht für Statistik aus.
      </p>

      <h3>2.8 Nur in der Mac-Fassung</h3>
      <Service name="Updates über GitHub" host="github.com">
        <p>
          Ob es eine neue Fassung gibt, fragt die Mac-App über unseren Server (Abschnitt 2.5) oder, wenn der nicht
          erreichbar ist, direkt bei GitHub (GitHub, Inc., USA) nach. Das Update lädt sie von GitHub. Dabei erhält
          GitHub deine IP-Adresse und Verbindungsdaten.
        </p>
      </Service>
      <Service name="Google-Konto, nur wenn du es verbindest">
        <p>
          Verbindest du ein Google-Konto, ruft die App deinen Google Kalender und dein Gmail-Postfach direkt über die
          Schnittstellen von Google ab, verändert Mails auf deinen Wunsch (z. B. archivieren) und verschickt Mails, die
          du schreibst. Die Anmeldung läuft in deinem Browser, der Zugangsschlüssel liegt verschlüsselt auf deinem Mac.
          Mails und Termine bleiben auf deinem Mac. Du kannst die Verbindung in der App trennen und den Zugriff in
          deinem Google-Konto widerrufen. Es gilt die Datenschutzerklärung von Google.
        </p>
      </Service>
      <Service name="Lernbereich „Study“ (derzeit nur in der Mac-Fassung)">
        <p>
          Nur wenn du ausdrücklich eine Zusammenfassung, einen Lernzettel, Karteikarten oder eine Lernhilfe anforderst,
          schickt Ordo den Text der dafür gewählten Dateien an Claude von Anthropic (Anthropic, PBC, USA). Das geschieht
          über das Programm Claude Code auf deinem Mac und dein eigenes Claude-Konto; es gelten die Bedingungen und die
          Datenschutzerklärung von Anthropic. Dein Passwort wird dabei nie übertragen. Die Ergebnisse speichert Ordo auf
          deinem Mac. Auf dem iPad kannst du ansehen und lernen, was du auf dem Mac erstellt hast, wenn du es mit
          deinem Ordo-Konto abgleichst; Neues erstellen geht derzeit nur auf dem Mac.
        </p>
      </Service>
      <Service name="Uni-VPN">
        <p>
          Der VPN-Assistent steuert nur das VPN-Programm auf deinem Mac (z. B. Cisco Secure Client). Die Anmeldung bei
          der Uni machst du selbst in deinem Browser. Ordo schickt dabei nichts an uns.
        </p>
      </Service>

      <h3>2.9 Rechtsgrundlagen</h3>
      <p>
        Soweit beim Betrieb der App personenbezogene Daten in unserer Verantwortung verarbeitet werden, dient das dazu,
        dir die Funktionen bereitzustellen, die du aufrufst, einschließlich des freiwilligen Ordo-Kontos und des
        Abgleichs (Art. 6 Abs. 1 lit. b DSGVO). Den Text von Dateien schickt
        die Mac-Fassung nur auf deine ausdrückliche Anforderung an Anthropic (Art. 6 Abs. 1 lit. a DSGVO); du kannst
        jederzeit darauf verzichten. Das Speichern von Informationen auf deinem Gerät und der Zugriff darauf sind für
        die von dir gewünschten Funktionen unbedingt erforderlich (§ 25 Abs. 2 Nr. 2 TDDDG).
      </p>
      {/* ENTWURF: Rechtsgrundlagen für 2.5 und 2.6 (berechtigtes Interesse, vereinbarer Zweck) vor dem Start prüfen lassen. */}
      <p>
        Die Update-Abfrage über unseren Server (Abschnitt 2.5) dient unserem berechtigten Interesse, dir Updates
        bereitzustellen und zu wissen, welche Fassungen noch laufen, damit wir Fehler beheben und alte Fassungen gezielt
        auslaufen lassen können (Art. 6 Abs. 1 lit. f DSGVO); die Zählung selbst enthält keine personenbezogenen Daten.
        Die Summen aus dem Ordo-Konto (Abschnitt 2.6) bilden wir aus Daten, die für den Abgleich ohnehin anfallen. Das
        ist mit dem ursprünglichen Zweck vereinbar (Art. 5 Abs. 1 lit. b, Art. 6 Abs. 4 DSGVO) und dient unserem
        berechtigten Interesse, zu verstehen, wie viele Menschen Ordo nutzen (Art. 6 Abs. 1 lit. f DSGVO); du kannst
        dem widersprechen (Art. 21 DSGVO). Die technischen Protokolle des Servers dienen unserem berechtigten Interesse
        an einem sicheren Betrieb (Art. 6 Abs. 1 lit. f DSGVO).
      </p>
      <p>
        Die freiwillige Nutzungsstatistik (Abschnitt 2.7) beruht auf deiner Einwilligung (Art. 6 Abs. 1 lit. a
        DSGVO; für das Speichern der Statistik-Kennung auf deinem Gerät § 25 Abs. 1 TDDDG). Du kannst sie jederzeit
        in den Einstellungen widerrufen, ohne dass dir dadurch Nachteile entstehen.
      </p>
      <p>
        Du bist nicht verpflichtet, uns oder der App Daten zu geben. Ohne Uni-Kennung kann Ordo allerdings keine
        Dateien und Fristen aus ILIAS abrufen.
      </p>

      <h2>3. Diese Website</h2>

      <h3>3.1 Hosting</h3>
      <p>
        Diese Website liegt bei [HOSTER]. Beim Aufruf verarbeitet der Anbieter technisch notwendige Daten in
        Server-Protokollen: IP-Adresse, Datum und Uhrzeit, aufgerufene Seite, übertragene Datenmenge, die zuvor
        besuchte Seite sowie Browser und Betriebssystem. Das dient dazu, die Seite auszuliefern und vor Missbrauch zu
        schützen; Rechtsgrundlage ist unser berechtigtes Interesse an einer sicheren, funktionierenden Website (Art. 6
        Abs. 1 lit. f DSGVO). Die Protokolle werden nach [ANZAHL] Tagen gelöscht. Mit dem Anbieter besteht ein Vertrag
        zur Auftragsverarbeitung (Art. 28 DSGVO).
      </p>

      <h3>3.2 Keine Cookies, kein Tracking</h3>
      <p>
        Die Website setzt keine Cookies, nutzt keine Analyse- oder Werbedienste und bindet keine Inhalte anderer
        Anbieter ein. Schrift und Bilder kommen vom selben Server wie die Seite.
      </p>

      <h3>3.3 Gemerkte Sprache</h3>
      <p>
        Wählst du über den Sprachlink eine Sprache oder schließt du den Hinweis auf die deutsche Fassung, merkt sich
        dein Browser das im lokalen Speicher (Eintrag „ordo.lang“). Der Eintrag verlässt deinen Browser nicht, und du
        kannst ihn in den Einstellungen deines Browsers löschen. Die Spracheinstellung deines Browsers liest die
        Website nur lokal, um den Hinweis anzuzeigen. Rechtsgrundlage: § 25 Abs. 2 Nr. 2 TDDDG.
      </p>

      <h3>3.4 Download über GitHub</h3>
      <p>
        Der Knopf zum Herunterladen der Mac-App führt zu GitHub (GitHub, Inc., USA). Beim Herunterladen verarbeitet
        GitHub deine IP-Adresse und Verbindungsdaten; es gilt die Datenschutzerklärung von GitHub.
      </p>

      <h3>3.5 Kontakt per E-Mail</h3>
      <p>
        Schreibst du uns, nutzen wir deine Angaben nur, um dir zu antworten. Wir löschen die Nachricht, wenn die Sache
        erledigt ist und keine gesetzliche Pflicht zur Aufbewahrung besteht. Rechtsgrundlage ist Art. 6 Abs. 1 lit. b
        DSGVO bei Fragen zur App, sonst unser berechtigtes Interesse, Anfragen zu beantworten (Art. 6 Abs. 1 lit. f
        DSGVO).
      </p>

      <h2>4. Empfänger und Übermittlung in Drittländer</h2>
      <p>
        Wir geben keine personenbezogenen Daten weiter und verkaufen keine. Hast du ein Ordo-Konto, verarbeitet Supabase
        die Daten deines Kontos in unserem Auftrag (Abschnitt 2.4), ebenso die Update-Abfrage und, wenn du zustimmst,
        die Nutzungsstatistik (Abschnitte 2.5 bis 2.7). Die in den Abschnitten 2 und 3 genannten
        Anbieter erhalten Daten direkt von deinem Gerät, wenn du die jeweilige Funktion nutzt. Einige von ihnen sitzen
        außerhalb der EU, etwa im Vereinigten Königreich (OpenStreetMap Foundation) oder in den USA (GitHub, Google,
        Anthropic). Für das Vereinigte Königreich gibt es einen Angemessenheitsbeschluss der EU-Kommission; für die USA
        gilt ein solcher Beschluss nur für Unternehmen, die nach dem EU-US Data Privacy Framework zertifiziert sind.
      </p>

      <h2>5. Deine Rechte</h2>
      <p>
        Du hast das Recht auf Auskunft (Art. 15 DSGVO), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der
        Verarbeitung (Art. 18) und Datenübertragbarkeit (Art. 20). Verarbeitungen auf Grundlage berechtigter Interessen
        kannst du widersprechen (Art. 21). Eine Einwilligung kannst du jederzeit mit Wirkung für die Zukunft widerrufen
        (Art. 7 Abs. 3).
      </p>
      <p>
        Ohne Konto liegen die Daten der App nur auf deinem Gerät; dort kannst du sie selbst ansehen und löschen. Dein
        Ordo-Konto und seine Daten kannst du in der App löschen; für Auskunft oder eine Kopie der Kontodaten schreib
        uns. Die freiwillige Nutzungsstatistik löschst du, indem du sie in den Einstellungen ausschaltest. Für Daten bei den
        Anbietern aus Abschnitt 2 wende dich bitte an diese. Für alles andere schreib uns an [E-MAIL].
      </p>
      <p>
        Du kannst dich außerdem bei einer Datenschutz-Aufsichtsbehörde beschweren (Art. 77 DSGVO), zum Beispiel bei der
        für uns zuständigen:
      </p>
      <address>
        Landesbeauftragte für Datenschutz und Informationsfreiheit Nordrhein-Westfalen
        <br />
        Postfach 20 04 44, 40102 Düsseldorf
        <br />
        <a href="mailto:poststelle@ldi.nrw.de">poststelle@ldi.nrw.de</a>, <a href="https://www.ldi.nrw.de">www.ldi.nrw.de</a>
      </address>

      <h2>6. Keine automatisierten Entscheidungen</h2>
      <p>Es gibt keine automatisierte Entscheidungsfindung und kein Profiling im Sinne von Art. 22 DSGVO.</p>

      <h2>7. Änderungen</h2>
      <p>
        Wir passen diese Erklärung an, wenn sich die App, die Website oder die Rechtslage ändert. Es gilt die hier
        veröffentlichte Fassung.
      </p>
    </LegalPage>
  );
}
