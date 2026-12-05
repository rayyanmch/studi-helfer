<?php
// Schaltet einzelne Einstellungen des Test-Moodles um (für Fehlerfälle in den Fixtures; record_fixtures.py stellt
// danach zurück). Aufruf: bash moodle.sh php php/setting.php ORDO_SETTING=<name> ORDO_VALUE=<wert>
//   mobile       0/1  Mobile-Dienst über Moodles Admin-Einstellung (mit allen Nebenwirkungen, wie configure.php)
//   maintenance  0/1  Wartungsmodus wie in der Admin-Oberfläche (maintenance_enabled)
//   typeoflogin  1/2/3  Anmeldeart der App (tool_mobile)
//   webservices  0/1  Web-Services insgesamt (enablewebservices; so schalten manche Unis alle Apps ab)
// Gibt den neuen Stand als JSON aus.

define('CLI_SCRIPT', true);
require('/var/www/html/config.php');
require_once($CFG->libdir . '/adminlib.php');

$name = getenv('ORDO_SETTING');
$value = getenv('ORDO_VALUE');
switch ($name) {
    case 'mobile':
        $setting = new admin_setting_enablemobileservice('enablemobilewebservice', '', '', 0);
        $setting->write_setting($value === '1' ? 1 : 0);
        break;
    case 'maintenance':
        set_config('maintenance_enabled', $value === '1' ? 1 : 0);
        break;
    case 'webservices':
        set_config('enablewebservices', $value === '1' ? 1 : 0);
        break;
    case 'typeoflogin':
        if (!in_array($value, ['1', '2', '3'], true)) {
            fwrite(STDERR, "typeoflogin muss 1, 2 oder 3 sein\n");
            exit(2);
        }
        set_config('typeoflogin', (int)$value, 'tool_mobile');
        break;
    default:
        fwrite(STDERR, "Unbekannte Einstellung: $name\n");
        exit(2);
}
purge_all_caches();
$mobile = $DB->get_record('external_services', ['shortname' => MOODLE_OFFICIAL_MOBILE_SERVICE]);
echo json_encode([
    'enablewebservices' => (int)get_config('core', 'enablewebservices'),
    'enablemobilewebservice' => (int)get_config('core', 'enablemobilewebservice'),
    'mobileservice_enabled' => (int)$mobile->enabled,
    'maintenance_enabled' => (int)get_config('core', 'maintenance_enabled'),
    'typeoflogin' => (int)get_config('tool_mobile', 'typeoflogin'),
]) . "\n";
