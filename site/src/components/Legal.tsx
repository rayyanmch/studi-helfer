import type { ReactNode } from "react";
import Link from "next/link";
import { AppIcon } from "./ui";
import { LangLink } from "./LangHint";
import { Footer } from "./Sections";
import { dict, type Lang } from "@/lib/i18n";

// Grundgerüst für Datenschutz und Impressum: schlichte Kopfzeile (Logo → Startseite, Sprachlink zur
// selben Seite in der anderen Sprache), Text in einer Spalte, Fuß wie auf der Startseite.
// Der Text selbst steht in den Seiten unter app/(en) und app/(de)/de; Gestaltung über .legal in globals.css.

export function LegalPage({
  lang,
  kind,
  updated,
  children,
}: {
  lang: Lang;
  kind: "privacy" | "imprint";
  /** Datum der Fassung, z. B. „[DATUM]“ bis zur Veröffentlichung */
  updated?: string;
  children: ReactNode;
}) {
  const t = dict[lang];
  const page = t.legal[kind];
  return (
    <>
      <header className="mx-auto flex w-full max-w-[1160px] items-center gap-6 px-6 pt-8 sm:px-8">
        <Link
          href={t.nav.home}
          className="flex flex-none items-center gap-2.5 text-[17px] font-semibold tracking-[-0.01em] text-ink"
        >
          <AppIcon size={26} />
          Ordo
        </Link>
        <LangLink lang={lang} href={page.alternate} className="ml-auto text-sm text-muted hover:text-ink" />
      </header>
      <main id="top" className="mx-auto w-full max-w-[1160px] px-6 pt-20 pb-32 sm:px-8 sm:pt-28">
        <article className="max-w-[720px]">
          <h1 className="m-0 text-[clamp(40px,6vw,72px)] leading-[1.02] font-medium tracking-[-0.04em] text-balance">
            {page.title}
          </h1>
          {updated && (
            <p className="m-0 mt-5 text-[15px] text-muted">
              {t.legal.updated}: {updated}
            </p>
          )}
          <div className="legal mt-14">{children}</div>
        </article>
      </main>
      <Footer lang={lang} alternate={page.alternate} />
    </>
  );
}

/** Ein Dienst, mit dem sich die App verbindet: Name, Adresse, dann der Text */
export function Service({ name, host, children }: { name: string; host?: string; children: ReactNode }) {
  return (
    <>
      <h3>{name}</h3>
      {host && <p className="host">{host}</p>}
      {children}
    </>
  );
}
