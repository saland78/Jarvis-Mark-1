import AppKit
import ImageIO
import PDFKit
import Vision

private let indice = CommandLine.arguments.contains("--indice")
private let latoMassimo = indice ? 1152 : 2200
private let pagineMassime = 8
private let caratteriMassimi = 32_000

private struct DocumentoNonLeggibile: Error {}

private func immagine(_ dati: Data) throws -> CGImage {
    let opzioni: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: latoMassimo
    ]
    guard let fonte = CGImageSourceCreateWithData(dati as CFData, nil),
          let foto = CGImageSourceCreateThumbnailAtIndex(fonte, 0, opzioni as CFDictionary) else {
        throw DocumentoNonLeggibile()
    }
    return foto
}

private func pagina(_ pagina: PDFPage) throws -> CGImage {
    let area = pagina.bounds(for: .cropBox)
    let lato = max(area.width, area.height)
    guard lato.isFinite, lato > 0, min(area.width, area.height) >= 1 else {
        throw DocumentoNonLeggibile()
    }
    let fattore = CGFloat(latoMassimo) / lato
    let dimensioni = NSSize(width: ceil(area.width * fattore), height: ceil(area.height * fattore))
    let miniatura = pagina.thumbnail(of: dimensioni, for: .cropBox)
    guard let immagine = miniatura.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        throw DocumentoNonLeggibile()
    }
    return immagine
}

private func riconosci(_ immagine: CGImage) throws -> String {
    let richiesta = VNRecognizeTextRequest()
    richiesta.recognitionLevel = indice ? .fast : .accurate
    let supportate = try richiesta.supportedRecognitionLanguages()
    richiesta.recognitionLanguages = ["it-IT", "en-US"].filter { supportate.contains($0) }
    richiesta.usesLanguageCorrection = true
    try VNImageRequestHandler(cgImage: immagine).perform([richiesta])
    return (richiesta.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
}

// Il risultato di ogni pagina conserva il suo indice, anche se Vision
// completa il lavoro in un ordine diverso.
private final class RisultatiPagine: @unchecked Sendable {
    private let blocco = NSLock()
    private var pagine: [Result<String, Error>?]

    init(_ numero: Int) {
        pagine = Array(repeating: nil, count: numero)
    }

    func registra(_ risultato: Result<String, Error>, indice: Int) {
        blocco.lock()
        defer { blocco.unlock() }
        pagine[indice] = risultato
    }

    func testoOrdinato() throws -> String {
        blocco.lock()
        defer { blocco.unlock() }
        return try pagine.map { pagina in
            guard let pagina else { throw DocumentoNonLeggibile() }
            let testo = try pagina.get()
            guard !testo.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                throw DocumentoNonLeggibile()
            }
            return testo + "\n"
        }.joined()
    }
}

private func leggiPDFIntegrale(_ pdf: PDFDocument) throws -> String {
    guard pdf.pageCount <= pagineMassime else { throw DocumentoNonLeggibile() }
    var testo = ""
    for inizio in stride(from: 0, to: pdf.pageCount, by: 2) {
        // PDFKit crea le miniature in ordine sul thread chiamante. I due
        // lavori Vision ricevono solo le immagini immutabili.
        let immagini = try (inizio..<min(inizio + 2, pdf.pageCount)).map { indice in
            guard let p = pdf.page(at: indice) else { throw DocumentoNonLeggibile() }
            return try autoreleasepool { try pagina(p) }
        }
        let risultati = RisultatiPagine(immagini.count)
        DispatchQueue.concurrentPerform(iterations: immagini.count) { indice in
            let risultato = Result { try autoreleasepool { try riconosci(immagini[indice]) } }
            risultati.registra(risultato, indice: indice)
        }
        testo += try risultati.testoOrdinato()
        guard testo.count <= caratteriMassimi else { throw DocumentoNonLeggibile() }
    }
    return testo
}

