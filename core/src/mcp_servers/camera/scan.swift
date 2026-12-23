// M11.4: ein Foto von der Standardeingabe: Blatt finden, entzerren, Text erkennen, alles mit Apples
// Vision auf diesem Mac. Auf die Standardausgabe geht JSON: {"text": "...", "pdf": "<base64>"},
// das PDF (nur das entzerrte Blatt) allein mit --pdf. Schreibt nie eine Datei.
// Ende 4: kein Blatt zu sehen. Ende 1: kein lesbares Bild.

import CoreImage
import Foundation
import Vision

let ocrLongSide = 2600.0  // kleine Schrift wird vor dem Lesen vergrößert
let minArea: CGFloat = 0.1  // Anteil am Foto: kleiner ist es eher ein Zettel an der Wand
let context = CIContext()

func read(_ image: CGImage, _ turn: CGImagePropertyOrientation) -> (text: String, score: Double) {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["de-DE", "en-US"]
    request.usesLanguageCorrection = true
    guard (try? VNImageRequestHandler(cgImage: image, orientation: turn).perform([request])) != nil
    else { return ("", 0) }
    var text = ""
    var score = 0.0
    for line in request.results ?? [] {
        guard let best = line.topCandidates(1).first else { continue }
        if !text.isEmpty { text += "\n" }
        text += best.string
        score += Double(best.confidence) * Double(best.string.count)
    }
    return (text, score)
}

func pdf(_ image: CGImage) -> Data? {
    let data = NSMutableData()
    let scale = 842 / Double(max(image.width, image.height))  // lange Seite wie A4
    var page = CGRect(
        x: 0, y: 0, width: Double(image.width) * scale, height: Double(image.height) * scale)
    guard let consumer = CGDataConsumer(data: data as CFMutableData),
        let target = CGContext(consumer: consumer, mediaBox: &page, nil)
    else { return nil }
    target.beginPDFPage(nil)
    target.draw(image, in: page)
    target.endPDFPage()
    target.closePDF()
    return data as Data
}

guard let photo = CIImage(data: FileHandle.standardInput.readDataToEndOfFile()) else { exit(1) }

let search = VNDetectDocumentSegmentationRequest()
try? VNImageRequestHandler(ciImage: photo).perform([search])
guard let sheet = search.results?.first, sheet.confidence > 0.5,
    sheet.boundingBox.width * sheet.boundingBox.height >= minArea
else { exit(4) }

func corner(_ point: CGPoint) -> CIVector {
    CIVector(x: point.x * photo.extent.width, y: point.y * photo.extent.height)
}
let flat = photo.applyingFilter(
    "CIPerspectiveCorrection",
    parameters: [
        "inputTopLeft": corner(sheet.topLeft), "inputTopRight": corner(sheet.topRight),
        "inputBottomLeft": corner(sheet.bottomLeft), "inputBottomRight": corner(sheet.bottomRight),
    ])
let zoom = max(1, ocrLongSide / max(flat.extent.width, flat.extent.height))
let large = flat.applyingFilter("CILanczosScaleTransform", parameters: ["inputScale": zoom])
guard let page = context.createCGImage(large, from: large.extent) else { exit(1) }

// Ein Blatt darf auch quer oder auf dem Kopf vor der Kamera sein: Es gilt die Lage, in der am
// meisten sicher zu lesen ist.
var turn = CGImagePropertyOrientation.up
var found = read(page, .up)
for other in [CGImagePropertyOrientation.right, .left, .down] {
    let next = read(page, other)
    if next.score > found.score { (turn, found) = (other, next) }
}

var reply = ["text": found.text]
if CommandLine.arguments.contains("--pdf") {
    let upright = CIImage(cgImage: page).oriented(turn)
    guard let image = context.createCGImage(upright, from: upright.extent), let data = pdf(image)
    else { exit(1) }
    reply["pdf"] = data.base64EncodedString()
}
guard let json = try? JSONSerialization.data(withJSONObject: reply) else { exit(1) }
FileHandle.standardOutput.write(json)
