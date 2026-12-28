import Foundation
import Vision

let request = VNRecognizeTextRequest()
request.recognitionLanguages = ["zh-Hans", "en-US"]
try VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1])).perform([request])
let rows: [[Any]] = (request.results ?? []).compactMap { observation in
    guard let text = observation.topCandidates(1).first else { return nil }
    let rect = observation.boundingBox
    return [text.string, rect.minX, rect.minY, rect.width, rect.height, text.confidence]
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: rows))
