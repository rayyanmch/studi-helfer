<?php
// Richtet das Test-Moodle für Ordo ein (läuft im Container als www-data, Aufruf über moodle.sh configure).
// Eigenes Skript; nutzt nur Moodles öffentliche Funktionen. Idempotent: mehrfach ausführen schadet nicht.
//
// - Web-Services + Mobile-Dienst (über Moodles eigene Admin-Einstellung, damit alle Nebenwirkungen greifen:
//   REST-Protokoll an, Dienst moodle_mobile_app aktiv, webservice/rest:use für angemeldete Nutzer)
// - Anmeldung in der App per Passwort (typeoflogin = 1), Zeitzone Europe/Berlin, Sprache Deutsch
// - Produktionsnah: kein Debug (sonst liefert Moodle Zusatztexte, die es an Unis nicht gibt)
// - Filter „Mehrsprachiger Inhalt“ an, auch für Namen (wie an vielen Unis; prüft moodlewssettingfilter wirklich)
// - Testnutzer student1 (Passwort ist ein erkennbarer Dummy, siehe moodle.sh)

define('CLI_SCRIPT', true);
require('/var/www/html/config.php');
require_once($CFG->libdir . '/adminlib.php');
require_once($CFG->dirroot . '/user/lib.php');
require_once($CFG->libdir . '/filterlib.php');

$studentpass = getenv('ORDO_STUDENT_PASS');
if (!$studentpass) {
    fwrite(STDERR, "ORDO_STUDENT_PASS fehlt\n");
    exit(2);
}

// Deutsches Sprachpaket (lädt von download.moodle.org), dann Standardsprache
if (!get_string_manager()->translation_exists('de', false)) {
    $controller = new \tool_langimport\controller();
    $controller->install_languagepacks(['de']);
    get_string_manager()->reset_caches();
}
$langok = get_string_manager()->translation_exists('de', false);
if (!$langok) {
    // Nicht still auf Englisch weiterlaufen: das Test-Moodle soll wie ein deutsches Uni-Moodle antworten
    fwrite(STDERR, "Deutsches Sprachpaket fehlt (Download von download.moodle.org gescheitert?). setup erneut versuchen.\n");
    exit(1);
}
set_config('lang', 'de');

set_config('timezone', 'Europe/Berlin');
set_config('forcetimezone', '99');   // Nutzer folgen der Zeitzone der Seite
set_config('debug', 0);
set_config('maintenance_enabled', 0);   // falls ein abgebrochener Fixture-Lauf Wartung anließ
set_config('debugdisplay', 0);

filter_set_global_state('multilang', TEXTFILTER_ON);
filter_set_applies_to_strings('multilang', true);
reset_text_filters_cache();

// Mobile-Dienst wie über die Admin-Seite einschalten
$setting = new admin_setting_enablemobileservice('enablemobilewebservice', '', '', 0);
$setting->write_setting(1);
set_config('typeoflogin', 1, 'tool_mobile');

// Testnutzer
$user = $DB->get_record('user', ['username' => 'student1', 'mnethostid' => $CFG->mnet_localhost_id]);
if (!$user) {
    $new = (object)[
        'username' => 'student1',
        'password' => $studentpass,
        'firstname' => 'Erika',
        'lastname' => 'Test',
        'email' => 'student1@example.com',
        'auth' => 'manual',
        'confirmed' => 1,
        'mnethostid' => $CFG->mnet_localhost_id,
        'lang' => $langok ? 'de' : 'en',
        'timezone' => '99',
    ];
    user_create_user($new, true, true);   // mit Ereignis user_created, wie die Admin-Oberfläche
} else {
    update_internal_user_password($user, $studentpass);
}

purge_all_caches();

$mobile = $DB->get_record('external_services', ['shortname' => MOODLE_OFFICIAL_MOBILE_SERVICE]);
echo json_encode([
    'release' => $CFG->release,
    'wwwroot' => $CFG->wwwroot,
    'lang' => get_config('core', 'lang'),
    'langpack_de' => $langok,
    'timezone' => get_config('core', 'timezone'),
    'enablewebservices' => (int)get_config('core', 'enablewebservices'),
    'enablemobilewebservice' => (int)get_config('core', 'enablemobilewebservice'),
    'webserviceprotocols' => get_config('core', 'webserviceprotocols'),
    'mobileservice_enabled' => (int)$mobile->enabled,
    'typeoflogin' => (int)get_config('tool_mobile', 'typeoflogin'),
    'multilang_strings' => array_key_exists('multilang', filter_get_string_filters()),
    'filterall' => (int)get_config('core', 'filterall'),
    'student1' => $DB->record_exists('user', ['username' => 'student1', 'deleted' => 0]),
], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES) . "\n";
