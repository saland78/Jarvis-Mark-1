"""Sorveglianza locale. Avvisi sintetici e promemoria riservati alla chat personale."""
import hashlib
import re
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timedelta

import archivio_note
import calendario_jarvis as calendario
import canale_whatsapp as wa
import resoconto
import memoria_progetti
import crm
import vi_revisione
import promemoria_wa
from archivio_locale import connessione, ERRORI
from configura_servizi import leggi

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS avvisi (chiave TEXT PRIMARY KEY, ora INTEGER, testo TEXT, esito TEXT)",
    "CREATE TABLE IF NOT EXISTS promemoria (id INTEGER PRIMARY KEY, ora INTEGER, testo TEXT, UNIQUE(ora,testo))",
    "CREATE TABLE IF NOT EXISTS preferenze (nome TEXT PRIMARY KEY, valore TEXT)",
)
_ROMA = calendario.ROMA
_METRICHE = {"cpu_pct": "Il processore è sovraccarico.", "ram_disponibile_pct": "La memoria disponibile è bassa.",
             "disco_libero_pct": "Resta poco spazio sul disco."}
_URGENTE = re.compile(r"\b(urgente|scade oggi|entro oggi|scadenza imminente|consegna oggi)\b", re.I)


def posta(ora):
    return [(r[0],r[2] or "Richiesta senza oggetto") for r in resoconto.posta(ora,1)[2]]


def desktop(testo):
    script = 'on run argv\n display notification (item 1 of argv) with title "Jarvis"\nend run'
    subprocess.run(["/usr/bin/osascript", "-e", script, testo], timeout=4, capture_output=True, check=True)


