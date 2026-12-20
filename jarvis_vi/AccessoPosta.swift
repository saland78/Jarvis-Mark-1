import AppKit
import Security
let account = "info@andreadesign.it"
let query: [String:Any] = [kSecClass as String:kSecClassGenericPassword,kSecAttrService as String:"it.andreadesign.jarvis-mark.smtp.ams19.siteground.eu",kSecAttrAccount as String:account]
func scrivi(_ valore:Data) {
    guard isatty(STDOUT_FILENO)==0 else {exit(1)}
    FileHandle.standardOutput.write(valore)
}
if CommandLine.arguments.last == "--configura" {
    let app=NSApplication.shared
    app.setActivationPolicy(.accessory)
    let dialogo=NSAlert()
    dialogo.messageText="Jarvis Mark · Posta aziendale"
    dialogo.informativeText="Password di info@andreadesign.it per il server SMTP ams19.siteground.eu. Mark verifica la connessione cifrata e salva la password nel Portachiavi del Mac solo se corretta. Nessuna email sarà inviata."
    let campo=NSSecureTextField(frame:NSRect(x:0,y:0,width:330,height:26))
    dialogo.accessoryView=campo
    dialogo.addButton(withTitle:"Verifica e salva")
    dialogo.addButton(withTitle:"Annulla")
    dialogo.window.initialFirstResponder=campo
    app.activate(ignoringOtherApps:true)
    guard dialogo.runModal() == .alertFirstButtonReturn, !campo.stringValue.isEmpty else {exit(2)}
    let dato=Data(campo.stringValue.utf8)
    scrivi(dato.base64EncodedData()+Data([10]))
    guard readLine()=="OK" else {exit(3)}
    var nuovo=query
    nuovo[kSecValueData as String]=dato
    let esito=SecItemAdd(nuovo as CFDictionary,nil)
    if esito==errSecDuplicateItem {
        guard SecItemUpdate(query as CFDictionary,[kSecValueData as String:dato] as CFDictionary)==errSecSuccess else {exit(4)}
    } else if esito != errSecSuccess {exit(5)}
} else if CommandLine.arguments.last == "--smtp" {
    var cerca=query
    cerca[kSecReturnData as String]=true
    var dato:CFTypeRef?
    guard SecItemCopyMatching(cerca as CFDictionary,&dato)==errSecSuccess, let risultato=dato as? Data else {exit(6)}
    scrivi(risultato)
} else {exit(1)}
