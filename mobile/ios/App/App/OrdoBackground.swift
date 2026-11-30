// Abruf im Hintergrund (iPad/iPhone).
//
// iOS entscheidet selbst, wann eine App im Hintergrund laufen darf. Ordo meldet zwei Aufgaben an:
//  - de.studihelfer.app.refresh (BGAppRefreshTask): kurz, ein paar Mal am Tag
//  - de.studihelfer.app.sync (BGProcessingTask): länger, meist nachts am Ladekabel
// Beide starten denselben Abruf über Python (startSync) und brechen ihn ab, wenn iOS die Zeit beendet;
// schon geladene Dateien bleiben. Nach einem Abruf mit neuen Dateien kommt eine Mitteilung.
// Läuft ein Abruf, wenn man die App verlässt, bekommt er noch etwas Zeit (beginBackgroundTask).

import BackgroundTasks
import UIKit
import UserNotifications

enum OrdoBackground {
    static let refreshTask = "de.studihelfer.app.refresh"
    static let syncTask = "de.studihelfer.app.sync"
    private static let queue = DispatchQueue(label: "de.studihelfer.background", qos: .utility)

    // MARK: Anmelden und planen

    /// Muss vor dem Ende von application(_:didFinishLaunchingWithOptions:) laufen.
    static func register() {
        for id in [refreshTask, syncTask] {
            BGTaskScheduler.shared.register(forTaskWithIdentifier: id, using: nil) { task in
                handle(task)
            }
        }
    }

    /// Nächsten Abruf planen (beim Verlassen der App und nach jedem Hintergrund-Abruf).
    static func schedule() {
        guard let config = readConfig(), wantsBackground(config) else {
            BGTaskScheduler.shared.cancelAllTaskRequests()
            return
        }
        let start = nextStart(config)
        let refresh = BGAppRefreshTaskRequest(identifier: refreshTask)
        refresh.earliestBeginDate = start
        let processing = BGProcessingTaskRequest(identifier: syncTask)
        processing.earliestBeginDate = start
        processing.requiresNetworkConnectivity = true
        processing.requiresExternalPower = false
        do {
            try BGTaskScheduler.shared.submit(refresh)
            try BGTaskScheduler.shared.submit(processing)
        } catch {
            NSLog("[Ordo] Hintergrund-Abruf nicht geplant: \(error.localizedDescription)")
        }
    }

    // MARK: Abruf im Hintergrund

    private static func handle(_ task: BGTask) {
        schedule()
        let cancelled = Flag()
        let finished = Flag() // setTaskCompleted genau einmal
        let complete: (Bool) -> Void = { ok in
            if finished.setIfUnset() { task.setTaskCompleted(success: ok) }
        }
        task.expirationHandler = {
            // Zeit vorbei: Abruf abbrechen (fertige Dateien bleiben) und iOS sofort Bescheid geben
            cancelled.set()
            DispatchQueue.global(qos: .userInitiated).async { _ = OrdoPython.call("cancelSync", argsJSON: "[]") }
            complete(false)
        }
        queue.async {
            let ok = runSync(cancelled: cancelled)
            complete(ok)
        }
    }

    /// Startet einen Abruf und wartet, bis er wirklich fertig ist. Meldet die neuen Dateien genau dieses Laufs
    /// (auch eines abgebrochenen: was er geladen hat, ist neu). true, wenn er ohne Fehler endete.
    private static func runSync(cancelled: Flag) -> Bool {
        guard !cancelled.isSet else { return false } // Zeit schon vorbei, bevor die Warteschlange dran war
        let startedAt = Date().timeIntervalSince1970
        let started = call("startSync", args: "[{\"trigger\":\"auto\"}]")
        guard started?["ok"] as? Bool == true else { return false }
        waitWhileRunning(cancelled: cancelled)
        if cancelled.isSet { waitForEnd(seconds: 4) } // Abbruch braucht meist 0,2–0,5 s
        guard let run = runSince(startedAt) else { return false } // eigener Lauf noch nicht eingetragen: nichts melden
        notifyNewFiles(run)
        return run["status"] as? String == "ok"
    }

