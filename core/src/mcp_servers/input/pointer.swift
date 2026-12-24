// M17.7: das Fenster des eigenen Zeigers am Mac. Zeigt nur an, was pointer.py zeichnet: über allem,
// durchlässig für Klicks, nie im Vordergrund, ohne Symbol im Dock.
// Von der Standardeingabe je Bild: x, y (Int32, Punkte ab oben links, Mitte des Bildes), Deckkraft
// (Int32, 0 bis 255), Länge (Int32; 0 = Bild wie zuvor), dann das Bild (BGRA, vormultipliziert).
// Endet mit der Eingabe, also spätestens mit dem Server.

import AppKit

guard CommandLine.arguments.count == 2, let side = Int(CommandLine.arguments[1]) else { exit(1) }

let app = NSApplication.shared
// Nicht .accessory: das holt macOS beim Start nach vorne, und der Pilot sieht dann weder die App noch
// ihr Eingabefeld (gemessen 24.12.).
app.setActivationPolicy(.prohibited)
let window = NSPanel(
    contentRect: NSRect(x: 0, y: 0, width: side, height: side),
    styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
window.isOpaque = false
window.backgroundColor = .clear
window.hasShadow = false
window.ignoresMouseEvents = true
window.hidesOnDeactivate = false
window.level = .screenSaver
window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
window.setAccessibilityElement(false)
let layer = CALayer()
window.contentView!.layer = layer
window.contentView!.wantsLayer = true

func picture(_ data: Data) -> CGImage? {
    guard let source = CGDataProvider(data: data as CFData) else { return nil }
    let info = CGBitmapInfo(
        rawValue: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)
    return CGImage(
        width: side, height: side, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: side * 4,
        space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: info, provider: source,
        decode: nil, shouldInterpolate: true, intent: .defaultIntent)
}

@MainActor
func show(_ x: Int, _ y: Int, _ alpha: Int, _ image: CGImage?) {
    // Cocoa zählt vom unteren Rand des Hauptbildschirms, die Bedienungshilfen vom oberen.
    let top = NSScreen.screens.first?.frame.maxY ?? 0
    if let image {
        CATransaction.begin()
        CATransaction.setDisableActions(true)  // sonst blendet macOS zwischen den Bildern über
        layer.contents = image
        CATransaction.commit()
    }
    window.alphaValue = CGFloat(alpha) / 255
    window.setFrameOrigin(NSPoint(x: CGFloat(x - side / 2), y: top - CGFloat(y + side / 2)))
    if !window.isVisible { window.orderFrontRegardless() }
}

Thread.detachNewThread {
    let input = FileHandle.standardInput
    func read(_ count: Int) -> Data? {
        var data = Data()
        while data.count < count {
            guard let more = try? input.read(upToCount: count - data.count), !more.isEmpty
            else { return nil }
            data.append(more)
        }
        return data
    }
    while let head = read(16) {
        let n = head.withUnsafeBytes { raw in
            (0..<4).map { Int(raw.loadUnaligned(fromByteOffset: $0 * 4, as: Int32.self)) }
        }
        var image: CGImage?
        if n[3] > 0 {
            guard n[3] == side * side * 4, let data = read(n[3]) else { break }
            image = picture(data)
        }
        DispatchQueue.main.sync { MainActor.assumeIsolated { show(n[0], n[1], n[2], image) } }
    }
    exit(0)
}
app.run()
