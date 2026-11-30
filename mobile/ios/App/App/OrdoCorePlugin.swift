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
//   secureGet({ key })           → { value }   Anmeldung beim Ordo-Konto (iOS-Schlüsselbund, eigener Dienst)
//   secureSet({ key, value })    → { ok }
//   secureRemove({ key })        → { ok }
//   appleSignIn({ nonce })       → { ok, idToken, authorizationCode, email?, fullName? }  Sign in with Apple

import AuthenticationServices
import Capacitor
import CryptoKit
import ImageIO
import QuickLook
import UIKit
import UniformTypeIdentifiers

@objc(OrdoCorePlugin)
public class OrdoCorePlugin: CAPPlugin, CAPBridgedPlugin, QLPreviewControllerDataSource,
    ASAuthorizationControllerDelegate, ASAuthorizationControllerPresentationContextProviding {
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
        CAPPluginMethod(name: "secureGet", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "secureSet", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "secureRemove", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "appleSignIn", returnType: CAPPluginReturnPromise),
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

    // MARK: Sicherer Speicher (Ordo-Konto)

    /// Eigener Dienst, getrennt vom Uni-Passwort („Studi-Helfer ILIAS“ in OrdoPython.m).
    private static let accountService = "de.studihelfer.app.account"

    private func accountQuery(_ key: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: Self.accountService,
            kSecAttrAccount as String: key,
        ]
    }

    private func accountKey(_ call: CAPPluginCall) -> String? {
        guard let key = call.getString("key"), !key.isEmpty, key.count <= 200 else { return nil }
        return key
    }

    @objc func secureGet(_ call: CAPPluginCall) {
        guard let key = accountKey(call) else {
            call.resolve(["value": NSNull()])
            return
        }
        var query = accountQuery(key)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &out)
        if status == errSecSuccess, let data = out as? Data, let text = String(data: data, encoding: .utf8) {
            call.resolve(["value": text])
        } else {
            if status != errSecItemNotFound { NSLog("[ordo] secureGet: \(status)") }
            call.resolve(["value": NSNull()])
        }
    }

    @objc func secureSet(_ call: CAPPluginCall) {
        guard let key = accountKey(call), let value = call.getString("value"), value.utf8.count <= 1_048_576 else {
            call.resolve(["ok": false, "code": "invalid", "message": "Invalid value."])
            return
        }
        let data = Data(value.utf8)
        let query = accountQuery(key)
        let update: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        var status = SecItemUpdate(query as CFDictionary, update as CFDictionary)
        if status == errSecItemNotFound {
            status = SecItemAdd(query.merging(update) { _, new in new } as CFDictionary, nil)
        }
        if status == errSecSuccess {
            call.resolve(["ok": true])
        } else {
            NSLog("[ordo] secureSet: \(status)")
            call.resolve(["ok": false, "code": "keychain", "message": "Your sign-in couldn't be saved on this iPad."])
        }
    }

    @objc func secureRemove(_ call: CAPPluginCall) {
        guard let key = accountKey(call) else {
            call.resolve(["ok": true])
            return
        }
        let status = SecItemDelete(accountQuery(key) as CFDictionary)
        if status == errSecSuccess || status == errSecItemNotFound {
            call.resolve(["ok": true])
        } else {
            NSLog("[ordo] secureRemove: \(status)")
            call.resolve(["ok": false, "code": "keychain", "message": "Your sign-in couldn't be removed from this iPad."])
        }
    }

    // MARK: Sign in with Apple

    /// Laufende Anfrage (Apple meldet sich über den Delegate). Nur eine gleichzeitig.
    private var appleCall: CAPPluginCall?
    private var appleController: ASAuthorizationController?

    /// nonce = Rohwert. Apple bekommt den SHA-256 davon, Supabase (signInWithIdToken) den Rohwert.
    /// Braucht die Fähigkeit „Sign in with Apple“ (kommt mit dem Apple-Konto, mobile/APPSTORE.md); ohne sie meldet
    /// Apple einen Fehler, der hier als "unsupported" zurückgeht.
    @objc func appleSignIn(_ call: CAPPluginCall) {
        guard let nonce = call.getString("nonce"), !nonce.isEmpty else {
            call.resolve(["ok": false, "code": "invalid", "message": "Sign in with Apple needs a nonce."])
            return
        }
        DispatchQueue.main.async {
            if let pending = self.appleCall {
                pending.resolve(["ok": false, "code": "cancelled", "message": "Sign in with Apple was started again."])
            }
            let request = ASAuthorizationAppleIDProvider().createRequest()
            request.requestedScopes = [.email, .fullName]
            request.nonce = SHA256.hash(data: Data(nonce.utf8)).map { String(format: "%02x", $0) }.joined()
            let controller = ASAuthorizationController(authorizationRequests: [request])
            controller.delegate = self
            controller.presentationContextProvider = self
            self.appleCall = call
            self.appleController = controller
            controller.performRequests()
        }
    }

    public func presentationAnchor(for controller: ASAuthorizationController) -> ASPresentationAnchor {
        bridge?.webView?.window ?? bridge?.viewController?.view.window ?? ASPresentationAnchor()
    }

    private func finishApple(_ result: [String: Any]) {
        appleCall?.resolve(result)
        appleCall = nil
        appleController = nil
    }

    public func authorizationController(controller: ASAuthorizationController, didCompleteWithAuthorization authorization: ASAuthorization) {
        guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential,
              let tokenData = credential.identityToken, let idToken = String(data: tokenData, encoding: .utf8) else {
            finishApple(["ok": false, "code": "internal", "message": "Apple didn't send a sign-in token. Please try again."])
            return
        }
        var result: [String: Any] = [
            "ok": true,
            "idToken": idToken,
            "authorizationCode": credential.authorizationCode.flatMap { String(data: $0, encoding: .utf8) } ?? "",
        ]
        // E-Mail und Name gibt Apple nur bei der ersten Anmeldung
        if let email = credential.email { result["email"] = email }
        if let name = credential.fullName {
            let text = PersonNameComponentsFormatter.localizedString(from: name, style: .default)
            if !text.isEmpty { result["fullName"] = text }
        }
        finishApple(result)
    }

    public func authorizationController(controller: ASAuthorizationController, didCompleteWithError error: Error) {
        let code = (error as? ASAuthorizationError)?.code
        switch code {
        case .canceled?:
            finishApple(["ok": false, "code": "cancelled", "message": "Sign in with Apple was cancelled."])
        case .unknown?, .notHandled?:
            // So meldet sich Apple u. a., wenn die Fähigkeit „Sign in with Apple“ fehlt
            NSLog("[ordo] appleSignIn: \(error)")
            finishApple(["ok": false, "code": "unsupported", "message": "Sign in with Apple isn't available in this version yet. Use your email instead."])
        default:
            NSLog("[ordo] appleSignIn: \(error)")
            finishApple(["ok": false, "code": "internal", "message": "Sign in with Apple didn't work. Please try again."])
        }
    }
}
