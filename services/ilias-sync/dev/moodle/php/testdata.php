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
require_once($CFG->dirroot . '/mod/forum/lib.php');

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
    $s = Normalizer::normalize($s, Normalizer::FORM_C);  // ergänzt R11: Entferntes kann Zerlegtes zurücklassen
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
// delete_course lässt die persönlichen Termine von Verlängerungen (courseid 0) gelöschter Aufgaben liegen.
// Solche Waisen lassen core_calendar_get_calendar_events für den Nutzer mit „invalidrecord“ scheitern (in R5 gesehen).
// Gelöscht werden nur Termine, deren Aufgabe/Test es nicht mehr gibt.
foreach (['assign', 'quiz'] as $mod) {
    $DB->execute("DELETE FROM {event} WHERE modulename = ? AND instance NOT IN (SELECT id FROM {{$mod}})", [$mod]);
}
// Mitteilungen an die Testnutzer aus früheren Läufen („Sie haben eine Lösung abgegeben“) überleben das Löschen der Kurse
$student2 = $DB->get_record('user', ['username' => 'student2', 'deleted' => 0]);
if (!$student2) {
    // zweites Teammitglied für die Gruppenabgabe (Dummy, meldet sich nie an)
    $student2 = $gen->create_user(['username' => 'student2', 'firstname' => 'Max', 'lastname' => 'Test',
        'email' => 'student2@example.com', 'lang' => 'de']);
}
foreach ([$student->id, $student2->id] as $uid) {
    $DB->delete_records('notifications', ['useridto' => $uid]);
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
    // ab dann ändert sich, was student1 sieht: „Online-Quiz 3“ schließt (fällt aus der Zeitleiste) und später wird
    // „Folien Woche 9“ (Voraussetzung: Datum) frei; Manifest und Fixtures-Form gelten nur bis dahin
    'validUntil' => min($at('+1 week +3 days 18:00'), $at('+2 weeks')),
    'courses' => [],
];

/**
 * Kurs anlegen.
 * $sections: [nummer => name|null|['name' => …, 'visible' => 0]] (null = Standardname des Formats).
 * $items: [[abschnitt, modname, name, [[filepath, filename, inhalt], …], optionen], …]; optionen (alle optional):
 *   'record'   zusätzliche Felder für create_module (duedate, timeclose, availability …)
 *   'expect'   'visible' (Standard) | 'hidden' (versteckter Abschnitt) | 'restricted' (Voraussetzung nicht erfüllt):
 *              Dateien von hidden/restricted dürfen student1 nicht erreichen → Manifest 'hiddenFiles'
 *   'after'    function($cm, $course): wird nach dem Anlegen aufgerufen (Abgabe, Verlängerung, Überschreibung)
 *   'deadline' erwartete Frist in Ordo-Form ['date', 'time', 'kind', 'done'] oder 'none' (darf nicht erscheinen)
 * $extras: ['events' => [[name, timestart, timeduration, erwartet]], 'announcements' => [[betreff, text]]]
 */
