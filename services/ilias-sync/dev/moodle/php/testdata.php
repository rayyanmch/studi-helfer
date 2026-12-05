<?php
// Testdaten für das Test-Moodle von Ordo (Teil 1: Kurse, Abschnitte, Dateien). Alles ausgedacht.
// Aufruf über `bash moodle.sh testdata`: löscht frühere Ordo-Testkurse (Kurzname „ordo-…“), legt sie neu an
// und schreibt das Manifest als JSON nach stdout (moodle.sh speichert es in ~/ordo-moodle-dev/testdata/manifest.json).
//
// Das Manifest ist die Vorgabe für den Moodle-Abruf in Ordo (M1): je Datei die Rohdaten aus Moodle und der
// erwartete Pfad relativ zum Kursordner nach der Pfad-Regel in docs/moodle/README.md („Pfade auf dem Mac“).
// Eigenes Skript; nutzt nur Moodles öffentliche Funktionen und den Daten-Generator (wie admin/tool/generator).

define('CLI_SCRIPT', true);
require('/var/www/html/config.php');
require_once($CFG->dirroot . '/course/lib.php');
require_once($CFG->libdir . '/pdflib.php');
require_once($CFG->dirroot . '/lib/phpunit/classes/util.php');

const PREFIX = 'ordo-';
raise_memory_limit(MEMORY_EXTRA);
\core\session\manager::set_user(get_admin());   // Dateien werden wie von einer Lehrkraft hochgeladen
force_current_language('de');
\core_external\external_settings::get_instance()->set_filter(true);   // wie moodlewssettingfilter=true
$gen = phpunit_util::get_data_generator();
$fs = get_file_storage();
$student = $DB->get_record('user', ['username' => 'student1', 'deleted' => 0], '*', MUST_EXIST);

// ------------------------------------------------------------------ Pfad-Regel (README, „Pfade auf dem Mac“)

/** Ein Pfadteil. $html: Abschnitts-/Aktivitätsname (kam durch format_string). $isfile: letzter Teil (Endung bleibt). */
function ordo_safe(string $name, bool $html, bool $isfile): string {
    $s = $html ? html_entity_decode($name, ENT_QUOTES | ENT_HTML5, 'UTF-8') : $name;
    $s = Normalizer::normalize($s, Normalizer::FORM_C);
    $s = preg_replace('/[\p{Cc}\p{Cf}]/u', '', $s);
    $s = preg_replace('#[/\\\\:]+#u', ' - ', $s);
    $s = preg_replace('/\p{Z}+/u', ' ', $s);
    $s = trim($s, " .");
    if (mb_strlen($s) > 120) {
        [$stem, $ext] = $isfile ? ordo_split_ext($s) : [$s, ''];
        $stem = rtrim(mb_substr($stem, 0, 120 - mb_strlen($ext)), " .");
        $s = ($stem === '' ? 'Untitled' : $stem) . $ext;
    }
    return $s === '' ? 'Untitled' : $s;
}

/** „Name.pdf“ → ["Name", ".pdf"]; Endung = Punkt + 1–16 ASCII-Buchstaben/-Ziffern. */
function ordo_split_ext(string $name): array {
    return preg_match('/^(.+?)(\.[A-Za-z0-9]{1,16})$/su', $name, $m) ? [$m[1], $m[2]] : [$name, ''];
}

function ordo_fold(string $s): string {
    return mb_convert_case($s, MB_CASE_FOLD, 'UTF-8');
}

/**
 * Pfade für alle Dateien eines Kurses vergeben (eindeutig nach Faltung). $entries: Liste mit sectionName, module,
 * modname, cmid, filepath, filename; bekommt 'path'.
 */
