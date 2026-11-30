// Alle Texte der Website in beiden Sprachen. Die Mockups der App bleiben englisch,
// weil die App englisch ist; übersetzt wird nur, was die Website selbst sagt.

export type Lang = "en" | "de";

const en = {
  meta: {
    title: "Ordo: uni, sorted",
    description:
      "Ordo puts your ILIAS and Moodle files, deadlines and exams on your Mac, sorted and on time. Sign in once with your uni account.",
    og: "New slides land in the right folder on your Mac. Deadlines land in your week.",
  },
  nav: {
    home: "/",
    other: { label: "Deutsch", href: "/de", lang: "de" as Lang },
    download: "Download for Mac",
    appStore: "Mac App Store",
    linksLabel: "Sections",
    links: [
      { id: "app", label: "App" },
      { id: "files", label: "Files" },
      { id: "deadlines", label: "Deadlines" },
      { id: "reminders", label: "Reminders" },
      { id: "setup", label: "Setup" },
    ],
  },
  hero: {
    first: "Uni,",
    word: "sorted",
    size: "text-[clamp(64px,10vw,148px)]",
    sub: "New slides land in the right folder on your Mac. Deadlines land in your week. You stop digging through ILIAS and Moodle.",
    trust: ["For Macs with Apple silicon", "Works with ILIAS and Moodle", "Your password stays in the Keychain"],
  },
  stage: {
    in: "In",
    platform: "Learning platform",
    onMac: "On your Mac",
    caption: "Sorted at 07:00, while you were asleep. Spotlight finds them too.",
  },
  fine: {
    title: "Then it reads the fine print.",
    lead: "Ordo finds deadlines and exam dates in your course calendar and inside your exercise sheets, and puts them into your week. Every date says where it was found.",
  },
  live: {
    title: "Everything you'd otherwise have five tabs open for.",
    tabsLabel: "Parts of the app",
    sample: "Sample data",
    tabs: { files: "Files", deadlines: "Deadlines", calendar: "Calendar", mail: "Mail", mensa: "Mensa", study: "Study" },
  },
  reminders: {
    title: "And taps you on the shoulder.",
    lead: "The evening before a deadline and three hours before. A week before each exam, with a nudge to register, because being in the course is not enough.",
  },
  stop: {
    title: "Things you can stop doing",
    lines: [
      { text: "Checking for new slides.", note: "Ordo fetches them every morning, even when it is closed." },
      { text: "Downloading Blatt_04 (2).pdf.", note: "Files land on your Mac, one folder per course." },
      { text: "Copying deadlines into a calendar.", note: "Found in your course calendar and inside your sheets." },
      { text: "Missing the exam registration.", note: "Ordo asks weeks ahead whether you registered." },
    ],
  },
  setup: {
    title: "Set up once. Then forget about it.",
    steps: [
      {
        title: "Sign in with your uni account.",
        text: "The same login as ILIAS or Moodle. Your password goes into your Mac's Keychain and nowhere else.",
      },
      {
        title: "Tap your courses.",
        text: "Ordo suggests this semester's courses. Lecture, exercise and your group become one course.",
      },
      {
        title: "That's it.",
        text: "Files and deadlines stay up to date on their own. The first download tells you how long it will take.",
      },
    ],
  },
  privacy: {
    strong: "Your password stays on your Mac.",
    rest: "Deadlines are found without AI. Files only leave your Mac when you ask for study help.",
  },
  download: {
    title: "Ordo for Mac",
    lead: "Sign in with your uni account, tap your courses, done. Ordo keeps itself up to date.",
    note: "For Macs with Apple silicon. Works with ILIAS and Moodle.",
  },
  footer: {
    made: "Made by two students in Cologne.",
    legalLabel: "Legal",
    privacy: "Privacy",
    imprint: "Imprint",
    contact: "Contact",
  },
  // Rechtstexte: Seiten-Titel und Adressen. Der Text selbst steht in den Seiten (app/(en)/privacy, app/(en)/imprint),
  // damit ihn jemand am Stück prüfen kann.
  legal: {
    updated: "Last updated",
    privacy: {
      href: "/privacy",
      alternate: "/de/datenschutz",
      title: "Privacy policy",
      meta: "Ordo: privacy policy",
      description: "How Ordo handles your data: what stays on your device and which services the app connects to.",
    },
    imprint: {
      href: "/imprint",
      alternate: "/de/impressum",
      title: "Imprint",
      meta: "Ordo: imprint",
      description: "Legal notice for Ordo and this website.",
    },
    contactAnchor: "contact",
  },
};

export type Dict = typeof en;

