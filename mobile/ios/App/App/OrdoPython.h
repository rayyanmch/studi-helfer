// Eingebettetes Python für Ordo (iPad/iPhone).
//
// Startet CPython einmal pro App-Prozess und beantwortet Aufrufe der Oberfläche über
// studi_sync.appapi.call(method, args_json) (Python-Fassung von window.studi, siehe
// services/ilias-sync/studi_sync/appapi). Stellt Python das Modul `_ordo_native` bereit
// (iOS-Schlüsselbund für das Uni-Passwort).

#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

@interface OrdoPython : NSObject

/// Startet Python (nur beim ersten Aufruf, danach sofort). Gibt bei Fehler eine Meldung zurück, sonst nil.
+ (nullable NSString *)start;

/// Ruft studi_sync.appapi.call auf und gibt das JSON-Ergebnis zurück. Blockiert den aufrufenden
/// Thread, bis Python fertig ist; deshalb nie auf dem Hauptthread aufrufen.
+ (NSString *)call:(NSString *)method argsJSON:(NSString *)argsJSON;

/// Ordner der App-Daten (Application Support/Studi-Helfer) und der Uni-Dateien (Documents/Uni).
+ (NSString *)dataDirectory;
+ (NSString *)filesDirectory;

@end

NS_ASSUME_NONNULL_END
