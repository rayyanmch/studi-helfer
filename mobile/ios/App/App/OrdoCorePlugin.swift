// Brücke zwischen Oberfläche (web/src/lib/ios-backend.ts) und eingebettetem Python.
//
// JS: window.Capacitor.Plugins.OrdoCore
//   call({ method, args })      → { json }   studi_sync.appapi.call (Form wie window.studi, desktop.ts)
//   openFile({ path })           Vorschau (QuickLook) mit Teilen-Knopf
//   revealFile({ path })         Dateien-App am Ordner der Datei
//   shareFile({ path })          Teilen-Menü (z. B. „In GoodNotes öffnen“)
//   openUrl({ url })             Safari
//   thumb({ url, size })         → { dataUrl }  verkleinertes Mensa-Foto (Original hat ~4700 px)
//   info()                       → { platform, idiom, documents, version, build }

import Capacitor
import CryptoKit
import ImageIO
import QuickLook
import UIKit
import UniformTypeIdentifiers

@objc(OrdoCorePlugin)
public class OrdoCorePlugin: CAPPlugin, CAPBridgedPlugin, QLPreviewControllerDataSource {
    public let identifier = "OrdoCorePlugin"
    public let jsName = "OrdoCore"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "call", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "openFile", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "revealFile", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "shareFile", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "openUrl", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "thumb", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "info", returnType: CAPPluginReturnPromise),
    ]

    /// Python-Aufrufe dürfen gleichzeitig laufen (Login dauert Sekunden, getSyncState muss trotzdem antworten).
    private let pythonQueue = DispatchQueue(label: "de.studihelfer.python", qos: .userInitiated, attributes: .concurrent)
    private var previewURL: URL?

    // MARK: Python

    @objc func call(_ call: CAPPluginCall) {
        guard let method = call.getString("method"), !method.isEmpty else {
            call.reject("method missing")
            return
        }
        var argsJSON = call.getString("argsJson") ?? "[]"
        if call.getString("argsJson") == nil, let args = call.getArray("args") {
            if let data = try? JSONSerialization.data(withJSONObject: args, options: [.fragmentsAllowed]),
               let text = String(data: data, encoding: .utf8) {
                argsJSON = text
            }
        }
        pythonQueue.async {
            let json = OrdoPython.call(method, argsJSON: argsJSON)
            call.resolve(["json": json])
        }
    }

    // MARK: Dateien

    /// Nur Dateien der App (Uni-Ordner, App-Daten) öffnen, nie beliebige Pfade.
    private func allowedFileURL(_ call: CAPPluginCall) -> URL? {
        guard let path = call.getString("path"), !path.isEmpty else { return nil }
        let url = URL(fileURLWithPath: path).standardizedFileURL.resolvingSymlinksInPath()
        let roots = [OrdoPython.filesDirectory(), OrdoPython.dataDirectory()].map {
            URL(fileURLWithPath: $0).standardizedFileURL.resolvingSymlinksInPath().path
        }
        // Der Uni-Ordner selbst („Show in Files“) oder etwas darin
        guard roots.contains(where: { url.path == $0 || url.path.hasPrefix($0 + "/") }) else { return nil }
        return url
    }

    @objc func openFile(_ call: CAPPluginCall) {
        guard let url = allowedFileURL(call), FileManager.default.fileExists(atPath: url.path) else {
            call.resolve(["ok": false, "code": "invalid", "message": "This file isn't on your iPad anymore."])
            return
        }
        DispatchQueue.main.async {
            self.previewURL = url
            let preview = QLPreviewController()
            preview.dataSource = self
            self.bridge?.viewController?.present(preview, animated: true)
            call.resolve(["ok": true])
        }
    }

    public func numberOfPreviewItems(in controller: QLPreviewController) -> Int { previewURL == nil ? 0 : 1 }

    public func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> QLPreviewItem {
        (previewURL ?? URL(fileURLWithPath: "/")) as NSURL
    }

    @objc func revealFile(_ call: CAPPluginCall) {
        guard let url = allowedFileURL(call) else {
            call.resolve(["ok": false, "code": "invalid", "message": "This file isn't on your iPad anymore."])
            return
        }
        var isDir: ObjCBool = false
        let exists = FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir)
        let folder = exists && isDir.boolValue ? url : url.deletingLastPathComponent()
        // shareddocuments:// öffnet die Dateien-App an diesem Ordner
        let encoded = folder.path.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? folder.path
        guard let target = URL(string: "shareddocuments://\(encoded)") else {
            call.resolve(["ok": false, "code": "invalid", "message": "Couldn't open the Files app."])
            return
        }
        DispatchQueue.main.async {
            UIApplication.shared.open(target) { ok in
                call.resolve(ok ? ["ok": true] : ["ok": false, "code": "unsupported", "message": "Couldn't open the Files app."])
            }
        }
    }

    @objc func shareFile(_ call: CAPPluginCall) {
        guard let url = allowedFileURL(call), FileManager.default.fileExists(atPath: url.path) else {
            call.resolve(["ok": false, "code": "invalid", "message": "This file isn't on your iPad anymore."])
            return
        }
        DispatchQueue.main.async {
            guard let host = self.bridge?.viewController else {
                call.resolve(["ok": false, "code": "internal", "message": "Couldn't share the file."])
                return
            }
            let sheet = UIActivityViewController(activityItems: [url], applicationActivities: nil)
            if let pop = sheet.popoverPresentationController { // iPad: Menü braucht einen Anker
                pop.sourceView = host.view
                pop.sourceRect = CGRect(x: host.view.bounds.midX, y: host.view.bounds.midY, width: 1, height: 1)
                pop.permittedArrowDirections = []
            }
            host.present(sheet, animated: true)
            call.resolve(["ok": true])
        }
    }

    // MARK: Links

    @objc func openUrl(_ call: CAPPluginCall) {
        guard let text = call.getString("url"), let url = URL(string: text),
              let scheme = url.scheme?.lowercased(), ["https", "http", "mailto"].contains(scheme) else {
            call.resolve(["ok": false])
            return
        }
        DispatchQueue.main.async {
            UIApplication.shared.open(url) { ok in call.resolve(["ok": ok]) }
        }
    }

    // MARK: Mensa-Fotos

    @objc func thumb(_ call: CAPPluginCall) {
        guard let text = call.getString("url"), let url = URL(string: text), url.scheme == "https" else {
            call.resolve(["dataUrl": NSNull()])
            return
        }
        let large = call.getString("size") == "large"
        let maxPixel = large ? 1200 : 360
        let key = SHA256.hash(data: Data("\(maxPixel)|\(text)".utf8)).map { String(format: "%02x", $0) }.joined()
        let cacheDir = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("mensa-thumbs", isDirectory: true)
        let cached = cacheDir.appendingPathComponent("\(key).png")
        if let data = try? Data(contentsOf: cached) {
            call.resolve(["dataUrl": "data:image/png;base64," + data.base64EncodedString()])
            return
        }
        URLSession.shared.dataTask(with: url) { data, response, _ in
            guard let data, (response as? HTTPURLResponse)?.statusCode == 200,
                  let source = CGImageSourceCreateWithData(data as CFData, nil),
                  let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
                      kCGImageSourceCreateThumbnailFromImageAlways: true,
                      kCGImageSourceCreateThumbnailWithTransform: true,
                      kCGImageSourceThumbnailMaxPixelSize: maxPixel,
                  ] as CFDictionary),
                  let png = UIImage(cgImage: image).pngData() else {
                call.resolve(["dataUrl": NSNull()])
                return
            }
            try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
            try? png.write(to: cached, options: .atomic)
            call.resolve(["dataUrl": "data:image/png;base64," + png.base64EncodedString()])
        }.resume()
    }

    // MARK: Gerät

    @objc func info(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            let bundle = Bundle.main
            call.resolve([
                "platform": "ios",
                "idiom": UIDevice.current.userInterfaceIdiom == .pad ? "pad" : "phone",
                "documents": OrdoPython.filesDirectory(),
                "version": bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "",
                "build": bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "",
            ])
        }
    }
}