function ordo_assign_paths(array $entries): array {
    // Byte-Vergleich (strcmp), nicht <=>: das vergleicht Zahlen-Strings wie „10“ und „9“ numerisch
    usort($entries, fn($a, $b) => ($a['cmid'] <=> $b['cmid']) ?: (strcmp($a['filepath'], $b['filepath']) ?: strcmp($a['filename'], $b['filename'])));
    $files = [];   // gefalteter Pfad → cmid
    $dirs = [];    // gefalteter Ordnerpfad → true
    foreach ($entries as &$e) {
        $parts = [ordo_safe($e['sectionName'], true, false)];
        if ($e['modname'] === 'folder') {
            $parts[] = ordo_safe($e['module'], true, false);
        }
        foreach (explode('/', $e['filepath']) as $piece) {
            if ($piece !== '') {
                $parts[] = ordo_safe($piece, false, false);
            }
        }
        $parts[] = ordo_safe($e['filename'], false, true);
        $orig = $parts;
        $tries = [];   // je Teil: wie oft schon ein Zusatz nötig war
        for ($round = 0; ; $round++) {
            if ($round > 1000) {
                throw new coding_exception('Pfad-Kollision nicht auflösbar: ' . implode('/', $orig));
            }
            $conflict = null;   // [Index, cmid des Besitzers]
            $prefix = '';
            foreach ($parts as $i => $part) {
                $prefix = $prefix === '' ? ordo_fold($part) : $prefix . '/' . ordo_fold($part);
                $last = $i === count($parts) - 1;
                if (isset($files[$prefix])) {
                    $conflict = [$i, $files[$prefix]];
                    break;
                }
                if ($last && isset($dirs[$prefix])) {
                    $conflict = [$i, null];
                    break;
                }
            }
            if ($conflict === null) {
                break;
            }
            [$i, $owner] = $conflict;
            $last = $i === count($parts) - 1;
            $tries[$i] = ($tries[$i] ?? 0) + 1;
            $n = $tries[$i];
            // Gleiche Aktivität: „ (2)“, „ (3)“ …; andere Aktivität: „ (<cmid>)“, falls auch das belegt ist „ (<cmid>) (2)“ …
            $suffix = $owner === $e['cmid'] ? ' (' . ($n + 1) . ')' : ' (' . $e['cmid'] . ')' . ($n > 1 ? ' (' . $n . ')' : '');
            [$stem, $ext] = $last ? ordo_split_ext($orig[$i]) : [$orig[$i], ''];
            $parts[$i] = $stem . $suffix . $ext;
        }
        $prefix = '';
        foreach ($parts as $i => $part) {
            $prefix = $prefix === '' ? ordo_fold($part) : $prefix . '/' . ordo_fold($part);
            if ($i < count($parts) - 1) {
                $dirs[$prefix] = true;
            } else {
                $files[$prefix] = $e['cmid'];
            }
        }
        $e['path'] = implode('/', $parts);
    }
    unset($e);
    return $entries;
}

// ------------------------------------------------------------------ Inhalte

/** Kleine echte PDF (TCPDF aus Moodle). Folien im Querformat, Blätter im Hochformat (wie an der Uni). */
function ordo_pdf(string $title, array $lines, string $orientation = 'L'): string {
    $pdf = new pdf($orientation);
    $pdf->setPrintHeader(false);
    $pdf->setPrintFooter(false);
    $pdf->SetCreator('Ordo Testdaten');
    $pdf->AddPage();
    $pdf->SetFont('freesans', 'B', 20);
    $pdf->MultiCell(0, 0, $title, 0, 'L');
    $pdf->Ln(4);
    $pdf->SetFont('freesans', '', 13);
    foreach ($lines as $line) {
        $pdf->MultiCell(0, 0, $line, 0, 'L');
    }
    return $pdf->Output('', 'S');
}

/** Große Datei (Messdaten), damit der Abruf Streaming und Fortschritt zeigen muss. */
function ordo_big_csv(int $bytes): string {
    $rows = ["zeit;sensor;wert"];
    $len = strlen($rows[0]) + 1;
    $i = 0;
    while ($len < $bytes) {
        $row = sprintf("%06d;S%02d;%0.4f", $i, $i % 17, sin($i / 10) * 100);
        $rows[] = $row;
        $len += strlen($row) + 1;
        $i++;
    }
    return implode("\n", $rows) . "\n";
}

/** Entwurfsbereich mit Dateien füllen: [[filepath, filename, inhalt], …] → draftitemid. */
function ordo_draft(array $files): int {
    global $USER, $fs;
    $itemid = file_get_unused_draft_itemid();
    $ctx = context_user::instance($USER->id);
    foreach ($files as [$filepath, $filename, $content]) {
        $fs->create_file_from_string(['component' => 'user', 'filearea' => 'draft', 'contextid' => $ctx->id,
            'itemid' => $itemid, 'filepath' => $filepath, 'filename' => $filename], $content);
    }
    return $itemid;
}

// ------------------------------------------------------------------ Aufbau

