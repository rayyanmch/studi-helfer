/*
 * ENTWURF – vor Veröffentlichung prüfen (lassen) und alle Platzhalter ersetzen:
 *   [NAME], [ANSCHRIFT], [E-MAIL], [HOSTER], [ANZAHL], [DATUM], [BACKUP-TAGE], [LOG-TAGE]
 * (Platzhalter bewusst gleich wie auf der deutschen Seite, damit ein Suchen/Ersetzen beide trifft.)
 * Mail-Dienst für den Anmeldecode: vorerst Gmail; beim Wechsel (z. B. Resend) beide Seiten anpassen.
 * Sorgfältiger Entwurf, keine Rechtsberatung. Prüfliste und offene Punkte: mobile/APPSTORE.md.
 * Übersetzung der deutschen Fassung (app/(de)/de/datenschutz/page.tsx); beide inhaltlich gleich halten.
 * Diese Seite ist die Datenschutz-URL für App Store Connect (englischer Eintrag).
 */
import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage, Service } from "@/components/Legal";
import { dict } from "@/lib/i18n";

const t = dict.en.legal.privacy;
export const metadata: Metadata = { title: t.meta, description: t.description };

export default function Page() {
  return (
    <LegalPage lang="en" kind="privacy" updated="[DATUM]">
      <p>
        Ordo is an app for students at the University of Cologne, for iPad and Mac. This page explains which data is
        processed where. Ordo is an independent project and not a service of the University of Cologne.
      </p>

      <ul className="summary">
        <li>
          Ordo works without an account. Only if you create an optional Ordo account does Ordo keep your app data in
          sync between your devices through our server in Stockholm (EU). Without an account, we receive no data about
          you from the app, unless you agree to share usage statistics.
        </li>
        <li>
          Your university password is kept only in your device’s Keychain and is only sent to the University of
          Cologne (ILIAS and, if you connect it, your university mailbox).
        </li>
        <li>
          Your course files and emails always stay on your device. Ordo finds deadlines and class times with fixed
          rules on the device, without AI.
        </li>
        <li>
          No ads and no third-party analytics tools. The app only sends usage statistics if you agree, and you can turn
          them off at any time. The website sets no cookies.
        </li>
        <li>
          For some features the app connects directly to the services listed below, for example for the canteen menu,
          the weather and the map.
        </li>
      </ul>

      <h2>1. Controller</h2>
      <p>The controller under the General Data Protection Regulation (GDPR) for this website and the Ordo app is:</p>
      <address>
        [NAME]
        <br />
        [ANSCHRIFT]
        <br />
        Email: [E-MAIL]
      </address>
      <p>We have not appointed a data protection officer because we are not required to.</p>

      <h2>2. The Ordo app</h2>
      <p>
        Ordo is available for iPad and Mac. Everything here applies to both versions. Section 2.8 lists what only the
        Mac version does, section 2.4 the optional Ordo account, sections 2.5 to 2.7 usage figures and the optional
        usage statistics.
      </p>

      <h3>2.1 What stays on your device</h3>
      <p>Ordo stores the following only on your device:</p>
      <ul>
        <li>your university username and password, in the iPadOS or macOS Keychain,</li>
        <li>
          your course files in the “Uni” folder (on iPad in the Files app under “On My iPad › Ordo”, on Mac in the
          folder you chose, initially “Uni” in your home folder),
        </li>
        <li>your courses, deadlines, timetable, your own events, what you ticked off, and your settings,</li>
        <li>the emails in your university mailbox, if you connect it (as a cache).</li>
      </ul>
      <p>
        Without an Ordo account, this data is not transferred to us, and we have no access to it. With an account,
        section 2.4 applies.
      </p>
      <p>
        Ordo reads deadlines, exam dates and class times from your ILIAS calendar and your course files using fixed
        rules, directly on the device. It also checks your emails with fixed rules for notes such as cancelled or
        moved classes. Nothing is sent to an AI or to us for this.
      </p>
      <p>
        Ordo schedules reminders before deadlines and exams as notifications on your device. There is no push server
        for this. Whether Ordo may show notifications is up to you in your device’s settings.
      </p>

      <h3>2.2 Connections made by the app</h3>
      <p>
        For its features, the app fetches data directly from the services below. For technical reasons, each provider
        receives your IP address and usual connection data, such as the time, the requested address and an
        identifier of the app or system. We do not receive this data. Each provider is responsible for its own
        processing, and its privacy policy applies. Connections are encrypted (HTTPS or TLS); only for calendar
        subscriptions does this depend on the link you enter.
      </p>

      <Service name="ILIAS at the University of Cologne" host="www.ilias.uni-koeln.de">
        <p>
          Purpose: signing in with your university account, listing your courses, downloading your course files and
          dates from your ILIAS calendar. What is sent: your username, your password and the same requests your browser
          would send to ILIAS. Ordo reads the subscription address of your ILIAS calendar fresh each time and does not
          store it. If you turned it on, Ordo also checks for new files in the background; on iPad, iPadOS decides
          when. Provider: University of Cologne.
        </p>
      </Service>

      <Service name="University mailbox, only if you connect it" host="imap.uni-koeln.de, smtp-auth.uni-koeln.de">
        <p>
          Purpose: reading, answering and writing email. Ordo signs in with the same university username and password,
          downloads your emails and sends the emails you write. Provider: University of Cologne (IT Center, formerly
          RRZK).
        </p>
      </Service>

      <Service name="Calendar subscriptions, only if you add a link">
        <p>
          Purpose: events from calendars you add yourself by link, for example from KLIPS or Google Calendar. Ordo
          fetches the address you entered. Provider: the service the link comes from.
        </p>
      </Service>

      <Service name="Canteen menu: CloudMensa" host="app.cloudmensa.io">
        <p>
          Purpose: menus and photos for the canteens of the Kölner Studierendenwerk, which publishes its menu through
          CloudMensa. Only the request for the menu (canteen and dates) is sent, nothing about you. Your preferences,
          such as vegan, stay on the device.
        </p>
      </Service>

      <Service name="Weather: Open-Meteo" host="api.open-meteo.com">
        <p>Purpose: the weather forecast for Cologne. What is sent: the fixed coordinates of the university, not your location.</p>
      </Service>

      <Service name="Map and places: OpenStreetMap" host="tile.openstreetmap.org, overpass-api.de, overpass.kumi.systems">
        <p>
          Purpose: a map and places to study (libraries, canteens) around the university. Map images come from the
          OpenStreetMap Foundation, place data from Overpass servers. What is sent: the visible map area or the area
          around the university. Ordo does not ask for your location.
        </p>
      </Service>

      <Service name="Apple">
        <p>
          You get Ordo through the App Store, for which Apple is responsible. When you tap “Route”, Ordo opens Apple
          Maps with the destination; web pages such as “Open in ILIAS” open in your browser. Their privacy terms apply
          there.
        </p>
        <p>
          If you allowed sharing analytics with app developers in your device’s settings, Apple provides us with crash
          reports and aggregated usage figures without names. If you take part in a test through TestFlight, we see the
          details you were invited with (name, email address) as well as crash reports and feedback you send yourself.
        </p>
      </Service>

      <h3>2.3 How long data is kept</h3>
      <p>Data on your device stays there until you delete it:</p>
      <ul>
        <li>
          When you sign out of Ordo, it deletes your password from the Keychain and stops automatic checks. Downloaded
          files stay in your folder until you delete them.
        </li>
        <li>
          When you delete the app on iPad, iPadOS removes its data, including the Ordo folder. iPadOS may keep Keychain
          entries on the device, so sign out first if you want to be sure.
        </li>
        <li>
          On Mac, the app’s data is in “Library/Application Support/Studi-Helfer” in your home folder and the files are
          in your Uni folder. You can delete both at any time.
        </li>
      </ul>
      <p>
        Without an Ordo account, nothing about you from the app is stored by us, except the optional usage statistics
        if you agreed to them (section 2.7).
      </p>

      <h3>2.4 Ordo account and sync (optional)</h3>
      <p>
        You can use Ordo without an account. If you want the same state on your Mac and iPad, you can create an Ordo
        account with your email address. Ordo then stores the following in your account on our server:
      </p>
      <ul>
        <li>your email address, a user ID and your devices (device name, type, app version, last sync),</li>
        <li>
          what you ticked off, your own and hidden events, your chosen class times, course names and colours, which
          files you have seen, and calendar links you added,
        </li>
        <li>
          your study data: flashcard progress and review counts, summaries and flashcards made from your files, study
          sheets and cheat sheets (including the PDF), glossary entries and week titles,
        </li>
        <li>app settings such as your canteen preferences or how lists are grouped.</li>
      </ul>
      <p>
        Never stored on our server: your university password, your course files, your emails and your Google account.
        Ordo only sends changes, always encrypted (HTTPS).
      </p>
      <p>
        We use Supabase (Supabase, Inc., USA) as our processor, with servers in Stockholm, Sweden (EU). We have a
        data processing agreement with Supabase (Art. 28 GDPR) that includes the EU standard contractual clauses. The
        sign-in code is sent by email through Google’s mail service (Gmail, Google Ireland Limited); Google receives your email address and the code.
      </p>
      <p>
        We keep this data as long as you have the account. You can delete the account in the app at any time (Settings
        › Account › Delete account). This immediately deletes everything stored for it on our server; backups are
        overwritten after [BACKUP-TAGE] days at the latest. Signing out or deleting the account does not change the
        data on your devices.
      </p>

      <h3>2.5 Update check of the Mac app</h3>
      <p>
        While the Mac app is running, it checks about once an hour whether a new version is available. This request
        goes to our server at Supabase in Stockholm, Sweden (EU) (section 2.4). The server fetches the details of
        the newest version from GitHub and passes them on to the app unchanged. The app only sends the platform
        (“mac”), the update channel and its version number.
      </p>
      <p>
        We count per hour how many requests arrive for which platform, channel and version. We do not store an
        identifier, your IP address or other characteristics of your device; individual devices cannot be told apart
        in these figures. If our server cannot be reached, the app asks GitHub directly. The update itself is always
        downloaded from GitHub (section 2.8).
      </p>

      <h3>2.6 Usage figures from the Ordo account</h3>
      <p>
        For sync, your account already stores when each of your devices last synced (section 2.4). Once a day, our
        server calculates totals from this: how many devices and accounts were active in the last 1, 7 and 30 days,
        broken down by platform and app version. Only these totals are stored, no history per device or account. They
        show us how many people use Ordo and which versions are still in use.
      </p>

      <h3>2.7 Optional usage statistics</h3>
      <p>
        Only if you agree does the app send usage statistics to our server at Supabase in Stockholm, Sweden (EU).
        You are asked at the end of setup or once on the start page; “Share stats” and “No thanks” are equal choices,
        and nothing is preselected. You can turn the statistics on and off at any time in Settings under “Privacy”
        (“Share anonymous usage stats”). They do not depend on the Ordo account or any other feature.
      </p>
      <p>
        When you agree, the app creates a random statistics ID. It is not linked to your Ordo account, the device ID
        used for sync, your name or your university username. Together with this ID, the app sends:
      </p>
      <ul>
        <li>
          the app version, the platform (Mac or iPad), the operating system version without its patch number (for
          example “macOS 26.1”) and your university (“uni-koeln”),
        </li>
        <li>that the app was opened on a given day (once a day),</li>
        <li>which areas you open, such as “Mail” or “Calendar” (each area at most once an hour),</li>
        <li>
          whether fetching from ILIAS worked: the result, an error code, how long it took, what started it and how
          many new files there were,
        </li>
        <li>
          which study features you use (such as learning flashcards, opening or creating study sheets, the glossary,
          export), that you signed in to, signed out of or deleted your Ordo account (without the address), and error
          codes for unexpected errors.
        </li>
      </ul>
      <p>
        Never included: names of courses and files, the content of emails, search terms, your university username or
        email address, locations on your device and free text. The app only sends fixed words and numbers, and our
        server discards everything else. We do not store your IP address for this.
      </p>
      <p>
        Until they are sent, the entries wait in a queue on your device; the app sends them in batches about every
        five minutes. We delete the individual entries after 90 days; after that, only daily totals without an ID
        remain (for example “this many devices opened the calendar today”). If you turn the statistics off, the app
        deletes the ID and the queue on your device and has the ID and all entries stored with it deleted on our
        server; if your device is offline at that moment, it does so later. Daily totals without an ID remain.
      </p>
      <p>
        For sections 2.4 to 2.7, the following also applies: like any server, Supabase briefly logs requests for
        operation and security, including the IP address. These technical logs are deleted after [LOG-TAGE] days; we
        do not use them for statistics.
      </p>

      <h3>2.8 Mac version only</h3>
      <Service name="Updates through GitHub" host="github.com">
        <p>
          The Mac app checks for a new version through our server (section 2.5) or, if it cannot be reached, directly
          at GitHub (GitHub, Inc., USA). It downloads the update from GitHub. GitHub receives your IP address and
          connection data.
        </p>
      </Service>
      <Service name="Google account, only if you connect it">
        <p>
          If you connect a Google account, the app fetches your Google Calendar and Gmail mailbox directly through
          Google’s interfaces, changes emails when you ask it to (for example, archiving) and sends the emails you
          write. You sign in in your browser; the access key is stored encrypted on your Mac. Emails and events stay on
          your Mac. You can disconnect in the app and revoke access in your Google account. Google’s privacy policy
          applies.
        </p>
      </Service>
      <Service name="Study area (currently Mac only)">
        <p>
          Only when you explicitly ask for a summary, study sheet, flashcards or study help does Ordo send the text of
          the files you chose to Claude by Anthropic (Anthropic, PBC, USA). This happens through the Claude Code
          program on your Mac and your own Claude account; Anthropic’s terms and privacy policy apply. Your password is
          never sent. Ordo stores the results on your Mac. On iPad you can view and learn what you created on your Mac if you sync
          it with your Ordo account; creating new content is currently only possible on Mac.
        </p>
      </Service>
      <Service name="University VPN">
        <p>
          The VPN assistant only controls the VPN program on your Mac (for example Cisco Secure Client). You sign in to
          the university yourself in your browser. Ordo sends nothing to us.
        </p>
      </Service>

      <h3>2.9 Legal bases</h3>
      <p>
        Where personal data is processed under our responsibility when you use the app, this serves to provide the
        features you use, including the optional Ordo account and sync (Art. 6(1)(b) GDPR). The Mac version only sends the text of files to Anthropic when you
        explicitly ask for it (Art. 6(1)(a) GDPR); you can always choose not to. Storing information on your device
        and accessing it is strictly necessary for the features you request (Section 25(2) no. 2 of the German TDDDG).
      </p>
      {/* ENTWURF: Rechtsgrundlagen für 2.5 und 2.6 (berechtigtes Interesse, vereinbarer Zweck) vor dem Start prüfen lassen. */}
      <p>
        The update check through our server (section 2.5) serves our legitimate interest in providing you with updates
        and knowing which versions are still running, so that we can fix bugs and phase out old versions in a planned
        way (Art. 6(1)(f) GDPR); the count itself contains no personal data. We calculate the totals from the Ordo
        account (section 2.6) from data that sync needs anyway. This is compatible with the original purpose (Art.
        5(1)(b), Art. 6(4) GDPR) and serves our legitimate interest in understanding how many people use Ordo (Art.
        6(1)(f) GDPR); you can object to it (Art. 21 GDPR). The server’s technical logs serve our legitimate interest
        in secure operation (Art. 6(1)(f) GDPR).
      </p>
      <p>
        The optional usage statistics (section 2.7) are based on your consent (Art. 6(1)(a) GDPR; for storing the
        statistics ID on your device, Section 25(1) TDDDG). You can withdraw it at any time in Settings, without any
        disadvantage to you.
      </p>
      <p>
        You are not obliged to provide data to us or the app. Without a university account, however, Ordo cannot
        fetch files and deadlines from ILIAS.
      </p>

      <h2>3. This website</h2>

      <h3>3.1 Hosting</h3>
      <p>
        This website is hosted by [HOSTER]. When you visit it, the host processes technically necessary data in server
        logs: IP address, date and time, the page requested, the amount of data transferred, the previous page, and
        browser and operating system. This is needed to deliver the site and protect it from abuse; the legal basis is
        our legitimate interest in a secure, working website (Art. 6(1)(f) GDPR). The logs are deleted after [ANZAHL]
        days. We have a data processing agreement with the host (Art. 28 GDPR).
      </p>

      <h3>3.2 No cookies, no tracking</h3>
      <p>
        The website sets no cookies, uses no analytics or advertising services and embeds no content from other
        providers. Fonts and images come from the same server as the page.
      </p>

      <h3>3.3 Remembered language</h3>
      <p>
        If you pick a language with the language link or close the note about the German version, your browser
        remembers this in its local storage (entry “ordo.lang”). The entry never leaves your browser, and you can
        delete it in your browser’s settings. The website reads your browser’s language setting only locally, to
        decide whether to show the note. Legal basis: Section 25(2) no. 2 TDDDG.
      </p>

      <h3>3.4 Download through GitHub</h3>
      <p>
        The button for downloading the Mac app leads to GitHub (GitHub, Inc., USA). When you download, GitHub processes
        your IP address and connection data; GitHub’s privacy policy applies.
      </p>

      <h3>3.5 Contact by email</h3>
      <p>
        If you write to us, we use your details only to reply. We delete the message once the matter is settled and no
        legal retention duty applies. The legal basis is Art. 6(1)(b) GDPR for questions about the app, otherwise our
        legitimate interest in answering enquiries (Art. 6(1)(f) GDPR).
      </p>

      <h2>4. Recipients and transfers outside the EU</h2>
      <p>
        We do not pass on or sell personal data. If you have an Ordo account, Supabase processes your account data on
        our behalf (section 2.4), as well as the update check and, if you agree, the usage statistics (sections 2.5 to
        2.7). The providers named in sections 2 and 3 receive data directly from
        your device when you use the feature in question. Some of them are based outside the EU, for example in the
        United Kingdom (OpenStreetMap Foundation) or in the USA (GitHub, Google, Anthropic). For the United Kingdom
        there is an adequacy decision by the European Commission; for the USA, such a decision only covers companies
        certified under the EU-US Data Privacy Framework.
      </p>

      <h2>5. Your rights</h2>
      <p>
        You have the right of access (Art. 15 GDPR), rectification (Art. 16), erasure (Art. 17), restriction of
        processing (Art. 18) and data portability (Art. 20). You can object to processing based on legitimate interests
        (Art. 21). You can withdraw consent at any time with effect for the future (Art. 7(3)).
      </p>
      <p>
        Without an account, the app’s data is only on your device, where you can view and delete it yourself. You can
        delete your Ordo account and its data in the app; for access or a copy of your account data, write to us. You
        delete the optional usage statistics by turning them off in Settings. For data held by the
        providers in section 2, please contact them. For anything else, write to us at [E-MAIL].
      </p>
      <p>
        You can also lodge a complaint with a data protection supervisory authority (Art. 77 GDPR), for example the one
        responsible for us:
      </p>
      <address>
        Landesbeauftragte für Datenschutz und Informationsfreiheit Nordrhein-Westfalen
        <br />
        Postfach 20 04 44, 40102 Düsseldorf, Germany
        <br />
        <a href="mailto:poststelle@ldi.nrw.de">poststelle@ldi.nrw.de</a>, <a href="https://www.ldi.nrw.de">www.ldi.nrw.de</a>
      </address>

      <h2>6. No automated decisions</h2>
      <p>There is no automated decision-making or profiling within the meaning of Art. 22 GDPR.</p>

      <h2>7. Changes</h2>
      <p>
        We update this policy when the app, the website or the law changes. The version published here applies. This
        is a translation; if it differs from the{" "}
        <Link href={t.alternate} hrefLang="de">
          German version
        </Link>
        , the German version applies.
      </p>
    </LegalPage>
  );
}
