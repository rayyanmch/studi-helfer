/*
 * ENTWURF – vor Veröffentlichung prüfen (lassen) und alle Platzhalter ersetzen:
 *   [NAME], [ANSCHRIFT], [E-MAIL], [TELEFON]
 * Sorgfältiger Entwurf, keine Rechtsberatung. Prüfliste: mobile/APPSTORE.md („Offene Punkte vor dem Einreichen“).
 *
 * Hinweise zum Ausfüllen (§ 5 DDG):
 * - [ANSCHRIFT] muss eine ladungsfähige Anschrift sein (Straße, Hausnummer, PLZ, Ort), kein Postfach.
 * - Betreiben Rayyan und Mika Ordo gemeinsam, kann das eine GbR sein: dann den Namen der GbR, beide
 *   Gesellschafter als Vertretungsberechtigte und ggf. das Gesellschaftsregister nennen. Bei einer UG/GmbH:
 *   Firma, Rechtsform, Geschäftsführer, Registergericht und Registernummer.
 * - Umsatzsteuer-Identifikationsnummer nur angeben, wenn es eine gibt (§ 5 Abs. 1 Nr. 6 DDG).
 * - „Verantwortlich nach § 18 Abs. 2 MStV“ nur ergänzen, wenn die Website journalistisch-redaktionelle
 *   Inhalte bekommt (z. B. ein Blog); für eine reine Produktseite in der Regel nicht nötig.
 * - Kein Link mehr zur EU-Plattform zur Online-Streitbeilegung: Sie ist seit 20.07.2025 abgeschaltet.
 * - Die Kontakt-Adresse dient auch als Support-URL im App Store (Anker #kontakt).
 */
import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/Legal";
import { dict } from "@/lib/i18n";

const t = dict.de.legal;
export const metadata: Metadata = { title: t.imprint.meta, description: t.imprint.description };

export default function Page() {
  return (
    <LegalPage lang="de" kind="imprint">
      <h2>Angaben gemäß § 5 DDG</h2>
      <address>
        [NAME]
        <br />
        [ANSCHRIFT]
      </address>

      <h2 id={t.contactAnchor}>Kontakt</h2>
      <p>
        E-Mail: [E-MAIL]
        <br />
        Telefon: [TELEFON]
      </p>
      <p>Bei Fragen zur App, Fehlern oder Wünschen schreib uns gern eine E-Mail.</p>

      <h2>Verbraucherstreitbeilegung</h2>
      <p>
        Wir sind nicht bereit und nicht verpflichtet, an Streitbeilegungsverfahren vor einer
        Verbraucherschlichtungsstelle teilzunehmen.
      </p>

      <h2>Unabhängiges Projekt</h2>
      <p>
        Ordo ist ein unabhängiges Projekt von Studierenden. Es ist kein Angebot der Universität zu Köln, des Kölner
        Studierendenwerks oder der Entwicklerinnen und Entwickler von ILIAS und wird von ihnen weder betrieben noch
        unterstützt. Genannte Namen und Marken gehören ihren jeweiligen Inhabern.
      </p>

      <h2>Datenschutz</h2>
      <p>
        Wie Ordo und diese Website mit Daten umgehen, steht in der <Link href={t.privacy.href}>Datenschutzerklärung</Link>.
      </p>
    </LegalPage>
  );
}
