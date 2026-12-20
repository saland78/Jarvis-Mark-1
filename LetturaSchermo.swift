import Foundation
import Vision

// Riceve un solo fotogramma, senza aprire file né eseguire il testo riconosciuto.
let frame = FileHandle.standardInput.readDataToEndOfFile()
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["it-IT", "en-US"]
request.usesLanguageCorrection = false
do {
    try VNImageRequestHandler(data: frame).perform([request])
    for result in request.results ?? [] {
        if let text = result.topCandidates(1).first, text.confidence >= 0.45 {
            print(text.string)
        }
    }
} catch {
    exit(1)
}
