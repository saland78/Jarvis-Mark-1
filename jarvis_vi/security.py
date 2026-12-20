"""Separazione tra origine della richiesta, consenso e risultato."""
def consegna(risultato):
    if risultato and isinstance(risultato[0],str) and risultato[0].strip():
        return risultato
    msg="Signore, non ho ricevuto un esito verificabile. Controlli lo stato prima di ripetere l’operazione."
    return msg,{"voce":msg}


def remoto(dati):
    return dict(dati, canale="whatsapp", locale=False)
