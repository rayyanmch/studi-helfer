// Erzeugt aus dem Logo (web/public/brand/logo-1024.png, Ecken freigestellt) die iOS-Bilder:
//  - App-Symbol 1024×1024 ohne Transparenz: Ecken in der Farbe der Kachel an der jeweiligen Ecke,
//    iOS rundet selbst ab
//  - Startbild 2732×2732: Logo mittig auf dem Hintergrund der App (#f2f4f7, wie --bg)
// Aufruf: swift mobile/scripts/make-icons.swift   (aus dem Repo-Ordner)

import AppKit
import CoreGraphics
import Foundation

let repo = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let logoURL = repo.appendingPathComponent("web/public/brand/logo-1024.png")
let assets = repo.appendingPathComponent("mobile/ios/App/App/Assets.xcassets")

guard let source = NSImage(contentsOf: logoURL)?.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    fatalError("Logo nicht gefunden: \(logoURL.path)")
}

func context(_ size: Int) -> CGContext {
    CGContext(data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: 0,
              space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
}

func save(_ image: CGImage, _ url: URL) {
    let rep = NSBitmapImageRep(cgImage: image)
    try! rep.representation(using: .png, properties: [:])!.write(to: url)
    print("geschrieben:", url.path)
}

/// Farbe eines Pixels im Logo (x, y von oben links).
func pixel(_ x: Int, _ y: Int) -> CGColor {
    let ctx = CGContext(data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.draw(source, in: CGRect(x: -x, y: -(source.height - 1 - y), width: source.width, height: source.height))
    let p = ctx.data!.assumingMemoryBound(to: UInt8.self)
    let a = max(CGFloat(p[3]), 1)
    return CGColor(srgbRed: CGFloat(p[0]) / a, green: CGFloat(p[1]) / a, blue: CGFloat(p[2]) / a, alpha: 1)
}

// App-Symbol: jede Ecke mit der Kachelfarbe kurz hinter der Rundung füllen
let size = source.width
let inset = size / 4 // Punkt auf der Kante, deutlich hinter der Rundung
let icon = context(size)
let half = CGFloat(size) / 2
let corners: [(CGRect, CGColor)] = [
    (CGRect(x: 0, y: half, width: half, height: half), pixel(inset, 4)), // oben links (CG: y nach oben)
    (CGRect(x: half, y: half, width: half, height: half), pixel(size - inset, 4)), // oben rechts
    (CGRect(x: 0, y: 0, width: half, height: half), pixel(inset, size - 5)), // unten links
    (CGRect(x: half, y: 0, width: half, height: half), pixel(size - inset, size - 5)), // unten rechts
]
for (rect, color) in corners {
    icon.setFillColor(color)
    icon.fill(rect)
}
icon.draw(source, in: CGRect(x: 0, y: 0, width: size, height: size))
save(icon.makeImage()!, assets.appendingPathComponent("AppIcon.appiconset/AppIcon-512@2x.png"))

// Startbild: Logo (Kachel mit Rundung) mittig auf dem App-Hintergrund
let splashSize = 2732
let splash = context(splashSize)
splash.setFillColor(CGColor(srgbRed: 0xf2 / 255, green: 0xf4 / 255, blue: 0xf7 / 255, alpha: 1))
splash.fill(CGRect(x: 0, y: 0, width: splashSize, height: splashSize))
let logo = 320.0
splash.draw(source, in: CGRect(x: (Double(splashSize) - logo) / 2, y: (Double(splashSize) - logo) / 2, width: logo, height: logo))
let splashImage = splash.makeImage()!
for name in ["splash-2732x2732.png", "splash-2732x2732-1.png", "splash-2732x2732-2.png"] {
    save(splashImage, assets.appendingPathComponent("Splash.imageset/\(name)"))
}
