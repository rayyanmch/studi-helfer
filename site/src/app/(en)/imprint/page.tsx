/*
 * ENTWURF – vor Veröffentlichung prüfen (lassen) und alle Platzhalter ersetzen:
 *   [NAME], [ANSCHRIFT], [E-MAIL], [TELEFON]
 * (Platzhalter bewusst gleich wie auf der deutschen Seite.) Keine Rechtsberatung.
 * Maßgeblich ist das deutsche Impressum (app/(de)/de/impressum/page.tsx); Hinweise zum Ausfüllen stehen dort.
 * Die Kontakt-Adresse dient auch als Support-URL im App Store (Anker #contact).
 */
import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/Legal";
import { dict } from "@/lib/i18n";

const t = dict.en.legal;
export const metadata: Metadata = { title: t.imprint.meta, description: t.imprint.description };

export default function Page() {
  return (
    <LegalPage lang="en" kind="imprint">
      <h2>Information under Section 5 DDG (German Digital Services Act)</h2>
      <address>
        [NAME]
        <br />
        [ANSCHRIFT]
      </address>

      <h2 id={t.contactAnchor}>Contact</h2>
      <p>
        Email: [E-MAIL]
        <br />
        Phone: [TELEFON]
      </p>
      <p>For questions about the app, bugs or ideas, just send us an email.</p>

      <h2>Consumer dispute resolution</h2>
      <p>We are neither willing nor obliged to take part in dispute resolution proceedings before a consumer arbitration board.</p>

      <h2>Independent project</h2>
      <p>
        Ordo is an independent project by students. It is not a service of the University of Cologne, the Kölner
        Studierendenwerk or the developers of ILIAS, and it is neither operated nor endorsed by them. Names and
        trademarks mentioned belong to their respective owners.
      </p>

      <h2>Privacy</h2>
      <p>
        How Ordo and this website handle data is explained in the <Link href={t.privacy.href}>privacy policy</Link>. This
        page is a translation; the{" "}
        <Link href={t.imprint.alternate} hrefLang="de">
          German imprint
        </Link>{" "}
        applies.
      </p>
    </LegalPage>
  );
}