    /// Lauf, der nach `time` begonnen hat (runs.jsonl ist alt → neu sortiert).
    private static func runSince(_ time: TimeInterval) -> [String: Any]? {
        let runs = callAny("getRuns", args: "[5]") as? [[String: Any]] ?? []
        return runs.reversed().first { ($0["start"] as? Double ?? 0) >= time - 2 }
    }

    private static func waitForEnd(seconds: Double) {
        let until = Date().addingTimeInterval(seconds)
        while Date() < until, call("getSyncState")?["running"] as? Bool == true {
            Thread.sleep(forTimeInterval: 0.3)
        }
    }

    private static func waitWhileRunning(cancelled: Flag) {
        Thread.sleep(forTimeInterval: 1)
        while !cancelled.isSet, call("getSyncState")?["running"] as? Bool == true {
            Thread.sleep(forTimeInterval: 2)
        }
    }

    // MARK: Neue Regeln nach einem Update

    /// Wie applyNewRules in der Mac-App: Stundenplan und Fristen aus Übungsblättern einmal je Fassung
    /// neu rechnen (ohne ILIAS), damit verbesserte Regeln sofort gelten, nicht erst nach dem nächsten Abruf.
    static func applyNewRulesIfNeeded() {
        queue.async {
            let bundle = Bundle.main
            let rules = ["orga.py", "sheets.py", "textfix.py"].map { name -> String in
                let path = (bundle.resourcePath ?? "") + "/ordo_app/studi_sync/" + name
                let date = (try? FileManager.default.attributesOfItem(atPath: path)[.modificationDate]) as? Date
                return String(Int(date?.timeIntervalSince1970 ?? 0))
            }
            let version = ([bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? ""] + rules).joined(separator: "|")
            let key = "ordo.rulesVersion"
            guard UserDefaults.standard.string(forKey: key) != version,
                  call("getStatus")?["configured"] as? Bool == true else { return }
            if call("refreshRules")?["ok"] as? Bool == true {
                UserDefaults.standard.set(version, forKey: key)
            }
        }
    }

    // MARK: Abruf beim Öffnen der App

    /// Beim Öffnen holen, wenn der letzte Abruf älter ist als der gewählte Abstand (täglich: 6 h wie auf dem Mac).
    /// Auf iOS ist der Abruf im Hintergrund unzuverlässig, deshalb hier großzügiger als nur „einmal am Tag“.
    static func willEnterForeground() {
        queue.async {
            guard let status = call("getStatus"), status["loggedIn"] as? Bool == true,
                  status["configured"] as? Bool == true,
                  (status["sync"] as? [String: Any])?["running"] as? Bool != true else { return }
            let every = ((readConfig()?["schedule"] as? [String: Any])?["every"] as? String) ?? "daily"
            let intervals: [String: TimeInterval] = ["30m": 1800, "1h": 3600, "3h": 10800]
            let threshold: TimeInterval = intervals[every] ?? 21600 // täglich: 6 h wie auf dem Mac
            // Nur vollständige Läufe zählen: Ein im Hintergrund abgebrochener oder offline gebliebener Lauf
            // hat vielleicht nur die ersten Kurse geholt.
            let runs = callAny("getRuns", args: "[10]") as? [[String: Any]] ?? []
            let lastComplete = runs.reversed().first { ["ok", "error"].contains($0["status"] as? String ?? "") }
            if let end = lastComplete?["end"] as? Double, Date().timeIntervalSince1970 - end < threshold {
                return
            }
            _ = call("startSync")
        }
    }

    // MARK: Abruf läuft weiter, wenn man die App verlässt

    static func didEnterBackground() {
        schedule()
        queue.async {
            guard call("getSyncState")?["running"] as? Bool == true else { return }
            var id = UIBackgroundTaskIdentifier.invalid
            let cancelled = Flag()
            DispatchQueue.main.sync {
                id = UIApplication.shared.beginBackgroundTask(withName: "Ordo sync") {
                    // Zeit vorbei: Abruf läuft beim nächsten Öffnen weiter (Python merkt den Abbruch)
                    cancelled.set()
                    if id != .invalid { UIApplication.shared.endBackgroundTask(id) }
                    id = .invalid
                }
            }
            waitWhileRunning(cancelled: cancelled)
            DispatchQueue.main.async {
                if id != .invalid { UIApplication.shared.endBackgroundTask(id) }
                id = .invalid
            }
        }
    }

