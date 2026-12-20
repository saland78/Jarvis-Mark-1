"""Decide se ascoltare, chiarire, proporre o lasciare il turno agli strumenti esistenti."""
import re
import lingua_jarvis
from . import apprendimento, assist, contesto, personalita, ragionamento

_STOP = re.compile(r"(?:per ora )?non (?:mandar(?:e|la|lo|li)|inviar(?:e|la|lo|li)|salvar(?:e|la|lo)|pubblicar(?:e|la|lo)|cancellar(?:e|la|lo)|procedere)(?: niente| nulla| ancora)?")
_IPOTESI = re.compile(r"^(?:come (?:faresti a|procederesti per)|se (?:ti dicessi|ti chiedessi) di|cosa succede se (?:ti chiedo di )?) "
                     r"(?:inviare|mandare|cancellare|eliminare|pubblicare|salvare|spostare|modificare|scrivere|inviassi|cancellassi)\b")

def valuta(env,db,spazio,testo,c,turno, *, solo_preferenze=False):
    vincoli = any(turno.get(k) for k in (*assist.BLOCCHI, "_solo_promemoria", "lettura_id")
                  if k!="direzione_id")
    esito = apprendimento.gestisci(db,spazio,lingua_jarvis.senza_saluto(testo),c,turno,vincoli)
    if esito:
        turno["_consulta"] = True
        return esito
    if solo_preferenze:
        from . import turni
        import direzione
        if turni.preferenza_libera(c) and not direzione._preferenza(c):
            turno["_consulta"] = True
            return ("Non ho salvato questa preferenza. Il lavoro resta aperto. "
                    "Sul Mac può scegliere risposte brevi, dettagliate o per punti."), {}
        return
    if vincoli:
        return
    if _STOP.fullmatch(c):
        turno["_consulta"] = True
        return "Signore, mi fermo. Nessuna operazione eseguita con questa richiesta.", {}
    if _IPOTESI.match(c):
        turno["_consulta"] = True
        return ("Signore, prima verificherei contenuto e destinazione, poi Le mostrerei l’anteprima. "
                "Servirebbe una conferma esplicita sul Mac prima di procedere. Non ho eseguito operazioni."), {}
    frase = personalita.ascolto(c)
    if frase:
        turno["_parentesi_personale"] = turno["_consulta"] = True
        return frase, {}
    ambiguo = contesto.chiarisci(db, spazio, c, turno)
    if ambiguo:
        turno["_consulta"] = True
        return ambiguo
    if c in ("come posso personalizzare le risposte","come impari le mie preferenze","come funziona il cervello"):
        turno["_consulta"] = True
        return ("Signore, per i percorsi locali può scegliere risposte brevi, dettagliate o per punti. "
                "Sul Mac dica «ricorda che preferisco risposte per punti», verifichi l’anteprima e confermi. "
                "Per controllare o revocare dica «mostrami le mie preferenze di risposta» o «revoca la preferenza di risposta»."), {}
    return ragionamento.percorso(env,db,spazio,testo,c,turno)
