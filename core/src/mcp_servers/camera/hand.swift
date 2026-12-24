// M17.10 Handstopp: sucht mit Apples Vision nach Händen, solange JARVIS spricht. Auf die
// Standardausgabe geht je Blick eine Zeile mit den Punkten der Hände, nie ein Bild; jedes Bild
// wird nach dem Blick verworfen. Ende, sobald die Standardeingabe schließt, spätestens nach fünf
// Minuten (Ende 4): die Kamera läuft nie dauerhaft, auch nicht, wenn JARVIS hängt.
// Ende 3: kein Kamerazugriff erlaubt. Ende 1: keine Kamera.

import AVFoundation
import Vision

let looksPerSecond = 8.0
let longestSeconds = 300.0
// Reihenfolge wie in jarvis_voice/hand.py
let joints: [VNHumanHandPoseObservation.JointName] = [
    .wrist, .thumbTip,
    .indexMCP, .indexPIP, .indexTip,
    .middleMCP, .middlePIP, .middleTip,
    .ringMCP, .ringPIP, .ringTip,
    .littleMCP, .littlePIP, .littleTip,
]

let request: VNDetectHumanHandPoseRequest = {
    let request = VNDetectHumanHandPoseRequest()
    request.maximumHandCount = 2  // die zweite kann am Kinn liegen
    return request
}()

/// Punkte in Bildhöhen, y nach oben: "x,y,sicherheit ..." je Hand, Hände durch "|" getrennt.
func look(_ handler: VNImageRequestHandler, aspect: Double) -> String {
    guard (try? handler.perform([request])) != nil else { return "" }
    return (request.results ?? []).compactMap { hand -> String? in
        guard let points = try? hand.recognizedPoints(.all) else { return nil }
        return joints.map { name in
            guard let p = points[name] else { return "0,0,0" }
            return String(
                format: "%.4f,%.4f,%.2f", Double(p.location.x) * aspect, Double(p.location.y),
                p.confidence)
        }.joined(separator: " ")
    }.joined(separator: "|")
}

// --- Kamera ---

final class Eye: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    var next = 0.0

    func captureOutput(
        _ output: AVCaptureOutput, didOutput buffer: CMSampleBuffer,
        from connection: AVCaptureConnection
    ) {
        let now = ProcessInfo.processInfo.systemUptime
        guard now >= next, let image = CMSampleBufferGetImageBuffer(buffer) else { return }
        next = now + 1 / looksPerSecond
        let aspect =
            Double(CVPixelBufferGetWidth(image)) / Double(max(CVPixelBufferGetHeight(image), 1))
        let line = look(VNImageRequestHandler(cvPixelBuffer: image), aspect: aspect) + "\n"
        FileHandle.standardOutput.write(Data(line.utf8))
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
    if !granted { exit(3) }
default:
    exit(3)
}

guard let camera = AVCaptureDevice.default(for: .video),
    let input = try? AVCaptureDeviceInput(device: camera)
else { exit(1) }

let session = AVCaptureSession()
let output = AVCaptureVideoDataOutput()
output.alwaysDiscardsLateVideoFrames = true
if session.canSetSessionPreset(.vga640x480) { session.sessionPreset = .vga640x480 }
guard session.canAddInput(input), session.canAddOutput(output) else { exit(1) }
session.addInput(input)
session.addOutput(output)
let eye = Eye()
output.setSampleBufferDelegate(eye, queue: DispatchQueue(label: "hand"))
session.startRunning()
DispatchQueue.global().asyncAfter(deadline: .now() + longestSeconds) { exit(4) }
_ = FileHandle.standardInput.readDataToEndOfFile()
session.stopRunning()
exit(0)
