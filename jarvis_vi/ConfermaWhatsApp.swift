import AppKit

struct Anteprima: Decodable {
    let numero: String
    let modo: String
    let testo: String
}

guard let a = try? JSONDecoder().decode(Anteprima.self, from: FileHandle.standardInput.readDataToEndOfFile()),
      a.numero.range(of: "^[1-9][0-9]{7,14}$", options: .regularExpression) != nil,
      ["vocale","testo"].contains(a.modo), !a.testo.isEmpty else { exit(2) }
if CommandLine.arguments.dropFirst().first == "--verifica" { exit(0) }

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let alert = NSAlert()
alert.messageText = "Jarvis Mark · WhatsApp"
alert.informativeText = "Destinatario  +" + a.numero + "\nFormato  " + a.modo + "\nConfermi questo singolo invio?"
let scroll = NSScrollView(frame: NSRect(x: 0, y: 0, width: 430, height: 205))
scroll.hasVerticalScroller = true
scroll.borderType = .bezelBorder
let view = NSTextView(frame: NSRect(origin: .zero, size: scroll.contentSize))
view.isEditable = false
view.isVerticallyResizable = true
view.isHorizontallyResizable = false
view.textContainer?.widthTracksTextView = true
view.textContainerInset = NSSize(width: 8, height: 8)
view.font = .systemFont(ofSize: 14)
view.string = a.testo
scroll.documentView = view
alert.accessoryView = scroll
let cancel = alert.addButton(withTitle: "Annulla")
let send = alert.addButton(withTitle: "Invia questo messaggio")
cancel.keyEquivalent = "\r"
send.keyEquivalent = ""
alert.window.sharingType = .none
app.activate(ignoringOtherApps: true)
if alert.runModal() == .alertSecondButtonReturn { print("CONFERMATO") }
