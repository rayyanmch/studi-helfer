<?php
// Ersetzt im Test-Moodle den Inhalt einer Datei einer Aktivität (für den Test „geänderte Datei“) und stellt sie
// wieder her. Aufruf: bash moodle.sh php php/replace_file.php ORDO_ACTION=<replace|restore|status|restore_all>
//   ORDO_CMID=<id> ORDO_FILEPATH=/ ORDO_FILENAME=<name> [ORDO_CONTENT_B64=<inhalt base64>]
// - replace: sichert beim ersten Mal das Original (Inhalt + voller Datei-Eintrag + Prüfsumme) unter
//   $CFG->dataroot/ordo-replace/ (erst Inhalt, dann Eintrag, je über Temp-Datei + Umbenennen) und ersetzt die Datei
//   in einer Transaktion durch den neuen Inhalt mit timemodified = jetzt (wie ein Hochladen durch die Lehrkraft).
// - restore: legt das Original mit seinem alten Eintrag (Zeiten, Lizenz …) in einer Transaktion zurück, auch wenn die
//   Datei inzwischen fehlt (Absturz zwischen Löschen und Anlegen), und löscht danach die Sicherung. Ohne Sicherung
//   ändert es nichts (so lässt es sich vor jedem Test „zur Sicherheit“ aufrufen).
// - restore_all: wie restore für jede vorhandene Sicherung (Heilung nach einem harten Abbruch, ohne Angaben).
// - status: zeigt den Stand.
// Nur Datei-, Verzeichnis- und Aufgaben-Anhänge (mod_resource/content, mod_folder/content, mod_assign/introattachment)
// in Ordo-Testkursen (Kurzname ordo-…). Gibt JSON aus.

define('CLI_SCRIPT', true);
require('/var/www/html/config.php');

$action = getenv('ORDO_ACTION');
$dir = $CFG->dataroot . '/ordo-replace';
check_dir_exists($dir);
$fs = get_file_storage();

function ordo_fail(string $msg, int $code = 1): void {
    fwrite(STDERR, $msg . "\n");
    exit($code);
}

function ordo_write_atomic(string $path, string $data): void {
    $tmp = $path . '.tmp';
    if (file_put_contents($tmp, $data) !== strlen($data) || !rename($tmp, $path)) {
        @unlink($tmp);
        ordo_fail("Sicherung konnte nicht geschrieben werden: $path");
    }
}

function ordo_record_of(stored_file $file): array {
    return ['contextid' => (int)$file->get_contextid(), 'component' => $file->get_component(),
            'filearea' => $file->get_filearea(), 'itemid' => (int)$file->get_itemid(),
            'filepath' => $file->get_filepath(), 'filename' => $file->get_filename(),
            'userid' => $file->get_userid(), 'sortorder' => (int)$file->get_sortorder(),
            'license' => $file->get_license(), 'author' => $file->get_author(), 'source' => $file->get_source(),
            'timecreated' => (int)$file->get_timecreated(), 'timemodified' => (int)$file->get_timemodified()];
}

function ordo_find($fs, array $rec): ?stored_file {
    $f = $fs->get_file($rec['contextid'], $rec['component'], $rec['filearea'], $rec['itemid'], $rec['filepath'],
                       $rec['filename']);
    return $f ?: null;
}

// Original aus einer Sicherung zurücklegen (Datei darf fehlen). Gibt den neuen stored_file zurück.
function ordo_restore(string $bak, string $meta): stored_file {
    global $DB, $fs;
    $saved = json_decode((string)file_get_contents($meta), true);
    $content = file_get_contents($bak);
    if (!is_array($saved) || !isset($saved['record'], $saved['sha1']) || $content === false
            || sha1($content) !== $saved['sha1']) {
        ordo_fail("Sicherung kaputt: $meta");
    }
    $rec = $saved['record'];
    $transaction = $DB->start_delegated_transaction();
    if ($current = ordo_find($fs, $rec)) {
        $current->delete();
    }
    $file = $fs->create_file_from_string($rec, $content);
    $transaction->allow_commit();
    unlink($meta);  // erst den Eintrag (ohne ihn zählt die Sicherung nicht mehr), dann den Inhalt
    unlink($bak);
    return $file;
}

