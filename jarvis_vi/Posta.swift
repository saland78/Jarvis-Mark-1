// Ponte locale. La verifica di compilazione non apre Mail e non crea messaggi.
import AppKit
import Foundation
import CryptoKit

struct Lettera: Decodable {
    let da: String
    let a: String
    let oggetto: String
    let corpo: String
}

// Il programma è fisso. I valori passano come descrittori Apple Event, mai come codice.
let script = """
property bozza : missing value
on identico(primo, secondo)
    return (id of primo) is equal to (id of secondo)
end identico
on inoltra(mitt, dest, titolo, testo, verifica)
    if verifica is "chiudi" then
        try
            tell application id "com.apple.mail" to close (my bozza) saving no
        end try
        set my bozza to missing value
        return "annullata"
    end if
    set fase to "bloccata"
    set msg to missing value
    try
        if mitt does not end with "@andreadesign.it" then return fase
        tell application id "com.apple.mail"
            set fase to "account"
            set trovati to 0
            repeat with casella in accounts
                if enabled of casella and (email addresses of casella contains mitt) then
                    set fase to "smtp"
                    set uscita to delivery account of casella
                    if uscita is missing value then return fase
                    if not (enabled of uscita) then return fase
                    set fase to "utente"
                    if (user name of uscita as text) is not mitt then return fase
                    set fase to "account"
                    set trovati to trovati + 1
                end if
            end repeat
            if trovati is not 1 then return fase
            set fase to "creazione"
            if verifica is "si" then
                set msg to make new outgoing message with properties {visible:false, sender:mitt, subject:titolo, content:testo}
                set my bozza to msg
                tell msg
                    make new to recipient at end of to recipients with properties {address:dest}
                end tell
                delay 0.5
                try
                    set message signature of msg to missing value
                end try
                delay 0.2
                set content of msg to testo
                delay 0.5
            else
                set msg to my bozza
                if msg is missing value then return fase
            end if
            set fase to "destinatario"
            considering case, diacriticals, punctuation, white space
            tell msg
                if (count of attachments of content) is not 0 then error number -128
                if (count of to recipients) is not 1 then error number -128
                if (count of cc recipients) + (count of bcc recipients) is not 0 then error number -128
                if (address of first to recipient) is not dest then error number -128
                set fase to "oggetto"
                if (subject as text) is not titolo then error number -128
                set fase to "mittente"
                set mittEffettivo to sender as text
                set fase to "testo"
            end tell
            set testoEffettivo to (content of msg) as text
            set fase to "mittente"
            if (extract address from mittEffettivo) is not mitt then error number -128
            set fase to "testo"
            if verifica is "si" then return "corpo|" & testoEffettivo
            if not (my identico(testoEffettivo, testo)) then error number -128
            end considering
            set fase to "incerto"
            if send msg then return "accettata"
        end tell
    on error number n
        if fase is "incerto" then return fase
        if fase is "testo" then set fase to "errore|" & (n as text)
        if n is -1743 or n is -1744 then set fase to "permesso"
        if msg is not missing value then
            try
                tell application id "com.apple.mail" to close msg saving no
            end try
        end if
    end try
    return fase
end inoltra


"""

func fase(_ valore: String) {
    // Solo fase tecnica, nessun indirizzo o contenuto.
    let f = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".jarvis/esito-ponte-mail.txt")
    try? valore.write(to: f, atomically: true, encoding: .utf8)
}

