import AppKit
import EventKit
import Foundation

struct Appuntamento: Encodable {
    let titolo: String
    let inizio: TimeInterval
    let fine: TimeInterval
    let tuttoIlGiorno: Bool
    let principale: Bool
}

struct Esito: Encodable {
    let stato: String
    var eventi: [Appuntamento] = []
    var principale: Bool = false
    var calendari: Int = 0
}

@main
@MainActor
struct CalendarioJarvis {
    // Calendario CalDAV /events/ del profilo Google primario. /inbox/ contiene gli inviti.
    static let identificatore = "12A12D70-B9D7-43C3-86C7-D7703CB79969"
    static let cartella = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/AndreaDesign/Jarvis Base/calendario-risposte")

    static func main() async {
        let argomenti = Array(CommandLine.arguments.dropFirst())
        let archivio = EKEventStore()
        if argomenti.isEmpty {
            NSApplication.shared.setActivationPolicy(.accessory)
            NSApplication.shared.activate(ignoringOtherApps: true)
            if EKEventStore.authorizationStatus(for: .event) == .notDetermined {
                _ = try? await archivio.requestFullAccessToEvents()
                archivio.reset()
            }
            let esito = consulta(archivio)
            let avviso = NSAlert()
            avviso.messageText = esito.stato == "ok" ? "Calendario collegato a Jarvis" : "Calendario da collegare"
            avviso.informativeText = switch esito.stato {
            case "ok": "Ora puoi chiedere a Jarvis quali appuntamenti ha."
            case "account": "Il calendario di Andrea Salardi non è visibile in Calendario sul Mac."
            default: "Consenti l’accesso a Jarvis Calendario in Impostazioni di Sistema, Privacy e sicurezza, Calendari."
            }
            avviso.addButton(withTitle: "Chiudi")
            avviso.runModal()
            return
        }

        guard argomenti.count == 4, argomenti[0] == "--leggi",
              let id = UUID(uuidString: argomenti[1]),
              let inizio = TimeInterval(argomenti[2]), let fine = TimeInterval(argomenti[3]),
              inizio.isFinite, fine.isFinite, fine > inizio, fine - inizio <= 32 * 86400 else { return }
        let esito = consulta(archivio, da: Date(timeIntervalSince1970: inizio), a: Date(timeIntervalSince1970: fine))
        do {
            try FileManager.default.createDirectory(at: cartella, withIntermediateDirectories: true,
                                                   attributes: [.posixPermissions: 0o700])
            let uscita = cartella.appendingPathComponent(id.uuidString.lowercased() + ".json")
            try JSONEncoder().encode(esito).write(to: uscita, options: .atomic)
        } catch {
            exit(EXIT_FAILURE)
        }
    }

    static func consulta(_ archivio: EKEventStore, da: Date? = nil, a: Date? = nil) -> Esito {
        guard EKEventStore.authorizationStatus(for: .event) == .fullAccess else {
            return Esito(stato: "permesso")
        }
        let calendari = archivio.calendars(for: .event)
        guard !calendari.isEmpty else { return Esito(stato: "account") }
        let selezione = calendari.filter { $0.type != .birthday && $0.type != .subscription }
        guard !selezione.isEmpty else { return Esito(stato: "account", principale: false) }
        let principale = selezione.first {
            $0.source.sourceType == .calDAV &&
            $0.calendarIdentifier.caseInsensitiveCompare(identificatore) == .orderedSame
        }
        guard let da, let a else {
            return Esito(stato: principale == nil ? "account" : "ok", principale: principale != nil)
        }
        let ricerca = archivio.predicateForEvents(withStart: da, end: a, calendars: selezione)
        let eventi = archivio.events(matching: ricerca)
            .filter { $0.status != .canceled }
            .sorted { $0.startDate < $1.startDate }
            .map {
                Appuntamento(titolo: String(($0.title ?? "Appuntamento").prefix(180)),
                             inizio: $0.startDate.timeIntervalSince1970,
                             fine: $0.endDate.timeIntervalSince1970,
                             tuttoIlGiorno: $0.isAllDay,
                             principale: principale != nil && $0.calendar.calendarIdentifier == principale?.calendarIdentifier)
            }
        return Esito(stato: "ok", eventi: eventi, principale: principale != nil, calendari: selezione.count)
    }
}
