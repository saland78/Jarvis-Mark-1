"""Credenziali locali del profilo Jarvis. Nessun segreto nel progetto o negli argomenti."""
import getpass
from contextlib import contextmanager
import fcntl
import json
import os
import re
import sys
import tempfile
from pathlib import Path

RADICE = Path.home() / ".config" / "jarvis-mark-v"


@contextmanager
def modifica_whatsapp():
    """Serializza gli aggiornamenti di credenziale e finestra anche fra processi."""
    RADICE.mkdir(parents=True, mode=0o700, exist_ok=True)
    if RADICE.is_symlink() or RADICE.stat().st_uid != os.getuid():
        raise PermissionError("Cartella non privata.")
    fd = os.open(RADICE / ".whatsapp.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def leggi(nome):
    p = RADICE / (nome + ".json")
    try:
        if p.is_symlink() or p.stat().st_mode & 0o077:
            return {}
        dati = json.loads(p.read_text(encoding="utf-8"))
        return dati if isinstance(dati, dict) else {}
    except (OSError, ValueError):
        return {}


def salva(nome, dati):
    RADICE.mkdir(parents=True, mode=0o700, exist_ok=True)
    if RADICE.is_symlink() or RADICE.stat().st_uid != os.getuid():
        raise PermissionError("Cartella non privata.")
    RADICE.chmod(0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=RADICE, delete=False, encoding="utf-8") as f:
        json.dump(dati, f)
    os.replace(f.name, RADICE / (nome + ".json"))


def segreto(prompt):
    valore = getpass.getpass(prompt).strip()
    if not re.fullmatch(r"[!-~]{12,1024}", valore):
        raise SystemExit("Nessuna nuova chiave salvata.")
    return valore


def main():
    if not sys.stdin.isatty():
        raise SystemExit("Apri il programma in Terminale.")
    print("J.A.R.V.I.S.  •  Configurazione personale sul Mac")
    print("I caratteri della chiave restano invisibili. Incolla e premi Invio. Ctrl+C annulla.")
    nome = sys.argv[1] if len(sys.argv) > 1 else "fish"
    if nome == "fish":
        print("Fish Audio riceverà il testo delle risposte abilitate alla sintesi in rete.")
        chiave = segreto("Chiave API di Fish Audio › ")
        salva(nome, {**leggi(nome), "chiave": chiave})
        print("Chiave salvata in locale. Jarvis la verificherà alla prima sintesi.")
    elif nome == "voce":
        voce = input("Identificativo della voce Fish Audio › ").strip()
        if not re.fullmatch(r"[a-fA-F0-9]{32}", voce):
            raise SystemExit("Identificativo non valido.")
        salva("fish", {**leggi("fish"), "voce": voce})
        print("Voce aggiornata.")
    elif nome == "whatsapp":
        print("WhatsApp Business Cloud API. Abilita solo notifiche personali al tuo numero.")
        telefono = leggi("destinatario").get("numero", "")
        if telefono:
            print("Destinatario personale già impostato · +" + telefono[:2] + " … " + telefono[-4:])
        else:
            telefono = input("Tuo numero WhatsApp con prefisso internazionale › ").strip().lstrip("+")
        mittente = input("ID del numero mittente Meta › ").strip()
        if not re.fullmatch(r"[1-9][0-9]{7,14}", telefono) or not re.fullmatch(r"[0-9]{6,24}", mittente):
            raise SystemExit("Numero o ID non valido.")
        chiave = segreto("Token WhatsApp Cloud API › ")
        print("Solo risposte gratuite entro la finestra di servizio. Nessun modello a pagamento.")
        import canale_whatsapp
        import time
        cfg = dict(numero=telefono, mittente=mittente, chiave=chiave)
        if input("Hai appena scritto al mittente dal tuo WhatsApp personale? [s/N] ").strip().lower() == "s":
            cfg["ultimo_ingresso"] = time.time()
        print("Verranno inviati solo avvisi sintetici al numero che termina per " + telefono[-4:] + ".")
        if input("Confermi che è il tuo numero e vuoi abilitare gli avvisi? [s/N] ").strip().lower() != "s":
            return
        try:
            ok = canale_whatsapp.abilita(cfg)
        except (ValueError, OSError, KeyError):
            ok = False
        if ok:
            salva("destinatario", dict(numero=telefono))
        print("Mittente verificato. Canale attivo." if ok else "Mittente non verificato. Nessuna modifica.")
    elif nome == "finestra":
        import time
        cfg = leggi("whatsapp")
        if cfg.get("abilitato") and input("Hai appena scritto al mittente dal tuo WhatsApp personale? [s/N] ").lower() == "s":
            with modifica_whatsapp():
                corrente = leggi("whatsapp")
                if not corrente.get("abilitato") or corrente.get("numero")!=cfg["numero"]:
                    raise SystemExit("Profilo cambiato.")
                salva("whatsapp", dict(corrente, ultimo_ingresso=time.time()))
            print("Finestra aggiornata.")
    elif nome in ("motori", "groq", "tavily"):
        import fornitori
        print("Usa soltanto account gratuiti senza fatturazione. Invio a vuoto salta il servizio.")
        for servizio in (("groq", "tavily") if nome == "motori" else (nome,)):
            if servizio == "groq":
                print("Groq · https://console.groq.com/keys · riceve solo le domande ammesse in rete.")
            else:
                print("Tavily · https://app.tavily.com · piano gratuito senza consumo a pagamento.")
            while True:
                chiave = getpass.getpass("Chiave API " + servizio.title() + " › ").strip()
                if not chiave:
                    break
                try:
                    if re.fullmatch(r"[!-~]{12,1024}", chiave) and fornitori.verifica(servizio, chiave):
                        salva(servizio, {"chiave": chiave})
                        print(servizio.title(), "verificato e salvato. Disponibile senza riavvio.")
                        break
                except (OSError, ValueError, TypeError, KeyError):
                    pass
                print("Verifica fallita. Controlla chiave, connessione, modello o quota. Invio per saltare.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("Operazione interrotta.")