function ordo_course(array $c, array $sections, array $items, array $extras = []): array {
    global $gen, $student, $student2, $DB, $USER;
    $course = $gen->create_course([
        'fullname' => $c['fullname'], 'shortname' => PREFIX . $c['key'], 'format' => $c['format'],
        'numsections' => max(array_keys($sections)), 'startdate' => $c['start'], 'enddate' => $c['end'],
        'summary' => 'Ausgedachter Testkurs für Ordo.',
    ]);
    $gen->enrol_user($student->id, $course->id, 'student');
    $tohide = [];
    foreach ($sections as $num => $spec) {
        if ($spec === null) {
            continue;
        }
        $spec = is_array($spec) ? $spec : ['name' => $spec];
        if (isset($spec['visible']) && !$spec['visible']) {
            $tohide[] = $num;   // erst nach dem Anlegen der Aktivitäten verstecken, wie eine Lehrkraft (versteckt sie mit)
            unset($spec['visible']);
        }
        if ($spec) {
            $section = $DB->get_record('course_sections', ['course' => $course->id, 'section' => $num], '*', MUST_EXIST);
            course_update_section($course, $section, $spec);
        }
    }
    $course = get_course($course->id);
    $entries = [];
    $hidden = [];
    $deadlines = [];
    foreach ($items as $item) {
        [$secnum, $modname, $name, $content] = $item;
        $opts = $item[4] ?? [];
        $record = ['course' => $course->id, 'section' => $secnum, 'name' => $name] + ($opts['record'] ?? []);
        if ($modname === 'assign') {
            // Datei-Abgabe wie an Unis (ohne Abgabeart wäre der Eintrag in der Zeitleiste nur nicht „actionable“)
            $record += ['assignsubmission_file_enabled' => 1, 'assignsubmission_file_maxfiles' => 3,
                'assignsubmission_file_maxsizebytes' => 10485760];
        }
        if ($content && $modname === 'assign') {
            $record['introattachments'] = ordo_draft($content);
        } else if ($content) {
            $record['files'] = ordo_draft($content);
        }
        $cm = $gen->create_module($modname, $record);
        if (isset($opts['after'])) {
            $opts['after']($cm, $course);
            // Generatoren wechseln kurz den Nutzer (z. B. Abgabe als student1); danach gilt sonst die Sprache des Admins
            \core\session\manager::set_user(get_admin());
            force_current_language('de');
        }
        $section = $DB->get_record('course_sections', ['course' => $course->id, 'section' => $secnum], '*', MUST_EXIST);
        $modctx = context_module::instance($cm->cmid);
        // Namen genau wie core_course_get_contents (course/externallib.php): Abschnitt über get_section_name
        // (formatiert immer), Aktivität über \core_external\util::format_string im Modul-Kontext
        $secname = get_section_name($course, $section);
        $modshown = \core_external\util::format_string($name, $modctx);
        if ($content) {
            // Was Moodle tatsächlich gespeichert hat (Moodle säubert Dateinamen, z. B. fällt „&“ weg; NFD bleibt NFD)
            $area = $modname === 'assign' ? 'introattachment' : 'content';
            $stored = get_file_storage()->get_area_files($modctx->id, 'mod_' . $modname, $area, false, 'filepath, filename', false);
            if (!$stored) {
                throw new coding_exception("Aktivität ohne Dateien: $name");
            }
            foreach ($stored as $sf) {
                $entry = [
                    'section' => $secnum, 'sectionId' => (int)$section->id, 'sectionName' => $secname,
                    'cmid' => (int)$cm->cmid, 'modname' => $modname, 'module' => $modshown,
                    'filepath' => $sf->get_filepath(), 'filename' => $sf->get_filename(), 'size' => (int)$sf->get_filesize(),
                ];
                if (($opts['expect'] ?? 'visible') === 'visible') {
                    $entries[] = $entry;
                } else {
                    $hidden[] = $entry + ['reason' => $opts['expect']];
                }
            }
        }
        if (isset($opts['deadline'])) {
            $raw = [];
            if ($modname === 'assign') {
                $a = $DB->get_record('assign', ['id' => $cm->id], 'duedate, cutoffdate, teamsubmission', MUST_EXIST);
                $raw = ['duedate' => (int)$a->duedate, 'cutoffdate' => (int)$a->cutoffdate];
                if ($a->teamsubmission) {
                    $raw['teamsubmission'] = 1;
                }
                $flags = $DB->get_record('assign_user_flags', ['assignment' => $cm->id, 'userid' => $student->id]);
                if ($flags && $flags->extensionduedate) {
                    $raw['extensionduedate'] = (int)$flags->extensionduedate;
                }
                $override = $DB->get_record('assign_overrides', ['assignid' => $cm->id, 'userid' => $student->id]);
                if ($override && $override->duedate) {
                    $raw['overrideduedate'] = (int)$override->duedate;
                }
                $sub = $DB->get_record_select('assign_submission', 'assignment = ? AND userid = ? AND latest = 1',
                    [$cm->id, $student->id], 'status');
                $raw['submissionstatus'] = $sub ? $sub->status : null;
            } else if ($modname === 'quiz') {
                $raw = ['timeclose' => (int)$DB->get_field('quiz', 'timeclose', ['id' => $cm->id])];
            }
            $deadlines[] = ['cmid' => (int)$cm->cmid, 'instance' => (int)$cm->id, 'modname' => $modname,
                'name' => $name, 'visible' => ($opts['expect'] ?? 'visible') === 'visible', 'raw' => $raw,
                'expected' => $opts['deadline']];
        }
    }
    foreach ($tohide as $num) {
        set_section_visible($course->id, $num, 0);
    }
    $files = ordo_assign_paths($entries);

    $events = [];
    foreach ($extras['events'] ?? [] as [$ename, $start, $duration, $expected]) {
        $ev = $gen->create_event(['name' => $ename, 'eventtype' => 'course', 'courseid' => $course->id,
            'timestart' => $start, 'timeduration' => $duration, 'userid' => $USER->id,
            'location' => $expected['location'] ?? '']);
        $events[] = ['id' => (int)$ev->id, 'name' => $ename, 'timestart' => $start, 'timeduration' => $duration,
            'expected' => $expected];
    }
    $announcements = [];
    foreach ($extras['announcements'] ?? [] as [$subject, $message]) {
        $forum = forum_get_course_forum($course->id, 'news');
        $gen->get_plugin_generator('mod_forum')->create_discussion(['course' => $course->id, 'forum' => $forum->id,
            'userid' => $USER->id, 'name' => $subject, 'message' => $message]);
        $announcements[] = ['subject' => $subject, 'message' => $message];
    }

    force_current_language('de');
    $ctx = context_course::instance($course->id);
    return [
        'key' => $c['key'], 'id' => (int)$course->id, 'shortname' => $course->shortname,
        'fullnameRaw' => $c['fullname'], 'title' => html_entity_decode(\core_external\util::format_string($course->fullname, $ctx), ENT_QUOTES | ENT_HTML5, 'UTF-8'),
        'format' => $c['format'], 'classification' => $c['classification'], 'semester' => $c['semester'],
        'startdate' => (int)$course->startdate, 'enddate' => (int)$course->enddate,
        'files' => $files, 'hiddenFiles' => $hidden, 'deadlines' => $deadlines,
        'events' => $events, 'announcements' => $announcements,
    ];
}