func svolgi() -> String {
    var errore: NSDictionary?
    guard let programma = NSAppleScript(source: script), programma.compileAndReturnError(&errore) else {
        return "bloccata"
    }
    if CommandLine.arguments.contains("--verifica") { return "compilato" }
    let input = FileHandle.standardInput.readDataToEndOfFile()
    guard let m = try? JSONDecoder().decode(Lettera.self, from: input),
          m.da.hasSuffix("@andreadesign.it"), !m.a.isEmpty, !m.oggetto.isEmpty, !m.corpo.isEmpty else {
        return "bloccata"
    }

    func esegui(_ modo: String, _ testo: String = "") -> String {
        let evento = NSAppleEventDescriptor(eventClass: 0x61736372, eventID: 0x70736272,
            targetDescriptor: nil, returnID: -1, transactionID: 0)
        evento.setParam(NSAppleEventDescriptor(string: "inoltra"), forKeyword: 0x736e616d)
        let lista = NSAppleEventDescriptor.list()
        for (indice, valore) in [m.da, m.a, m.oggetto, testo, modo].enumerated() {
            lista.insert(NSAppleEventDescriptor(string: valore), at: indice + 1)
        }
        evento.setParam(lista, forKeyword: 0x2d2d2d2d)
        let risposta = programma.executeAppleEvent(evento, error: &errore)
        return errore == nil ? (risposta.stringValue ?? "incerto") : "incerto"
    }
    fase("verifica")
    let controllo = esegui("si", m.corpo)
    if controllo.hasPrefix("errore|") {
        fase("lettura " + String(Int(controllo.dropFirst(7)) ?? 0))
        return "testo"
    }
    guard controllo.hasPrefix("corpo|") else { return controllo == "incerto" ? "account" : controllo }
    let effettivo = String(controllo.dropFirst(6))
    func normalizza(_ testo: String) -> String {
        var t = testo.replacingOccurrences(of: "\r\n", with: "\n").replacingOccurrences(of: "\r", with: "\n")
        while t.last == "\n" { t.removeLast() }
        return t
    }
    let originale = normalizza(m.corpo)
    let reale = normalizza(effettivo)
    let aggiunta = String(reale.dropFirst(originale.count))
    let esteso = !aggiunta.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    guard reale.hasPrefix(originale), aggiunta.count <= 2500,
          !esteso || aggiunta.first?.isWhitespace == true,
          !aggiunta.unicodeScalars.contains(where: {
              $0.properties.generalCategory == .format ||
              ($0.properties.generalCategory == .control && ![9,10,13].contains($0.value))
          }) else {
        fase(effettivo.isEmpty ? "vuoto" : (normalizza(effettivo).hasPrefix(normalizza(m.corpo)) ? "aggiunta" : "diverso"))
        _ = esegui("chiudi")
        return "testo"
    }
    fase("anteprima verificata")
    let testoConforme = reale.utf8.starts(with: originale.utf8) && !esteso
    func riscontroValido() -> Bool {
        guard CommandLine.arguments.count == 3, let fd = Int32(CommandLine.arguments[2]),
              fd >= 3, testoConforme else { return false }
        let ricevuto = FileHandle(fileDescriptor: fd, closeOnDealloc: true).readData(ofLength: 32)
        return ricevuto == Data(SHA256.hash(data: input))
    }
    if CommandLine.arguments.contains("--solo-controllo") {
        _ = esegui("chiudi")
        let ok = CommandLine.arguments.count == 2 ? testoConforme : riscontroValido()
        return ok ? "verificata" : "testo"
    }
    if CommandLine.arguments.contains("--riscontro-wa") {
        // Mai aggiungere una firma o modificare la risposta approvata a distanza.
        guard riscontroValido() else {
            _ = esegui("chiudi")
            return "testo"
        }
        let risultato = esegui("no", effettivo)
        if !["accettata","incerto"].contains(risultato) { _ = esegui("chiudi") }
        return risultato.hasPrefix("errore|") ? "testo" : risultato
    }
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let avviso = NSAlert()
    avviso.messageText = "Confermi l’invio di questa email?"
    avviso.informativeText = "Da \(m.da)\nA \(m.a)\nOggetto · \(m.oggetto)\n\nNessuna copia o allegato. Controlla il testo completo."
    if esteso {
        avviso.messageText = "Mail ha aggiunto testo in fondo. Confermi anche la parte evidenziata?"
    }
    let area = NSScrollView(frame: NSRect(x: 0, y: 0, width: 490, height: 215))
    area.hasVerticalScroller = true
    area.borderType = .bezelBorder
    let corpo = NSTextView(frame: NSRect(origin: .zero, size: area.contentSize))
    corpo.isEditable = false
    corpo.isRichText = false
    corpo.isVerticallyResizable = true
    corpo.textContainer?.widthTracksTextView = true
    corpo.font = NSFont.systemFont(ofSize: 14)
    corpo.string = reale
    if esteso {
        let start = (originale as NSString).length
        let range = NSRange(location: start, length: (reale as NSString).length - start)
        corpo.textStorage?.addAttribute(.backgroundColor, value: NSColor.systemOrange.withAlphaComponent(0.35), range: range)
        corpo.scrollRangeToVisible(range)
    }
    area.documentView = corpo
    avviso.accessoryView = area
    avviso.addButton(withTitle: "Annulla")
    avviso.addButton(withTitle: esteso ? "Invia anche con l’aggiunta" : "Invia questa email")
    app.activate(ignoringOtherApps: true)
    let inizio = Date()
    let timer = Timer(timeInterval: 120, repeats: false) { _ in NSApplication.shared.abortModal() }
    RunLoop.main.add(timer, forMode: .modalPanel)
    let scelta = avviso.runModal()
    timer.invalidate()
    guard scelta == .alertSecondButtonReturn, Date().timeIntervalSince(inizio) < 120 else {
        return esegui("chiudi")
    }
    let esito = esegui("no", effettivo)
    if esito.hasPrefix("errore|") {
        fase("rilettura " + String(Int(esito.dropFirst(7)) ?? 0))
        _ = esegui("chiudi")
        return "testo"
    }
    fase("conferma ricevuta")
    if !["accettata","incerto"].contains(esito) { _ = esegui("chiudi") }
    return esito
}
print(svolgi())