private func classifica(_ immagine: CGImage) throws -> String {
    let richiesta = VNClassifyImageRequest()
    try VNImageRequestHandler(cgImage: immagine).perform([richiesta])
    let etichette: [String: String] = [
        "person": "persona", "people": "persone", "human": "persona",
        "cat": "gatto", "dog": "cane", "animal": "animale", "bird": "uccello",
        "mountain": "montagna", "beach": "spiaggia", "landscape": "paesaggio",
        "tree": "albero", "flower": "fiore", "food": "cibo",
        "building": "edificio", "house": "casa", "car": "auto",
        "book": "libro", "document": "documento", "computer": "computer", "water":"acqua", "sky":"cielo", "sea":"mare", "ocean":"mare",
        "vehicle":"veicolo", "furniture":"mobili", "table":"tavolo", "chair":"sedia",
        "clothing":"abbigliamento", "dress":"vestito abito", "shoe":"scarpa", "bag":"borsa",
        "plant":"pianta", "garden":"giardino", "road":"strada", "street":"strada",
        "city":"citta", "bicycle":"bicicletta bici", "motorcycle":"moto", "boat":"barca",
        "sunset":"tramonto", "snow":"neve", "forest":"bosco", "lake":"lago", "cloud":"nuvole",
        "pizza":"pizza", "cake":"torta", "bread":"pane", "fruit":"frutta", "coffee":"caffe",
        "wine":"vino", "drink":"bevanda", "restaurant":"ristorante", "room":"stanza",
        "kitchen":"cucina", "office":"ufficio", "sign":"cartello", "poster":"locandina",
        "architecture":"architettura", "window":"finestra", "screen":"schermo", "text":"testo",
        "illustrations":"illustrazione disegno", "painting":"quadro", "art":"arte", "drawing":"disegno", "logo":"logo", "paper":"carta"
    ]
    if CommandLine.arguments.contains("--regioni") {
        return (richiesta.results ?? []).prefix(60).filter { $0.confidence >= 0.06 }
            .map { (etichette[$0.identifier.lowercased()] ?? $0.identifier) + ":" + String($0.confidence) }.joined(separator:"\n")
    }
    if indice {
        return (richiesta.results ?? []).prefix(18).filter { $0.confidence >= 0.48 }
            .map { etichette[$0.identifier.lowercased()] ?? $0.identifier }.joined(separator:" ")
    }
    for risultato in (richiesta.results ?? []).prefix(8) where risultato.confidence >= 0.70 {
        if let etichetta = etichette[risultato.identifier.lowercased()] {
            return etichetta
        }
    }
    return ""
}

private func leggiDati() throws -> Data {
    let ingresso = FileHandle.standardInput
    let limite = 8 * 1024 * 1024
    var dati = Data()
    while let blocco = try ingresso.read(upToCount: 65_536), !blocco.isEmpty {
        guard dati.count + blocco.count <= limite else { throw DocumentoNonLeggibile() }
        dati.append(blocco)
    }
    guard !dati.isEmpty else { throw DocumentoNonLeggibile() }
    return dati
}

private func ricevi(_ n: Int) throws -> Data {
    var dati = Data()
    while dati.count < n {
        guard let parte = try FileHandle.standardInput.read(upToCount: n-dati.count),
              !parte.isEmpty else { throw DocumentoNonLeggibile() }
        dati.append(parte)
    }
    return dati
}
if indice && CommandLine.arguments.contains("--serie") {
    while true {
        do {
            try autoreleasepool {
                let n = try ricevi(4).reduce(0) { ($0 << 8) | Int($1) }
                guard n > 0 && n <= 8388608 else { throw DocumentoNonLeggibile() }
                let foto = try immagine(ricevi(n))
                let categorie = try classifica(foto)
                let testo = CommandLine.arguments.contains("--solo-soggetti")
                    ? categorie : categorie + "\n" + (try riconosci(foto))
                let dati = Data(testo.prefix(caratteriMassimi).utf8)
                var lunghezza = UInt32(dati.count).bigEndian
                FileHandle.standardOutput.write(Data(bytes: &lunghezza, count: 4))
                FileHandle.standardOutput.write(dati)
            }
        } catch { exit(1) }
    }
}

do {
    guard let formato = CommandLine.arguments.dropFirst().first else {
        throw DocumentoNonLeggibile()
    }
    let dati = try leggiDati()
    var testo = ""
    let integrale = CommandLine.arguments.contains("--integrale")
    if formato == ".pdf" {
        guard let pdf = PDFDocument(data: dati), !pdf.isLocked, pdf.pageCount > 0 else {
            throw DocumentoNonLeggibile()
        }
        if integrale {
            testo = try leggiPDFIntegrale(pdf)
        } else {
            for indice in 0..<min(pdf.pageCount, pagineMassime) {
                guard let p = pdf.page(at: indice) else { continue }
                let righe = try autoreleasepool { try riconosci(pagina(p)) }
                testo += righe + "\n"
                if testo.count >= caratteriMassimi { break }
            }
        }
    } else {
        let foto = try immagine(dati)
        if indice {
            testo = ((try? classifica(foto)) ?? "") + "\n" + ((try? riconosci(foto)) ?? "")
        } else if CommandLine.arguments.contains("--visivo") {
            testo = try classifica(foto)
        } else {
            testo = try riconosci(foto)
        }
    }
    if integrale && testo.count > caratteriMassimi { throw DocumentoNonLeggibile() }
    print(String(testo.prefix(caratteriMassimi)))
} catch {
    exit(1)
}