$lecture = fn(int $n, string $topic) => ordo_pdf("Vorlesung $n: $topic", [
    "Algorithmen und Datenstrukturen · Wintersemester",
    "Thema dieser Woche: $topic.",
    "Lernziele: Definitionen kennen, Beispiele rechnen, Laufzeiten abschätzen.",
]);
$sheet = fn(int $n, string $due, string $time = '10:00') => ordo_pdf("Übungsblatt $n", [
    "Abgabe bis $due, $time Uhr in Moodle.",
    "Aufgabe 1: Rechnen Sie das Beispiel aus der Vorlesung nach.",
    "Aufgabe 2: Beweisen Sie die Aussage aus Satz 2.",
], 'P');
$duefmt = fn(string $rel) => $monday->modify($rel)->format('d.m.Y');
$day = fn(string $rel) => $monday->modify($rel)->format('Y-m-d');            // erwartetes Datum (Europe/Berlin)
$aGen = $gen->get_plugin_generator('mod_assign');

// 1. Laufendes Semester, Wochenformat (Abschnittsnamen = Datumsbereiche des Formats), Name mehrsprachig
$manifest['courses'][] = ordo_course(
    ['key' => 'ads', 'format' => 'weeks', 'classification' => 'inprogress', 'semester' => 'current',
     'fullname' => '<span lang="de" class="multilang">Algorithmen und Datenstrukturen</span><span lang="en" class="multilang">Algorithms and Data Structures</span>',
     'start' => $at('-8 weeks'), 'end' => $at('+10 weeks')],
    // 18 Abschnitte wie ein echtes Semester: das Wochenformat setzt das Kursende automatisch auf Start + Abschnitte
    // (automaticenddate); mit nur 4 Abschnitten wäre der Kurs für Moodle schon „vergangen“ (in R4 gesehen)
    array_fill(0, 9, null) + [9 => ['visible' => 0]] + array_fill(10, 9, null),   // Abschnitt 9 versteckt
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

        // ---- Teil 2: Fristen, Sichtbarkeit, andere Aktivitäten
        // Aufgabe mit Blatt als Anhang, Abgabe nächsten Montag 10:00, Abgabeschluss zwei Tage später
        [5, 'assign', 'Übungsblatt 3', [['/', 'Blatt03.pdf', $sheet(3, $duefmt('+1 week'))]], [
            'record' => ['duedate' => $at('+1 week 10:00'), 'cutoffdate' => $at('+1 week +2 days 10:00')],
            'deadline' => ['date' => $day('+1 week'), 'time' => 'by 10:00', 'kind' => 'abgabe', 'done' => false],
        ]],
        // von student1 abgegeben → erledigt
        [4, 'assign', 'Übungsblatt 1', [['/', 'Blatt01.pdf', $sheet(1, $duefmt('-1 week'))]], [
            'record' => ['duedate' => $at('-1 week 10:00'), 'submissiondrafts' => 0, 'assignsubmission_onlinetext_enabled' => 1],
            'after' => function($cm) use ($aGen, $student) {
                $aGen->create_submission(['cmid' => $cm->cmid, 'userid' => $student->id,
                    'onlinetext' => 'Meine Lösung zu Blatt 1.', 'status' => 'submitted']);
            },
            'deadline' => ['date' => $day('-1 week'), 'time' => 'by 10:00', 'kind' => 'abgabe', 'done' => true],
        ]],
        // Abgabe „bis Mitternacht“: Moodle speichert 00:00 des Folgetags → Ordo zeigt „by midnight“ am Vortag (Sonntag)
        [6, 'assign', 'Übungsblatt 4', [['/', 'Blatt04.pdf', $sheet(4, $duefmt('+2 weeks -1 day'), '23:59')]], [
            'record' => ['duedate' => $at('+2 weeks')],
            'deadline' => ['date' => $day('+2 weeks -1 day'), 'time' => 'by midnight', 'kind' => 'abgabe', 'done' => false],
        ]],
        // persönliche Verlängerung (steht nur im Abgabestand, nicht in mod_assign_get_assignments)
        [7, 'assign', 'Übungsblatt 5', [['/', 'Blatt05.pdf', $sheet(5, $duefmt('+3 weeks'))]], [
            'record' => ['duedate' => $at('+3 weeks 10:00')],
            'after' => function($cm) use ($aGen, $student, $at) {
                $aGen->create_extension(['cmid' => $cm->cmid, 'userid' => $student->id,
                    'extensionduedate' => $at('+3 weeks +2 days 12:00')]);
            },
            'deadline' => ['date' => $day('+3 weeks +2 days'), 'time' => 'by 12:00', 'kind' => 'abgabe', 'done' => false],
        ]],
        // persönliche Überschreibung (rechnet mod_assign_get_assignments selbst ein)
        [7, 'assign', 'Übungsblatt 5 (Gruppe B)', [], [
            'record' => ['duedate' => $at('+3 weeks 10:00')],
            'after' => function($cm) use ($aGen, $student, $at) {
                $aGen->create_override(['assignid' => $cm->id, 'userid' => $student->id, 'duedate' => $at('+3 weeks +1 day 14:00')]);
            },
            'deadline' => ['date' => $day('+3 weeks +1 day'), 'time' => 'by 14:00', 'kind' => 'abgabe', 'done' => false],
        ]],
        // Gruppenabgabe: student2 gibt für das Team ab → für student1 erledigt (Stand steht in lastattempt.teamsubmission)
        [6, 'assign', 'Gruppenprojekt Meilenstein 1', [], [
            'record' => ['duedate' => $at('+1 week +4 days 23:00'), 'teamsubmission' => 1, 'requireallteammemberssubmit' => 0,
                'submissiondrafts' => 0, 'assignsubmission_onlinetext_enabled' => 1],
            'after' => function($cm, $course) use ($aGen, $gen, $student, $student2) {
                $gen->enrol_user($student2->id, $course->id, 'student');
                $group = $gen->create_group(['courseid' => $course->id, 'name' => 'Team A']);
                $gen->create_group_member(['groupid' => $group->id, 'userid' => $student->id]);
                $gen->create_group_member(['groupid' => $group->id, 'userid' => $student2->id]);
                $aGen->create_submission(['cmid' => $cm->cmid, 'userid' => $student2->id,
                    'onlinetext' => 'Abgabe für Team A.', 'status' => 'submitted']);
            },
            'deadline' => ['date' => $day('+1 week +4 days'), 'time' => 'by 23:00', 'kind' => 'abgabe', 'done' => true],
        ]],
        // Entwurf (noch nicht abgegeben) → nicht erledigt
        [6, 'assign', 'Übungsblatt 6', [], [
            'record' => ['duedate' => $at('+4 weeks 10:00'), 'submissiondrafts' => 1, 'assignsubmission_onlinetext_enabled' => 1],
            'after' => function($cm) use ($aGen, $student) {
                $aGen->create_submission(['cmid' => $cm->cmid, 'userid' => $student->id, 'onlinetext' => 'Erst angefangen.']);
            },
            'deadline' => ['date' => $day('+4 weeks'), 'time' => 'by 10:00', 'kind' => 'abgabe', 'done' => false],
        ]],
        // Aufgabe ohne Fälligkeitsdatum → keine Frist
        [6, 'assign', 'Freiwillige Zusatzaufgabe', [], ['record' => ['duedate' => 0], 'deadline' => 'none']],
        // Test mit Prüfungswort, Öffnen und Schluss am selben Tag → „klausur“ mit Zeitspanne ab Öffnen (Regel R17)
        [7, 'quiz', 'Zwischentest Kapitel 1–3', [], [
            'record' => ['timeopen' => $at('+2 weeks +2 days 08:00'), 'timeclose' => $at('+2 weeks +2 days 09:00')],
            'deadline' => ['date' => $day('+2 weeks +2 days'), 'time' => '08:00–09:00', 'kind' => 'klausur', 'done' => false],
        ]],
        // Test mit Schließdatum
        [5, 'quiz', 'Online-Quiz 3', [], [
            'record' => ['timeopen' => $at('-1 day'), 'timeclose' => $at('+1 week +3 days 18:00')],
            'deadline' => ['date' => $day('+1 week +3 days'), 'time' => 'by 18:00', 'kind' => 'abgabe', 'done' => false],
        ]],
        // Buch, Textseite, Link (keine Dateien für Ordo; Buch/Seite später als PDF, siehe Backlog)
        [1, 'book', 'Skript Kapitel 1', [], ['after' => function($cm) use ($gen) {
            $gen->get_plugin_generator('mod_book')->create_chapter(['bookid' => $cm->id, 'title' => '1.1 Grundbegriffe',
                'content' => '<p>Ein Algorithmus ist eine eindeutige Handlungsvorschrift.</p>']);
        }]],
        [1, 'page', 'Lernhinweise', [], ['record' => ['content' => '<p>Bitte vor der Übung die Folien lesen.</p>']]],
        [1, 'url', 'Externes Skript', [], ['record' => ['externalurl' => 'https://www.example.org/skript.pdf']]],
        // versteckter Abschnitt: weder Datei noch Frist dürfen student1 erreichen
        [9, 'resource', 'Geheim', [['/', 'Geheim.pdf', ordo_pdf('Geheim', ['Darf nicht geladen werden.'], 'P')]], ['expect' => 'hidden']],
        [9, 'assign', 'Geheimes Blatt', [], [
            'record' => ['duedate' => $at('+4 weeks 10:00')], 'expect' => 'hidden', 'deadline' => 'none',
        ]],
        // Voraussetzung (erst ab übernächster Woche): sichtbar, aber nicht abrufbar
        [8, 'resource', 'Folien Woche 9', [['/', 'Folien_W9.pdf', $lecture(9, 'Hashing')]], [
            'record' => ['availability' => json_encode(['op' => '&', 'c' => [['type' => 'date', 'd' => '>=', 't' => $at('+2 weeks')]],
                'showc' => [true]])],
            'expect' => 'restricted',
        ]],
    ],
    [
        // Kurs-Termin „Klausur“ (Dienstag in 9 Wochen, 09:30–11:30)
        'events' => [['Klausur Algorithmen und Datenstrukturen', $at('+9 weeks +1 day 09:30'), 7200,
            ['date' => $day('+9 weeks +1 day'), 'time' => '09:30–11:30', 'kind' => 'klausur', 'location' => 'Hörsaal A1']]],
        'announcements' => [['Raumänderung am Montag', '<p>Die Vorlesung am Montag findet ausnahmsweise in Hörsaal B statt.</p>']],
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
