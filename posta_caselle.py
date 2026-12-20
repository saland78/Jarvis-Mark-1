"""Accesso IMAP in sola lettura alle caselle configurate sul Mac."""
import email
import getpass
import imaplib
import json
import os
import re
import ssl
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "posta_caselle.json"


def configurata():
    return CONFIG.is_file()


def leggi(giorni=7, massimo=12, messaggio=""):
    caselle = json.loads(CONFIG.read_text(encoding="utf-8"))
    domanda = messaggio.lower()
    richiesti = [c for c in caselle if c["indirizzo"].lower() in domanda]
    if not richiesti and ("andreadesign" in domanda or "siteground" in domanda):
        richiesti = [c for c in caselle if c["indirizzo"].endswith("@andreadesign.it")]
        if not richiesti:
            return "La casella di AndreaDesign non è collegata."
    if not richiesti and "gmail" in domanda:
        richiesti = [c for c in caselle if c["indirizzo"].endswith("@gmail.com")]
        if not richiesti:
            return "La casella Gmail non è collegata."
    risultati = []
    for casella in richiesti or caselle:
        indirizzo = casella["indirizzo"]
        try:
            with imaplib.IMAP4_SSL(casella["server"], 993, ssl_context=ssl.create_default_context(), timeout=20) as posta:
                posta.login(indirizzo, casella["password"])
                stato, _ = posta.select("INBOX", readonly=True)
                if stato != "OK":
                    raise RuntimeError("Cartella posta non disponibile")
                da = (datetime.now() - timedelta(days=giorni)).strftime("%d-%b-%Y")
                stato, dati = posta.uid("SEARCH", None, "SINCE", da)
                if stato != "OK":
                    raise RuntimeError("Ricerca non disponibile")
                righe = []
                for uid in reversed(dati[0].split()[-massimo:]):
                    stato, dati_msg = posta.uid("FETCH", uid, "(BODY.PEEK[]<0.30000>)")
                    if stato != "OK":
                        continue
                    grezzo = next((p[1] for p in dati_msg if isinstance(p, tuple)), b"")
                    messaggio = email.message_from_bytes(grezzo)
                    mittente = str(make_header(decode_header(messaggio.get("From", ""))))
                    oggetto = str(make_header(decode_header(messaggio.get("Subject", ""))))
                    anteprima = ""
                    for parte in messaggio.walk():
                        if parte.get_content_type() == "text/plain" and not parte.get_filename():
                            contenuto = parte.get_payload(decode=True) or b""
                            anteprima = contenuto.decode(parte.get_content_charset() or "utf-8", errors="replace")
                            break
                    righe.append(f"Da {mittente}, oggetto {oggetto}: {re.sub(r'\s+', ' ', anteprima)[:600]}")
                risultati.append(f"Casella {indirizzo}\n" + ("\n".join(righe) or "Nessuna email recente."))
        except (OSError, imaplib.IMAP4.error, RuntimeError):
            risultati.append(f"Casella {indirizzo}: accesso non riuscito, verificare la configurazione.")
    return "\n\n".join(risultati)


def configura():
    os.umask(0o077)
    precedenti = json.loads(CONFIG.read_text()) if CONFIG.exists() else []
    caselle = {c["indirizzo"]: c for c in precedenti}
    print("Collegamento della posta a Jarvis. Le password restano sul Mac.")
    for indirizzo, server in (("info@andreadesign.it", "ams19.siteground.eu"),
                               (os.environ.get("JARVIS_GMAIL_PERSONALE", "").strip(), "imap.gmail.com")):
        if not indirizzo: continue
        print("\nCasella", indirizzo)
        if indirizzo.endswith("@gmail.com"):
            print("Inserisci una password per le app Google, creata nel tuo account Google.")
        password = getpass.getpass("Password (nascosta, Invio per saltare): ")
        if not password:
            continue
        if indirizzo.endswith("@gmail.com"):
            password = password.replace(" ", "")
        try:
            with imaplib.IMAP4_SSL(server, 993, ssl_context=ssl.create_default_context(), timeout=20) as posta:
                posta.login(indirizzo, password)
                if posta.select("INBOX", readonly=True)[0] != "OK":
                    raise RuntimeError()
        except (OSError, imaplib.IMAP4.error, RuntimeError):
            print("Accesso non riuscito. Dati non salvati per questa casella.")
            continue
        caselle[indirizzo] = {"indirizzo": indirizzo, "server": server, "password": password}
        temporaneo = CONFIG.with_suffix(".nuovo")
        temporaneo.write_text(json.dumps(list(caselle.values())), encoding="utf-8")
        temporaneo.chmod(0o600)
        temporaneo.replace(CONFIG)
        print("Collegamento verificato e salvato.")


if __name__ == "__main__":
    configura()
