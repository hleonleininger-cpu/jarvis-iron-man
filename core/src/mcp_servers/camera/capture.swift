// M17.10: genau ein Foto mit der Kamera des Macs. Das JPEG geht nur auf die Standardausgabe,
// nie in eine Datei. Danach zeigt ein Fenster ein paar Sekunden, was aufgenommen wurde.
// Mit --blatt (M11.4) zeigt das Fenster vorher ein paar Sekunden live, was die Kamera sieht, damit
// das Blatt richtig im Bild ist; aufgenommen wird auch dann nur ein Foto.
// Ende 3: kein Kamerazugriff erlaubt. Ende 1: keine Kamera oder keine Aufnahme.

import AVFoundation
import AppKit

let showSeconds = 6.0
let aimSeconds = 5.0
let sheet = CommandLine.arguments.contains("--blatt")

func fail(_ code: Int32) -> Never { exit(code) }

final class Shot: NSObject, AVCapturePhotoCaptureDelegate {
    var data: Data?
    let done = DispatchSemaphore(value: 0)

    func photoOutput(
        _ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto,
        error: Error?
    ) {
        if error == nil { data = photo.fileDataRepresentation() }
        done.signal()
    }
}

switch AVCaptureDevice.authorizationStatus(for: .video) {
case .authorized:
    break
case .notDetermined:
    // Die Frage beantwortet nur der Mensch am Mac.
    let asked = DispatchSemaphore(value: 0)
    var granted = false
    AVCaptureDevice.requestAccess(for: .video) { ok in
        granted = ok
        asked.signal()
    }
    asked.wait()
    if !granted { fail(3) }
default:
    fail(3)
}

guard let camera = AVCaptureDevice.default(for: .video),
    let input = try? AVCaptureDeviceInput(device: camera)
else { fail(1) }

let session = AVCaptureSession()
let output = AVCapturePhotoOutput()
let preset = sheet ? AVCaptureSession.Preset.photo : .hd1280x720  // Schrift braucht jedes Pixel
if session.canSetSessionPreset(preset) { session.sessionPreset = preset }
guard session.canAddInput(input), session.canAddOutput(output) else { fail(1) }
session.addInput(input)
session.addOutput(output)

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let window = NSWindow(
    contentRect: NSRect(x: 0, y: 0, width: 480, height: 270), styleMask: [.titled],
    backing: .buffered, defer: false)
window.level = .floating
window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]  // auch über Vollbild

session.startRunning()
if sheet {
    window.title = "Blatt quer und groß ins Bild halten, gleich kommt das Foto"
    window.setContentSize(NSSize(width: 800, height: 450))
    let live = NSView(frame: NSRect(x: 0, y: 0, width: 800, height: 450))
    live.wantsLayer = true
    let layer = AVCaptureVideoPreviewLayer(session: session)
    layer.frame = live.bounds
    live.layer?.addSublayer(layer)
    window.contentView = live
    window.center()
    window.orderFrontRegardless()
    RunLoop.main.run(until: Date(timeIntervalSinceNow: aimSeconds))
} else {
    Thread.sleep(forTimeInterval: 1.2)  // Belichtung einpendeln lassen
}

let shot = Shot()
output.capturePhoto(
    with: AVCapturePhotoSettings(format: [AVVideoCodecKey: AVVideoCodecType.jpeg]),
    delegate: shot)
let waited = shot.done.wait(timeout: .now() + 10)
session.stopRunning()  // das grüne Licht geht aus
guard waited == .success, let data = shot.data, let picture = NSImage(data: data) else {
    fail(1)
}

FileHandle.standardOutput.write(data)
try? FileHandle.standardOutput.close()  // JARVIS wertet aus, während das Fenster noch steht

let size = NSSize(width: 480, height: 480 * picture.size.height / max(picture.size.width, 1))
window.setContentSize(size)
window.title =
    sheet
    ? "JARVIS hat dieses Foto aufgenommen"
    : "JARVIS hat dieses Foto aufgenommen (wird nicht gespeichert)"
let view = NSImageView(frame: NSRect(origin: .zero, size: size))
view.image = picture
view.imageScaling = .scaleProportionallyUpOrDown
window.contentView = view
window.center()
window.orderFrontRegardless()
DispatchQueue.main.asyncAfter(deadline: .now() + showSeconds) { exit(0) }
app.run()