const de: Dict = {
  meta: {
    title: "Ordo: Uni, sortiert",
    description:
      "Ordo legt deine Dateien, Fristen und Klausuren aus ILIAS und Moodle auf deinen Mac, sortiert und rechtzeitig. Einmal mit dem Uni-Konto anmelden.",
    og: "Neue Folien landen im richtigen Ordner auf deinem Mac. Fristen landen in deiner Woche.",
  },
  nav: {
    home: "/de",
    other: { label: "English", href: "/", lang: "en" },
    download: "Für Mac laden",
    appStore: "Mac App Store",
    linksLabel: "Abschnitte",
    links: [
      { id: "app", label: "App" },
      { id: "files", label: "Dateien" },
      { id: "deadlines", label: "Fristen" },
      { id: "reminders", label: "Erinnerungen" },
      { id: "setup", label: "Einrichtung" },
    ],
  },
  hero: {
    first: "Uni,",
    word: "sortiert",
    size: "text-[clamp(60px,9.4vw,136px)]",
    sub: "Neue Folien landen im richtigen Ordner auf deinem Mac. Fristen landen in deiner Woche. Du musst dich nicht mehr durch ILIAS und Moodle klicken.",
    trust: ["Für Macs mit Apple Silicon", "Funktioniert mit ILIAS und Moodle", "Passwort bleibt im Schlüsselbund"],
  },
  stage: {
    in: "In",
    platform: "Lernplattform",
    onMac: "Auf deinem Mac",
    caption: "Um 07:00 sortiert, während du noch geschlafen hast. Spotlight findet sie auch.",
  },
  fine: {
    title: "Dann liest es das Kleingedruckte.",
    lead: "Ordo findet Abgabetermine und Klausurdaten im Kurskalender und in deinen Übungsblättern und trägt sie in deine Woche ein. Bei jedem Termin steht, wo er gefunden wurde.",
  },
  live: {
    title: "Alles, wofür du sonst fünf Seiten offen hast.",
    tabsLabel: "Bereiche der App",
    sample: "Beispieldaten",
    tabs: { files: "Dateien", deadlines: "Fristen", calendar: "Kalender", mail: "Mail", mensa: "Mensa", study: "Lernen" },
  },
  reminders: {
    title: "Und tippt dir auf die Schulter.",
    lead: "Am Abend vor einer Abgabe und drei Stunden vorher. Eine Woche vor jeder Klausur, mit der Frage, ob du angemeldet bist. Im Kurs eingetragen zu sein, reicht nämlich nicht.",
  },
  stop: {
    title: "Was du dir sparen kannst",
    lines: [
      { text: "Nach neuen Folien suchen.", note: "Ordo holt sie jeden Morgen, auch wenn die App zu ist." },
      { text: "Blatt_04 (2).pdf herunterladen.", note: "Dateien landen auf deinem Mac, ein Ordner pro Kurs." },
      { text: "Fristen in den Kalender abtippen.", note: "Gefunden im Kurskalender und in deinen Blättern." },
      { text: "Die Klausuranmeldung verpassen.", note: "Ordo fragt Wochen vorher, ob du angemeldet bist." },
    ],
  },
  setup: {
    title: "Einmal einrichten. Dann vergessen.",
    steps: [
      {
        title: "Mit dem Uni-Konto anmelden.",
        text: "Dieselbe Anmeldung wie bei ILIAS oder Moodle. Dein Passwort liegt im Schlüsselbund deines Macs und nirgends sonst.",
      },
      {
        title: "Kurse antippen.",
        text: "Ordo schlägt die Kurse dieses Semesters vor. Vorlesung, Übung und deine Gruppe werden zu einem Kurs.",
      },
      {
        title: "Fertig.",
        text: "Dateien und Fristen bleiben von selbst aktuell. Beim ersten Laden siehst du, wie lange es dauert.",
      },
    ],
  },
  privacy: {
    strong: "Dein Passwort bleibt auf deinem Mac.",
    rest: "Fristen findet Ordo ohne KI. Dateien verlassen deinen Mac nur, wenn du Lernhilfe möchtest.",
  },
  download: {
    title: "Ordo für Mac",
    lead: "Mit dem Uni-Konto anmelden, Kurse antippen, fertig. Ordo hält sich selbst aktuell.",
    note: "Für Macs mit Apple Silicon. Funktioniert mit ILIAS und Moodle.",
  },
  footer: {
    made: "Gemacht von zwei Studierenden in Köln.",
    legalLabel: "Rechtliches",
    privacy: "Datenschutz",
    imprint: "Impressum",
    contact: "Kontakt",
  },
  legal: {
    updated: "Stand",
    privacy: {
      href: "/de/datenschutz",
      alternate: "/privacy",
      title: "Datenschutzerklärung",
      meta: "Ordo: Datenschutzerklärung",
      description: "Wie Ordo mit deinen Daten umgeht: was auf deinem Gerät bleibt und mit welchen Diensten sich die App verbindet.",
    },
    imprint: {
      href: "/de/impressum",
      alternate: "/imprint",
      title: "Impressum",
      meta: "Ordo: Impressum",
      description: "Impressum von Ordo und dieser Website.",
    },
    contactAnchor: "kontakt",
  },
};

export const dict: Record<Lang, Dict> = { en, de };

// Gemerkte Sprachwahl (nur für den Hinweis „Auch auf Deutsch“)
export const LANG_KEY = "ordo.lang";
export function rememberLang(lang: Lang) {
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch {}
}