// Frühere Ordo-Testkurse entfernen (nur eigene Kurse, erkennbar am Kurznamen)
foreach ($DB->get_records_select('course', $DB->sql_like('shortname', ':p'), ['p' => PREFIX . '%']) as $old) {
    delete_course($old, false);
}

// Daten relativ zu heute, damit „laufend / vergangen / künftig“ bei jedem Lauf stimmt (Montag 00:00, Europe/Berlin)
$tz = new DateTimeZone('Europe/Berlin');
$monday = (new DateTimeImmutable('monday this week', $tz))->setTime(0, 0);
$at = fn(string $rel) => $monday->modify($rel)->getTimestamp();

$manifest = [
    'generated' => date('c'),
    'release' => $CFG->release,
    'wwwroot' => $CFG->wwwroot,
    'user' => 'student1',
    'pathRule' => 'docs/moodle/README.md#pfade-auf-dem-mac',
    'courses' => [],
];

/**
 * Kurs anlegen. $sections: [nummer => name|null] (null = Standardname des Formats),
 * $items: [[abschnitt, modname, name, [[filepath, filename, inhalt], …]], …]
 */
function ordo_course(array $c, array $sections, array $items): array {
    global $gen, $student, $DB;
    $course = $gen->create_course([
        'fullname' => $c['fullname'], 'shortname' => PREFIX . $c['key'], 'format' => $c['format'],
        'numsections' => max(array_keys($sections)), 'startdate' => $c['start'], 'enddate' => $c['end'],
        'summary' => 'Ausgedachter Testkurs für Ordo.',
    ]);
    $gen->enrol_user($student->id, $course->id, 'student');
    foreach ($sections as $num => $name) {
        if ($name !== null) {
            $section = $DB->get_record('course_sections', ['course' => $course->id, 'section' => $num], '*', MUST_EXIST);
            course_update_section($course, $section, ['name' => $name]);
        }
    }
    $course = get_course($course->id);
    $entries = [];
    foreach ($items as [$secnum, $modname, $name, $content]) {
        $cm = $gen->create_module($modname, ['course' => $course->id, 'section' => $secnum, 'name' => $name,
            'files' => ordo_draft($content)]);
        $section = $DB->get_record('course_sections', ['course' => $course->id, 'section' => $secnum], '*', MUST_EXIST);
        $modctx = context_module::instance($cm->cmid);
        // Namen genau wie core_course_get_contents (course/externallib.php): Abschnitt über get_section_name
        // (formatiert immer), Aktivität über \core_external\util::format_string im Modul-Kontext
        $secname = get_section_name($course, $section);
        $modshown = \core_external\util::format_string($name, $modctx);
        // Was Moodle tatsächlich gespeichert hat (Moodle säubert Dateinamen, z. B. fällt „&“ weg; NFD bleibt NFD)
        $stored = get_file_storage()->get_area_files($modctx->id, 'mod_' . $modname, 'content', false, 'filepath, filename', false);
        if (!$stored) {
            throw new coding_exception("Aktivität ohne Dateien: $name");
        }
        foreach ($stored as $sf) {
            $entries[] = [
                'section' => $secnum, 'sectionId' => (int)$section->id, 'sectionName' => $secname,
                'cmid' => (int)$cm->cmid, 'modname' => $modname, 'module' => $modshown,
                'filepath' => $sf->get_filepath(), 'filename' => $sf->get_filename(), 'size' => (int)$sf->get_filesize(),
            ];
        }
    }
    $files = ordo_assign_paths($entries);
    $ctx = context_course::instance($course->id);
    return [
        'key' => $c['key'], 'id' => (int)$course->id, 'shortname' => $course->shortname,
        'fullnameRaw' => $c['fullname'], 'title' => html_entity_decode(\core_external\util::format_string($course->fullname, $ctx), ENT_QUOTES | ENT_HTML5, 'UTF-8'),
        'format' => $c['format'], 'classification' => $c['classification'], 'semester' => $c['semester'],
        'startdate' => (int)$course->startdate, 'enddate' => (int)$course->enddate,
        'files' => $files,
    ];
}

