"""Contesti locali per profilo, progetto e attività. Nessun accesso ai modelli."""
from dataclasses import dataclass
import json
import re
import archivio_locale
import brief_mercato
import vi_dialoghi
# Proiezione in sola lettura. Non indicizza lo storico chiuso, i testi o i consensi.
VISTA = """CREATE VIEW IF NOT EXISTS vi_moduli AS
    SELECT s.spazio, s.id, json_extract(s.tema,'$.tipo') AS tipo,
           f.corrente IS NOT NULL AS attivo, p.ordine AS ordine
    FROM vi_scambi AS s
    LEFT JOIN vi_filo f ON f.spazio=s.spazio AND f.corrente=s.id
    LEFT JOIN vi_sospesi p ON p.spazio=s.spazio AND p.scambio=s.id
    WHERE (f.corrente IS NOT NULL OR p.scambio IS NOT NULL) AND json_valid(s.tema)"""

@dataclass(frozen=True)
class Modulo:
    nome: str
    tipi: tuple
    etichette: tuple

    def ultimo(self, db, spazio):
        qs=",".join("?" for _ in self.tipi)
        with archivio_locale.connessione(db, vi_dialoghi._SCHEMA+(VISTA,)) as con:
            return con.execute(f"""SELECT s.id,s.tema,m.attivo FROM vi_moduli m
                JOIN vi_scambi s ON s.spazio=m.spazio AND s.id=m.id
                WHERE m.spazio=? AND m.tipo IN ({qs})
                ORDER BY m.attivo DESC,m.ordine DESC LIMIT 1""",(spazio,*self.tipi)).fetchone()

MERCATO=Modulo("analisi di mercato",("analisi_mercato",),("analisi di mercato","analisi"))
PREVENTIVI=Modulo("preventivo",("offerta","preventivo"),("preventivo","offerta"))
DOCUMENTI=Modulo("fascicolo",("documenti",),("fascicolo","documenti"))
BOZZE=Modulo("bozza",("testo","bozza"),("bozza","mail"))
CLIENTI=Modulo("ricerca clienti",("ricerca_clienti",),("ricerca clienti","ricerca di clienti","ricerca di nuovi clienti"))
MODULI=(MERCATO,PREVENTIVI,DOCUMENTI,BOZZE,CLIENTI)
BLOCCHI=("anteprima","promozione_id","proposta_progetto_id","_solo_bozza","_solo_anteprima",
         "_in_risposta_a","_citazione_assente","direzione_id")

def riepilogo(db, spazio, richiesta, turno):
    """Riprende esclusivamente campi descrittivi. Nessun replay del comando."""
    m=re.fullmatch(r"(a che punto siamo|riprendiamo|continuiamo) (?:con )?(?:l |la |il |i )?(.+)",richiesta)
    if not m or any(turno.get(k) for k in BLOCCHI):
        return
    modulo=next((x for x in MODULI if m[2] in x.etichette),None)
    if not modulo or (m[1]!="a che punto siamo" and modulo!=MERCATO):
        return
    r=modulo.ultimo(db,spazio)
    turno["_consulta"]=True
    if not r:
        return f"Signore, nessuna attività aperta per «{modulo.nome}» in questa conversazione.",{}
    tema=json.loads(r["tema"])
    if modulo==CLIENTI:
        from . import ricerca_clienti
        i = ricerca_clienti.leggi(tema)
        return (ricerca_clienti.riepilogo(i) if i else "Quale ricerca clienti vuole riprendere?"), {}
    if modulo==MERCATO:
        attesa=tema.get("attesa")
        if attesa not in brief_mercato.DOMANDE:
            return "Signore, l’analisi è conclusa. Può chiedermi di rileggere il rapporto.",{}
        campi=tema.get("campi",{})
        dettagli=", ".join(f"{k} {campi[k]}" for k in brief_mercato.DOMANDE if campi.get(k))
        if m[1]!="a che punto siamo":
            turno["_selezione"]=r["id"]
        elif not r["attivo"]:
            return "Signore, l’analisi è sospesa. Per proseguire dica «riprendiamo l’analisi di mercato».",{}
        return "Signore, "+(dettagli+". " if dettagli else "")+brief_mercato.DOMANDE[attesa],{}
    stato="in corso" if r["attivo"] else "in sospeso"
    manca={"cliente":"il cliente","prezzo":"il prezzo","durata":"la durata",
           "scelta_pacchetto":"il pacchetto","verifica_nome":"il nome esatto"}.get(tema.get("attesa"))
    return f"Signore, {modulo.nome} {stato}."+(" Mi manca "+manca+"." if manca else ""),{}
