// M17.10: genau ein Foto mit der Kamera des Macs. Das JPEG geht nur auf die Standardausgabe,
// nie in eine Datei. Danach zeigt ein Fenster ein paar Sekunden, was aufgenommen wurde.
// Ende 3: kein Kamerazugriff erlaubt. Ende 1: keine Kamera oder keine Aufnahme.

import AVFoundation
import AppKit

let showSeconds = 6.0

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
if session.canSetSessionPreset(.hd1280x720) { session.sessionPreset = .hd1280x720 }
guard session.canAddInput(input), session.canAddOutput(output) else { fail(1) }
session.addInput(input)
session.addOutput(output)
session.startRunning()
Thread.sleep(forTimeInterval: 1.2)  // Belichtung einpendeln lassen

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

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let size = NSSize(width: 480, height: 480 * picture.size.height / max(picture.size.width, 1))
let window = NSWindow(
    contentRect: NSRect(origin: .zero, size: size), styleMask: [.titled], backing: .buffered,
    defer: false)
window.title = "JARVIS hat dieses Foto aufgenommen (wird nicht gespeichert)"
let view = NSImageView(frame: NSRect(origin: .zero, size: size))
view.image = picture
view.imageScaling = .scaleProportionallyUpOrDown
window.contentView = view
window.level = .floating
window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]  // auch über Vollbild
window.center()
window.orderFrontRegardless()
DispatchQueue.main.asyncAfter(deadline: .now() + showSeconds) { exit(0) }
app.run()