$lecture = fn(int $n, string $topic) => ordo_pdf("Vorlesung $n: $topic", [
    "Algorithmen und Datenstrukturen · Wintersemester",
    "Thema dieser Woche: $topic.",
    "Lernziele: Definitionen kennen, Beispiele rechnen, Laufzeiten abschätzen.",
]);
$sheet = fn(int $n, string $due) => ordo_pdf("Übungsblatt $n", [
    "Abgabe bis $due, 10:00 Uhr in Moodle.",
    "Aufgabe 1: Rechnen Sie das Beispiel aus der Vorlesung nach.",
    "Aufgabe 2: Beweisen Sie die Aussage aus Satz 2.",
], 'P');
$duefmt = fn(string $rel) => $monday->modify($rel)->format('d.m.Y');

// 1. Laufendes Semester, Wochenformat (Abschnittsnamen = Datumsbereiche des Formats), Name mehrsprachig
$manifest['courses'][] = ordo_course(
    ['key' => 'ads', 'format' => 'weeks', 'classification' => 'inprogress', 'semester' => 'current',
     'fullname' => '<span lang="de" class="multilang">Algorithmen und Datenstrukturen</span><span lang="en" class="multilang">Algorithms and Data Structures</span>',
     'start' => $at('-8 weeks'), 'end' => $at('+10 weeks')],
    // 18 Abschnitte wie ein echtes Semester: das Wochenformat setzt das Kursende automatisch auf Start + Abschnitte
    // (automaticenddate); mit nur 4 Abschnitten wäre der Kurs für Moodle schon „vergangen“ (in R4 gesehen)
    array_fill(0, 19, null),
    [
        [0, 'resource', 'Organisatorisches', [['/', 'Orga_ADS.pdf', ordo_pdf('Organisatorisches', [
            'Vorlesung: Montag 10:00–11:30 Uhr, Hörsaal A1.',
            'Übung: Mittwoch 14:00–15:30 Uhr, Seminarraum 2.',
            'Klausur: Ende des Semesters, Anmeldung über das Prüfungsportal.',
        ])]]],
        [1, 'resource', 'Folien Woche 1', [['/', 'Folien.pdf', $lecture(1, 'Einführung')]]],
        [2, 'resource', 'Folien Woche 2', [['/', 'Folien.pdf', $lecture(2, 'Graphen')]]],   // gleicher Dateiname wie Woche 1
        [2, 'resource', 'Übungsblatt 2', [['/', 'Übungsblatt_2.pdf', $sheet(2, $duefmt('+1 week'))]]],
        [3, 'folder', 'Material zur Übung', [
            ['/', 'Hinweise.pdf', ordo_pdf('Hinweise zur Übung', ['Bitte die Abgabe als PDF.'], 'P')],
            ['/Lösungen/', 'Übungsblatt_1_Lösung.pdf', ordo_pdf('Lösung zu Übungsblatt 1', ['Musterlösung.'], 'P')],
            ['/Lösungen/Alt/', 'Altklausur 2025.pdf', ordo_pdf('Altklausur 2025', ['Klausur vom Februar 2025.'], 'P')],
        ]],
        [4, 'resource', 'Messdaten', [['/', 'Messdaten_gross.csv', ordo_big_csv(15 * 1024 * 1024)]]],
    ]
);