class Sentinella:
    def __init__(self, env, db, kernel, *, reale=False):
        self.env, self.db, self.kernel, self.reale = env, db, kernel, reale
        self.stop = threading.Event()
        self.thread = None
        self.thread_memo = None
        self.righe = ["Primo controllo in corso."]
        self.ultimo = 0
        self.stati = {}
        self.prossimo = 0
        self.ultimo_evento = time.time()
        self.pausa = self._pausa()

    def _pausa(self, nuova=None):
        with connessione(self.db, _SCHEMA) as db:
            if nuova is not None:
                db.execute("INSERT OR REPLACE INTO preferenze VALUES ('pausa',?)", (str(int(nuova)),))
            r = db.execute("SELECT valore FROM preferenze WHERE nome='pausa'").fetchone()
            return bool(r and r[0] == "1")

    def avvia(self):
        self.thread = threading.Thread(target=self._loop, name="sentinella", daemon=True)
        self.thread.start()
        if self.reale and self.env.get("JARVIS_RICEZIONE")=="1":
            self.thread_memo = threading.Thread(target=self._promemoria, name="promemoria-personali", daemon=True)
            self.thread_memo.start()

    def _promemoria(self):
        # I controlli di posta e calendario possono richiedere diversi secondi.
        while not self.stop.is_set():
            if not self.pausa:
                try:
                    promemoria_wa.notifica(self.db, int(time.time()), self.segnala)
                except ERRORI:
                    self.stati["Promemoria"]="archivio non disponibile"
            self.stop.wait(2)


    def chiudi(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=2)
        if self.thread_memo:
            self.thread_memo.join(timeout=3)

    def _loop(self):
        while not self.stop.is_set():
            try:
                if not self.pausa:
                    self.controlla(datetime.now(_ROMA))
            except Exception as errore:
                self.stati["Controllo"] = "incompleto · " + type(errore).__name__
            self.stop.wait(20)

    def segnala(self, chiave, testo, urgente=False, *, solo_locale=False, mail=()):
        if self.pausa or self.stop.is_set():
            return
        k = hashlib.sha256(chiave.encode()).hexdigest()
        with connessione(self.db, _SCHEMA) as db:
            if not db.execute("INSERT OR IGNORE INTO avvisi VALUES (?,?,?,?)",
                              (k, int(time.time()), testo, "da verificare")).rowcount:
                return
        self.kernel.pubblica(dict(tipo="sentinella", gravita="alta" if urgente else "media", testo=testo))
        esito = "locale"
        if self.reale and not self.pausa:
            try:
                desktop(testo)
            except (OSError, subprocess.SubprocessError):
                esito = "solo pannello"
            cfg = leggi("whatsapp")
            if not solo_locale and wa.pronto(cfg) and cfg["numero"] == leggi("destinatario").get("numero"):
                if mail:
                    from jarvis_vi import avvisi_chat
                    ricevuta={}
                    esito += " · " + wa.invia(testo, urgente, cfg, ricevuta=ricevuta)
                    avvisi_chat.registra(self.db,cfg,ricevuta.get("impronta"),mail)
                else:
                    esito += " · " + wa.invia(testo, urgente, cfg)
        with connessione(self.db, _SCHEMA) as db:
            db.execute("UPDATE avvisi SET esito=? WHERE chiave=?", (esito, k))

    def controlla(self, adesso):
        ora = int(adesso.timestamp())
        with connessione(self.db, _SCHEMA) as db:
            promemoria = db.execute("SELECT * FROM promemoria WHERE ora BETWEEN ? AND ?", (ora - 86400, ora)).fetchall()
            db.execute("DELETE FROM avvisi WHERE ora<?", (ora - 30*86400,))
            db.execute("DELETE FROM promemoria WHERE ora<?", (ora - 86400,))
        for r in promemoria:
            self.segnala(f"memo-{r['id']}-{r['ora']}", "È il momento del suo promemoria. I dettagli sono sul Mac.", True)
        for e in self.kernel.eventi(0):
            if e["istante"] <= self.ultimo_evento:
                continue
            self.ultimo_evento = e["istante"]
            if e.get("metrica") in _METRICHE and e.get("gravita") == "alta":
                self.segnala(f"{e['metrica']}-{ora//3600}", _METRICHE[e["metrica"]], True)
        if ora < self.prossimo:
            return
        self.prossimo = ora + 120
        self.stati = {}
        righe, sintesi = [], []
        giorno = adesso.date()
        try:
            archivio = archivio_note.note(self.env)
            attivita = list(archivio_note.scadenze(archivio, giorno))
            self.stati["Obsidian"] = f"{len(archivio)} note leggibili"
            righe.extend(attivita[:20])
            if attivita:
                sintesi.append(f"Attività in scadenza oggi negli appunti, {len(attivita)}.")
        except OSError:
            self.stati["Obsidian"] = "non accessibile"
        if crm.attivo(self.env):
            try:
                q = crm.quadro(self.env,reale=self.reale,esporta=True)
                if self.reale and not self.pausa:
                    try:
                        vi_revisione.automatica(self.db,q,adesso)
                    except crm.ERRORI:
                        self.stati["Revisione"] = "Registro non disponibile"
                breve, priorita = crm.sintesi(q)
                self.stati["CRM"] = breve+" Obsidian · "+q["vault"]
                righe.extend(priorita[:12])
                urgenti = sum(a["oggi"] for c in q["contatti"] for a in c["avvisi"])
                rischi = sum(bool(j["allarmi"]) for c in q["contatti"] for j in c["lavori"] if j["stato"]=="in corso")
                if 8 <= adesso.hour < 21 and (urgenti or rischi or q["carico"]["rischi"]):
                    self.segnala(f"crm-{giorno}-{urgenti}-{rischi}-{len(q['carico']['rischi'])}",
                                 "Signore, ci sono scadenze o commesse da verificare nel CRM sul Mac.", solo_locale=True)
            except crm.ERRORI:
                self.stati["CRM"] = "Registro non disponibile"
        avvisate=[]
        if self.reale:
            profilo = leggi("whatsapp")
            scadenza = profilo.get("scadenza",0)
            if scadenza and ora >= scadenza-7*86400 and 8 <= adesso.hour < 21:
                if ora < scadenza and profilo.get("utente_sistema"):
                    self.segnala(f"rinnovo-{scadenza}", "Signore, il rinnovo automatico di WhatsApp è in ritardo. Controlli il collegamento sul Mac.")
                elif ora < scadenza:
                    self.segnala(f"rinnovo-{scadenza}", "Signore, il collegamento dei messaggi scadrà entro sette giorni. Occorre rinnovare l’autorizzazione di Meta.")
                else:
                    self.segnala(f"scaduto-{scadenza}", "Signore, l’autorizzazione di Meta è scaduta. Gli avvisi restano sul Mac.")
            try:
                avvisate=resoconto.posta(ora,1)[2]
                importanti=[(r[0],r[2] or "Richiesta senza oggetto") for r in avvisate]
                self.stati["Posta"] = "indice locale di Mail · ultime 24 ore"
                righe.extend("Da verificare in Mail · " + oggetto[:120] for _, oggetto in importanti[:10])
                if importanti:
                    sintesi.append(f"Possibili richieste di clienti non lette, {len(importanti)}.")
                    if 8 <= adesso.hour < 21:
                        self.segnala(f"posta-{giorno}-{adesso.hour//3}",
                                     "Ci sono mail da controllare. Vuoi che te le legga qui?", mail=avvisate)
            except (OSError, sqlite3.Error):
                self.stati["Posta"] = "non accessibile"
            esito = calendario.consulta(*calendario.intervallo("oggi", adesso)) if calendario.APP.is_dir() else {}
            self.stati["Agenda"] = {"ok":"calendario locale", "account":"account non sincronizzato",
                                     "permesso":"permesso mancante"}.get(esito.get("stato"), "non disponibile")
            if esito.get("stato")=="ok" and esito.get("principale"):
                self.stati["Agenda"]="calendari locali · principale Google incluso"
            elif esito.get("stato")=="ok" and esito.get("principale") is False:
                self.stati["Agenda"]="calendari locali · principale non verificato"
            for evento in esito.get("eventi") or []:
                inizio = int(evento["inizio"])
                if inizio < ora or evento["tuttoIlGiorno"]:
                    continue
                righe.append(f"{datetime.fromtimestamp(inizio, _ROMA):%H:%M} · {evento['titolo'][:100]}")
                if inizio - ora <= 900:
                    self.segnala(f"agenda-{inizio}", "Ha un appuntamento nei prossimi quindici minuti.", True)
        progetto = memoria_progetti.MemoriaProgetti(self.db).attivo()
        if progetto and progetto["prossimo"]:
            righe.append("Prossimo passo · " + progetto["nome"] + " · " + progetto["prossimo"][:220])
        self.ultimo, self.righe = ora, righe
        if sintesi and 8 <= adesso.hour < 21 and not self.pausa:
            riepilogo = " ".join(sintesi) + (" Posso leggerti qui le mail segnalate." if avvisate else "")
            self.segnala(f"riepilogo-{giorno}", riepilogo, mail=avvisate)

    def gestisci(self, comando, messaggio):
        if comando in ("metti in pausa la sentinella", "sospendi sentinella", "attiva la sentinella", "riattiva la sentinella"):
            self.pausa = self._pausa(not comando.startswith(("attiva", "riattiva")))
            self.prossimo = 0
            return ("Sentinella sospesa." if self.pausa else "Sentinella attiva."), {}
        m = re.fullmatch(r"(?:jarvis[, ]+)?ricordami (?:tra|fra) (\d{1,4}|un|uno|due|cinque|dieci) "
                         r"(minut[oi]|or[ae]) (?:di )?(.{1,300})", messaggio, re.I)
        if m:
            cifra = m[1].lower()
            n = int(cifra) if cifra.isdigit() else {"un":1, "uno":1, "due":2, "cinque":5, "dieci":10}[cifra]
            if not n:
                return "Mi indichi un intervallo positivo.", {}
            quando = datetime.now(_ROMA) + timedelta(seconds=n*(60 if m[2].lower().startswith("m") else 3600))
            with connessione(self.db, _SCHEMA) as db:
                db.execute("INSERT OR IGNORE INTO promemoria(ora,testo) VALUES (?,?)", (int(quando.timestamp()),m[3]))
            return f"Promemoria registrato per le {quando:%H:%M} del {quando:%d/%m}." + (
                " Gli avvisi sono in pausa." if self.pausa else ""), {}
        if comando not in {"stato sentinella", "stato whatsapp", "mostrami gli avvisi", "cosa devo fare oggi",
                           "riepilogo della giornata", "mostrami i promemoria", "cosa c è da fare oggi", "briefing di oggi"}:
            return None
        stato = "in pausa" if self.pausa else "attiva"
        cfg = leggi("whatsapp") if self.reale else {}
        canale = wa.formato("breve", False, cfg, time.time())
        stato_wa = {"locale":"non collegato", "attesa":"finestra chiusa", "testo":"solo risposte gratuite"}[canale]
        if canale == "testo":
            fine = datetime.fromtimestamp(cfg["ultimo_ingresso"] + wa.FINESTRA, _ROMA)
            stato_wa += f" · finestra dichiarata fino al {fine:%d/%m alle %H:%M}, ora italiana"
        if cfg.get("prova"):
            stato_wa += " · rinnovo automatico" if cfg.get("utente_sistema") else " · autorizzazione temporanea"
        righe = ["Sentinella " + stato, "WhatsApp · " + stato_wa]
        verifica = wa.verifica_mittente(cfg) if comando == "stato whatsapp" else ""
        if verifica:
            righe.append(verifica)
        if self.ultimo:
            righe.append("Ultimo controllo " + datetime.fromtimestamp(self.ultimo, _ROMA).strftime("%d/%m %H:%M"))
        righe.extend(f"{k} · {v}" for k,v in self.stati.copy().items())
        righe += ["", *self.righe]
        with connessione(self.db, _SCHEMA) as db:
            for r in db.execute("SELECT * FROM promemoria ORDER BY ora LIMIT 25"):
                righe.append(datetime.fromtimestamp(r['ora'],_ROMA).strftime("%d/%m %H:%M") + " · " + r["testo"])
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='promemoria_wa'").fetchone():
                for r in db.execute("SELECT * FROM promemoria_wa WHERE esito!='annullato' ORDER BY ora DESC LIMIT 25"):
                    righe.append("WhatsApp · "+promemoria_wa.data(r["ora"])+" · "+r["titolo"]+" · "+r["esito"])
            for r in db.execute("SELECT * FROM avvisi ORDER BY ora DESC LIMIT 8"):
                righe.append(datetime.fromtimestamp(r["ora"],_ROMA).strftime("%d/%m %H:%M") + " · " + r["testo"] + " · " + r["esito"])
        sintesi = verifica or ("Il telefono non è collegato." if canale == "locale"
                              else "Controlli il canale di notifica nel pannello.")
        return "Sentinella " + stato + ". " + sintesi + " Il riepilogo è sul Mac.", {
            "pannello":"lettura", "dati_pannello":{"titolo":"Agenda e avvisi", "testo":"\n".join(righe)}}
