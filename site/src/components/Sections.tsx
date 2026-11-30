import Link from "next/link";
import { Lock } from "lucide-react";
import { AppIcon, DownloadButtons, H2, Lead, Section } from "./ui";
import { LangLink } from "./LangHint";
import { dict, type Lang } from "@/lib/i18n";
import type { Tone } from "@/lib/week";

const STEP_TONES: Tone[] = ["blue", "orange", "green"];

export function Setup({ lang }: { lang: Lang }) {
  const t = dict[lang].setup;
  return (
    <Section id="setup" className="pt-[200px]">
      <H2 className="max-w-[12em]">{t.title}</H2>
      <ol className="m-0 mt-14 grid list-none gap-10 p-0 md:grid-cols-3">
        {t.steps.map((s, i) => (
          <li key={s.title} className="flex flex-col gap-3 border-t-2 pt-6" style={{ borderColor: `var(--c-${STEP_TONES[i]})` }}>
            <span className="tnum text-[15px] font-semibold" style={{ color: `var(--c-${STEP_TONES[i]})` }}>
              {i + 1}
            </span>
            <span className="text-[22px] font-semibold tracking-[-0.01em]">{s.title}</span>
            <span className="text-[17px] leading-[1.5] text-muted">{s.text}</span>
          </li>
        ))}
      </ol>
    </Section>
  );
}

export function Privacy({ lang }: { lang: Lang }) {
  const t = dict[lang].privacy;
  return (
    <Section id="privacy" className="pt-[200px]">
      <Lock aria-hidden size={30} strokeWidth={1.6} className="text-muted" />
      <p className="m-0 mt-7 max-w-[22em] text-[clamp(28px,3.6vw,46px)] leading-[1.15] font-medium tracking-[-0.03em] text-balance">
        {t.strong} <span className="text-muted">{t.rest}</span>
      </p>
    </Section>
  );
}

export function Download({ lang }: { lang: Lang }) {
  const t = dict[lang].download;
  return (
    <Section id="download" className="flex flex-col items-center pt-[220px] pb-40 text-center">
      <AppIcon size={124} className="shadow-[0_24px_48px_-20px_rgb(var(--shadow-color)/0.5)]" />
      <h2 className="m-0 mt-9 text-[clamp(44px,6vw,80px)] leading-none font-medium tracking-[-0.045em]">{t.title}</h2>
      <Lead className="mt-5 max-w-[28em] text-[20px]">{t.lead}</Lead>
      <div className="mt-9">
        <DownloadButtons lang={lang} align="center" />
      </div>
      <p className="m-0 mt-4 text-sm text-muted">{t.note}</p>
    </Section>
  );
}

/** `alternate`: dieselbe Seite in der anderen Sprache (Rechtstexte), sonst führt der Sprachlink zur Startseite. */
export function Footer({ lang, alternate }: { lang: Lang; alternate?: string }) {
  const t = dict[lang].footer;
  const legal = dict[lang].legal;
  return (
    <footer className="mx-auto max-w-[1160px] px-6 sm:px-8">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-line pt-7 pb-10 text-sm text-muted">
        <span>{t.made}</span>
        <nav aria-label={t.legalLabel} className="ml-auto flex flex-wrap gap-6">
          <Link href={legal.privacy.href} className="text-muted hover:text-ink">
            {t.privacy}
          </Link>
          <Link href={legal.imprint.href} className="text-muted hover:text-ink">
            {t.imprint}
          </Link>
          <Link href={`${legal.imprint.href}#${legal.contactAnchor}`} className="text-muted hover:text-ink">
            {t.contact}
          </Link>
          <LangLink lang={lang} href={alternate} />
        </nav>
      </div>
    </footer>
  );
}
