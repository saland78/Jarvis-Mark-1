// Il testo resta in memoria e transita solo sulla pipe locale.
import Foundation
import NaturalLanguage

guard let embedding = NLEmbedding.sentenceEmbedding(for: .italian) else { exit(2) }
let data = FileHandle.standardInput.readDataToEndOfFile()
let texts = try JSONDecoder().decode([String].self, from: data)
for text in texts {
    autoreleasepool {
        let v = embedding.vector(for: text) ?? Array(repeating: 0.0, count: embedding.dimension)
        let values = v.map(Float.init)
        values.withUnsafeBytes { bytes in
            FileHandle.standardOutput.write(Data(bytes))
        }
    }
}
