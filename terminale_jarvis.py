"""Client per lo stesso orchestratore usato dalla pagina di Jarvis."""
import json
import sys
import urllib.request

from impostazioni import PORTA


def _turno(messaggio, porta=PORTA, lettura_id=None, direzione_id=None):
    base = f"http://127.0.0.1:{int(porta)}"
    richiesta = urllib.request.Request(base + "/chat", json.dumps({"message": messaggio, "lettura_id": lettura_id, "direzione_id":direzione_id}).encode(),
                                        {"Content-Type":"application/json", "Origin":base})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(richiesta, timeout=180) as r:
        return json.load(r)


def chiedi(messaggio, porta=PORTA):
    return _turno(messaggio, porta)["reply"]


if __name__ == "__main__":
    try:
        # Non passare argomenti o codici sulla riga di comando, resterebbero nella cronologia.
        base = f"http://127.0.0.1:{PORTA}"
        richiesta = urllib.request.Request(base+"/primo-avvio", b"{}", {"Origin":base,"Content-Type":"application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(richiesta, timeout=20) as r:
            avvio=json.load(r)
        if avvio.get("reply"):
            print("Jarvis ›",avvio["reply"])
        lettura_id = direzione_id = None
        while True:
            frase = input("Tu › ").strip()
            if frase.casefold() in {"esci", "fine"}:
                break
            if frase:
                esito = _turno(frase, lettura_id=lettura_id, direzione_id=direzione_id)
                lettura_id = esito.get("lettura_id")
                direzione_id = esito.get("direzione_id")
                print("Jarvis ›", esito["reply"])
                if esito.get("dominio") and esito.get("dati_pannello"):
                    print(esito["dati_pannello"]["testo"])
    except (KeyboardInterrupt, EOFError):
        print()
    except (OSError, KeyError, ValueError):
        sys.exit("Risposta non disponibile. Controlla la scrivania prima di ripetere il comando.")
