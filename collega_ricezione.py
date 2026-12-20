"""Attiva il ricevitore personale dopo aver verificato le credenziali con Meta."""
import re
import sys
import time
from configura_servizi import leggi, salva, segreto
from fornitori import richiesta

APP = "1551242561401132"
BASE = "https://graph.facebook.com/v27.0/"


def configura():
    cfg = leggi("whatsapp")
    if not cfg.get("mittente") or not cfg.get("numero") or cfg["numero"] != leggi("destinatario").get("numero"):
        sys.exit("Prima configurare il mittente e il destinatario autorizzato.")
    print("Jarvis Avvisi · NetBay · solo il suo WhatsApp personale")
    print("Le chiavi sono nascoste. Non incollarle nella chat. Per interrompere usi Control+C.")
    print("1. Da WhatsApp > Configurazione API, generi un token per il mittente di prova.")
    token = segreto("Nuovo token WhatsApp › ")
    if richiesta(BASE+"app?fields=id",token)["id"] != APP:
        sys.exit("Il token appartiene a un’altra applicazione.")
    if richiesta(BASE+cfg["mittente"]+"?fields=id",token)["id"] != cfg["mittente"]:
        sys.exit("Il token non permette di verificare il mittente.")
    salva("whatsapp", dict(cfg, chiave=token, verificato=time.time()))
    print("Invio verificato senza spedire messaggi.")
    waba = input("2. ID account WhatsApp Business di prova (non ID numero di telefono) › ").strip()
    if not re.fullmatch(r"[0-9]{6,24}",waba):
        sys.exit("ID non valido.")
    telefoni = richiesta(BASE+waba+"/phone_numbers?fields=id",token)["data"]
    if not any(t["id"] == cfg["mittente"] for t in telefoni):
        sys.exit("Account diverso dal mittente autorizzato.")
    print("3. Da Impostazioni app > Di base > Chiave segreta dell’app, scelga Mostra.")
    secret = segreto("Chiave segreta di Jarvis Avvisi › ")
    if not re.fullmatch(r"[0-9a-fA-F]{32}", secret):
        sys.exit("Chiave non riconosciuta.")
    richiesta(BASE+APP+"/subscriptions", APP+"|"+secret)
    print("Jarvis può collegare i soli eventi messages con firma Meta tramite un tunnel HTTPS temporaneo.")
    print("Il tunnel riceverà il testo e gli ID dei vocali. La scrivania e i file del Mac restano privati.")
    if input("Abilitare la ricezione su questo Mac? [s/N] ").strip().lower() != "s":
        return
    salva("ricezione",dict(app=APP,secret=secret,waba=waba))
    print("Credenziali verificate. Controlli lo stato della ricezione in Jarvis tra un minuto.")


if __name__ == "__main__":
    try:
        configura()
    except (KeyboardInterrupt, EOFError):
        print("Operazione interrotta.")
    except (OSError,ValueError,TypeError,KeyError) as e:
        sys.exit("Verifica non riuscita. Controlli i permessi di Meta. Codice " + str(getattr(e,"code","locale")))