if ($action === 'restore_all') {
    $done = [];
    foreach (glob("$dir/*.json") as $meta) {
        $bak = substr($meta, 0, -5) . '.bin';
        if (!file_exists($bak)) {  // Absturz zwischen den beiden Löschungen: nichts mehr zurückzulegen
            unlink($meta);
            continue;
        }
        $file = ordo_restore($bak, $meta);
        $done[] = ['filename' => $file->get_filename(), 'size' => (int)$file->get_filesize()];
    }
    foreach (glob("$dir/*.bin") as $bak) {  // Inhalt ohne Eintrag: Absturz vor dem Ersetzen, Original unverändert
        if (!file_exists(substr($bak, 0, -4) . '.json')) {
            unlink($bak);
        }
    }
    echo json_encode(['action' => 'restore_all', 'restored' => $done]) . "\n";
    exit(0);
}

$cmid = (int)getenv('ORDO_CMID');
$filepath = getenv('ORDO_FILEPATH') ?: '/';
$filename = getenv('ORDO_FILENAME');
if (!in_array($action, ['replace', 'restore', 'status'], true) || $cmid <= 0 || $filename === false || $filename === '') {
    ordo_fail("Aufruf: ORDO_ACTION=replace|restore|status|restore_all ORDO_CMID=<id> ORDO_FILEPATH=/ ORDO_FILENAME=<name>", 2);
}
$cm = get_coursemodule_from_id('', $cmid, 0, false, MUST_EXIST);
$course = $DB->get_record('course', ['id' => $cm->course], 'id, shortname', MUST_EXIST);
if (strpos($course->shortname, 'ordo-') !== 0) {
    ordo_fail("Nur Ordo-Testkurse (Kurzname ordo-…)", 2);
}
$areas = ['resource' => ['mod_resource', 'content'], 'folder' => ['mod_folder', 'content'],
          'assign' => ['mod_assign', 'introattachment']];
if (!isset($areas[$cm->modname])) {
    ordo_fail("Aktivität {$cm->modname} wird nicht unterstützt", 2);
}
[$component, $filearea] = $areas[$cm->modname];
$context = context_module::instance($cm->id);
$file = null;
foreach ($fs->get_area_files($context->id, $component, $filearea, false, 'itemid, filepath, filename', false) as $f) {
    if ($f->get_filepath() === $filepath && $f->get_filename() === $filename) {
        $file = $f;
        break;
    }
}
$key = $cmid . '-' . sha1($filepath . "\0" . $filename);
$bak = "$dir/$key.bin";
$meta = "$dir/$key.json";

if ($action === 'replace') {
    if ($file === null) {
        ordo_fail("Datei nicht gefunden");
    }
    $content = base64_decode((string)getenv('ORDO_CONTENT_B64'), true);
    if ($content === false || $content === '') {
        ordo_fail("ORDO_CONTENT_B64 fehlt oder ist kein Base64", 2);
    }
    if (!file_exists($meta)) {  // nur beim ersten Ersetzen sichern: das Original bleibt das Original
        $original = $file->get_content();
        ordo_write_atomic($bak, $original);
        ordo_write_atomic($meta, json_encode(['record' => ordo_record_of($file), 'sha1' => sha1($original)]));
    }
    $rec = ordo_record_of($file);
    $rec['timemodified'] = max(time(), $rec['timemodified'] + 1);
    $transaction = $DB->start_delegated_transaction();
    $file->delete();
    $file = $fs->create_file_from_string($rec, $content);
    $transaction->allow_commit();
} else if ($action === 'restore' && file_exists($meta) && file_exists($bak)) {
    $file = ordo_restore($bak, $meta);
}
if ($file === null) {
    ordo_fail("Datei nicht gefunden");
}
rebuild_course_cache($cm->course, true);
echo json_encode(['action' => $action, 'cmid' => $cmid, 'filename' => $file->get_filename(),
                  'size' => (int)$file->get_filesize(), 'timecreated' => (int)$file->get_timecreated(),
                  'timemodified' => (int)$file->get_timemodified(), 'replaced' => file_exists($meta)]) . "\n";