// 2. Laufendes Semester, Themenformat mit „Woche 1 …“ und schwierigen Namen
$manifest['courses'][] = ordo_course(
    ['key' => 'bwl', 'format' => 'topics', 'classification' => 'inprogress', 'semester' => 'current',
     'fullname' => 'Grundlagen der BWL & Rechnungswesen', 'start' => $at('-8 weeks'), 'end' => $at('+10 weeks')],
    [
        0 => null,
        1 => 'Woche 1: Einführung',
        2 => 'Woche 2: Märkte & Preise',
        3 => 'Woche 3: Kosten / Leistung',
        4 => '../../Ausbruch',
        5 => '<span lang="de" class="multilang">Woche 5: Bilanz</span><span lang="en" class="multilang">Week 5: Balance sheet</span>',
        6 => null,                                  // unbenannt → „Neuer Abschnitt“
        7 => null,                                  // unbenannt → ebenfalls „Neuer Abschnitt“
        8 => 'Kapitel <b>8</b>: Fett & mehr',       // format_string entfernt Tags
        9 => "\u{200B}",                            // nur ein unsichtbares Zeichen → „Untitled“
    ],
    [
        [1, 'resource', 'Vorlesung 1', [['/', 'VL01_Einführung.pdf', ordo_pdf('Vorlesung 1: Einführung', ['Was ist Betriebswirtschaftslehre?'])]]],
        [2, 'resource', 'Vorlesung 2', [['/', 'VL02 Märkte (Teil 1) – Angebot & Nachfrage #1.pdf', ordo_pdf('Vorlesung 2: Märkte', ['Angebot und Nachfrage.'])]]],
        // Dateiname in NFD (zerlegte Umlaute, wie ihn manche Macs hochladen); der Pfad auf dem Mac ist NFC
        [3, 'resource', 'Vorlesung 3', [['/', Normalizer::normalize('VL03_Kostenrechnung_Übersicht.pdf', Normalizer::FORM_D), ordo_pdf('Vorlesung 3: Kosten', ['Kostenarten, Kostenstellen.'])]]],
        [4, 'folder', '../Ordner', [['/', 'Datei.pdf', ordo_pdf('Pfad-Test', ['Darf nur im Kursordner landen.'], 'P')]]],
        [5, 'resource', 'Vorlesung 5', [['/', 'VL05_Bilanz.pdf', ordo_pdf('Vorlesung 5: Bilanz', ['Aktiva und Passiva.'])]]],
        // zweite Aktivität im selben Abschnitt mit gleichem Dateinamen → „VL01_Einführung (<cmid>).pdf“
        [1, 'resource', 'Vorlesung 1 (Aufzeichnung)', [['/', 'VL01_Einführung.pdf', ordo_pdf('Vorlesung 1: Einführung (Fassung 2)', ['Mit Notizen.'])]]],
        // zwei unbenannte Abschnitte mit gleicher Datei → zweite „Folien (<cmid>).pdf“ im gemeinsamen Ordner
        [6, 'resource', 'Folien A', [['/', 'Folien.pdf', ordo_pdf('Folien A', ['Teil A.'])]]],
        [7, 'resource', 'Folien B', [['/', 'Folien.pdf', ordo_pdf('Folien B', ['Teil B.'])]]],
        // Verzeichnis mit mehrsprachigem Namen und „&“; darin Groß/Klein-Varianten, ein überlanger Name, ein Richtungszeichen
        [8, 'folder', '<span lang="de" class="multilang">Übungen & Lösungen</span><span lang="en" class="multilang">Exercises & Solutions</span>', [
            ['/', 'Notizen.pdf', ordo_pdf('Notizen', ['Groß geschrieben.'], 'P')],
            ['/', 'notizen.pdf', ordo_pdf('notizen', ['Klein geschrieben.'], 'P')],
            ['/', str_repeat('Sehr langer Dateiname ', 6) . 'Ende.pdf', ordo_pdf('Langer Name', ['Über 120 Zeichen.'], 'P')],
            ['/', "Blatt\u{202E}fdp.pdf", ordo_pdf('Richtungszeichen', ['Im Namen steht U+202E.'], 'P')],
        ]],
        [9, 'resource', 'Unsichtbar', [['/', 'Unsichtbar.pdf', ordo_pdf('Unsichtbarer Abschnitt', ['Name nur U+200B.'], 'P')]]],
    ]
);

// 3. Vergangenes Semester
$manifest['courses'][] = ordo_course(
    ['key' => 'mathe0', 'format' => 'topics', 'classification' => 'past', 'semester' => 'past',
     'fullname' => 'Mathematik für Informatik 0', 'start' => $at('-40 weeks'), 'end' => $at('-22 weeks')],
    [0 => null, 1 => 'Kapitel 1: Mengen'],
    [[1, 'resource', 'Skript', [['/', 'Skript_Mengen.pdf', ordo_pdf('Kapitel 1: Mengen', ['Mengen und Abbildungen.'], 'P')]]]]
);

// 4. Künftiges Semester (Moodle: „future“, Ordo: semester unknown)
$manifest['courses'][] = ordo_course(
    ['key' => 'vorkurs', 'format' => 'topics', 'classification' => 'future', 'semester' => 'unknown',
     'fullname' => 'Vorkurs Statistik', 'start' => $at('+6 weeks'), 'end' => $at('+20 weeks')],
    [0 => null],
    [[0, 'resource', 'Ablauf', [['/', 'Ablauf_Vorkurs.pdf', ordo_pdf('Vorkurs Statistik', ['Ablauf und Termine.'], 'P')]]]]
);

purge_all_caches();
echo json_encode($manifest, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n";