    // MARK: Mitteilung bei neuen Dateien

    private static func notifyNewFiles(_ run: [String: Any]) {
        guard UIApplication.sharedStateIsBackground, readConfig()?["notifications"] as? Bool != false else { return }
        let added = run["added"] as? [[String: Any]] ?? []
        guard !added.isEmpty else { return }
        var courses: [String] = []
        for item in added {
            if let course = item["course"] as? String, !courses.contains(course) { courses.append(course) }
        }
        let content = UNMutableNotificationContent()
        content.title = added.count == 1 ? "1 new file" : "\(added.count) new files"
        content.body = courses.isEmpty ? "Open Ordo to see what's new." : "In " + listText(courses) + "."
        content.sound = .default
        content.userInfo = ["ordo": "new"]
        let request = UNNotificationRequest(identifier: "ordo-new-\(Int(Date().timeIntervalSince1970))", content: content, trigger: nil)
        UNUserNotificationCenter.current().add(request)
    }

    private static func listText(_ items: [String]) -> String {
        let shown = Array(items.prefix(3))
        let rest = items.count - shown.count
        let head = shown.joined(separator: ", ")
        return rest > 0 ? "\(head) and \(rest) more" : head
    }

    // MARK: Hilfen

    private static func call(_ method: String, args: String = "[]") -> [String: Any]? {
        callAny(method, args: args) as? [String: Any]
    }

    private static func callAny(_ method: String, args: String = "[]") -> Any? {
        let json = OrdoPython.call(method, argsJSON: args)
        return try? JSONSerialization.jsonObject(with: Data(json.utf8))
    }

    private static func readConfig() -> [String: Any]? {
        let url = URL(fileURLWithPath: OrdoPython.dataDirectory()).appendingPathComponent("config.json")
        guard let data = try? Data(contentsOf: url) else { return nil }
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
    }

    private static func wantsBackground(_ config: [String: Any]) -> Bool {
        guard config["username"] as? String != nil,
              let courses = config["courses"] as? [[String: Any]],
              courses.contains(where: { $0["selected"] as? Bool == true }) else { return false }
        return (config["schedule"] as? [String: Any])?["enabled"] as? Bool ?? true
    }

    /// Frühester Start: alle 30 min / 1 h / 3 h oder täglich zur Uhrzeit (wie die Mac-Einstellung).
    private static func nextStart(_ config: [String: Any]) -> Date {
        let schedule = config["schedule"] as? [String: Any] ?? [:]
        switch schedule["every"] as? String {
        case "30m": return Date(timeIntervalSinceNow: 30 * 60)
        case "1h": return Date(timeIntervalSinceNow: 60 * 60)
        case "3h": return Date(timeIntervalSinceNow: 3 * 60 * 60)
        default:
            let parts = (schedule["time"] as? String ?? "07:00").split(separator: ":").compactMap { Int($0) }
            var components = DateComponents()
            components.hour = parts.first ?? 7
            components.minute = parts.count > 1 ? parts[1] : 0
            return Calendar.current.nextDate(after: Date(), matching: components, matchingPolicy: .nextTime)
                ?? Date(timeIntervalSinceNow: 12 * 60 * 60)
        }
    }

    /// Kleiner threadsicherer Merker.
    final class Flag {
        private let lock = NSLock()
        private var value = false
        var isSet: Bool { lock.lock(); defer { lock.unlock() }; return value }
        func set() { lock.lock(); value = true; lock.unlock() }
        /// Setzt die Marke; true nur für den ersten Aufrufer.
        func setIfUnset() -> Bool {
            lock.lock(); defer { lock.unlock() }
            if value { return false }
            value = true
            return true
        }
    }
}

private extension UIApplication {
    /// Ob die App gerade nicht vorn ist (dann lohnt eine Mitteilung). Sicher von jedem Thread.
    static var sharedStateIsBackground: Bool {
        if Thread.isMainThread { return shared.applicationState != .active }
        return DispatchQueue.main.sync { shared.applicationState != .active }
    }
}
