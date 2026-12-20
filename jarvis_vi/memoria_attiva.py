"""Memoria locale per spazio. Nessun testo libero, consenso, destinatario di invio o segreto."""
from dataclasses import dataclass, field, asdict
import json
import re
from . import regole

SCHEMA = """CREATE TABLE IF NOT EXISTS vi_memoria_attiva(
    spazio TEXT PRIMARY KEY, stato TEXT NOT NULL)"""
_NOME = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .’'&-]{1,63}")
_TIPI = {"editoriale","conoscenza","ricerca_clienti","testo","bozza","preventivo","offerta","documenti","meteo","agenda","idee",
         "ricerca","editoria","analisi_mercato","scelta_fascicolo","fattura","posta"}
_CAMPI = {"zona","quantita","cliente","prezzo","durata","servizio","settore","obiettivo","area","clientela",
           "decisione","verifica_nome","scelta_pacchetto","eta","pubblico","mercato","consegna"}


@dataclass
class WorkingMemoryState:
    argomento: str = ""
    entita: str = ""
    decisioni: dict = field(default_factory=dict)
    sospesi: list = field(default_factory=list)
    attesa: str = ""
    stile: dict = field(default_factory=dict)
    vincoli: dict = field(default_factory=dict)
    recenti: list = field(default_factory=list)
    revisioni_bozza: dict = field(default_factory=dict)
    turni: int = 0
    revisioni: int = 0

    @classmethod
    def leggi(cls, con, spazio):
        con.execute(SCHEMA)
        r = con.execute("SELECT stato FROM vi_memoria_attiva WHERE spazio=?", (spazio,)).fetchone()
        if not r:
            return cls()
        try:
            dati = json.loads(r[0])
            if not isinstance(dati,dict):
                return cls()
            base = cls()
            for k, v in vars(base).copy().items():
                if type(dati.get(k)) is type(v):
                    setattr(base, k, dati[k])
            return base
        except ValueError:
            return cls()

    def budget(self, nome):
        for modifica in reversed(self.recenti):
            if isinstance(modifica,dict) and modifica.get("cliente") == nome:
                return modifica.get("centesimi")
        return self.vincoli.get(nome)


class RollingSummary:
    """Ogni sei turni incorpora solo l'ultima decisione per chiave. Non altera vi_scambi."""
    intervallo = 6

    @classmethod
    def aggiorna(cls, con, evento):
        spazio = evento["spazio"]
        if not spazio:
            return
        con.execute(SCHEMA)
        if evento.get("_azzera_memoria"):
            con.execute("DELETE FROM vi_memoria_attiva WHERE spazio=?", (spazio,))
            return
        m = WorkingMemoryState.leggi(con, spazio)
        m.turni += 1
        m.stile = evento.get("_stile") or m.stile
        r = con.execute("""SELECT s.tema,substr(s.bozza,1,80) FROM vi_filo f JOIN vi_scambi s
                         ON s.spazio=f.spazio AND s.id=f.corrente WHERE f.spazio=?""",(spazio,)).fetchone()
        t = json.loads(r[0]) if r else {}
        m.argomento = t.get("tipo") if t.get("tipo") in _TIPI else ""
        m.attesa = t.get("attesa") if t.get("attesa") in _CAMPI else ""
        nome = t.get("cliente") or t.get("citta") or t.get("entita")
        if r and r[1]:
            saluto = re.match(r"(?i)(?:gentile|buongiorno|buonasera) ([^,\n.!?]{2,45}),", r[1])
            if saluto:
                nome = saluto[1]
        m.entita = nome if isinstance(nome,str) and _NOME.fullmatch(nome) else ""
        # I testi restano nell'archivio. I riferimenti non permettono di autorizzare azioni.
        m.sospesi = [s[0] for s in con.execute("""SELECT p.scambio FROM vi_sospesi p
                  JOIN vi_scambi s ON s.spazio=p.spazio AND s.id=p.scambio
                  WHERE p.spazio=? AND (s.bozza<>'' OR json_extract(s.tema,'$.attesa') IS NOT NULL)
                  ORDER BY p.ordine DESC LIMIT 8""",(spazio,))]
        m.decisioni = {"senza_allegato":True} if t.get("senza_allegato") is True else {}
        # Le correzioni puntano alla versione valida, senza duplicare il testo.
        if evento.get("bozza"):
            ultimo = con.execute("SELECT corrente FROM vi_filo WHERE spazio=?",(spazio,)).fetchone()
            if ultimo and ultimo[0]:
                m.revisioni_bozza.pop(str(evento.get("precedente")),None)
                m.revisioni_bozza[str(ultimo[0])] = dict(m.decisioni, entita=m.entita)
                while len(m.revisioni_bozza) > 16:
                    m.revisioni_bozza.pop(next(iter(m.revisioni_bozza)))
        variazione = {"argomento":m.argomento}
        if evento.get("_budget"):
            cliente, valore = evento["_budget"]
            if _NOME.fullmatch(cliente) and type(valore) is int and valore > 0:
                variazione.update(cliente=cliente,centesimi=valore)
                m.argomento = "budget"
                m.entita = cliente
                m.decisioni = {"limite_centesimi":valore}
                m.attesa = ""
                # Nemmeno una lettura del riepilogo precedente deve far rivivere il vecchio limite.
                m.vincoli.pop(cliente,None)
                m.recenti = [x for x in m.recenti if x.get("cliente") != cliente]
        m.recenti.append(variazione)
        if m.turni % cls.intervallo == 0:
            for x in m.recenti:
                if "cliente" in x:
                    m.vincoli[x["cliente"]] = x["centesimi"]
            m.recenti.clear()
            m.revisioni += 1
        con.execute("INSERT OR REPLACE INTO vi_memoria_attiva VALUES (?,?)",
                    (spazio,json.dumps(asdict(m),ensure_ascii=False,separators=(",",":"))))


def prepara(evento, spazio, comando, turno):
    """Sola preparazione. Il salvataggio avviene con il commit della risposta accettata."""
    if not spazio:
        return evento
    if evento is None:
        evento = dict(spazio=spazio,_solo_memoria=True)
    from .turni import AZZERA
    if comando in AZZERA and "selezione" in evento and evento["selezione"] is None:
        evento["_azzera_memoria"] = True
    if turno.get("_budget_locale"):
        evento["_budget"] = turno["_budget_locale"]
    op = regole.leggi()
    evento["_stile"] = {k: op[k] for k in ("Tono","Voce","Formato","Ascolto") if k in op}
    return evento
