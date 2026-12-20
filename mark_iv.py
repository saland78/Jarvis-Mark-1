"""Coda e registro locale degli eventi del prototipo Mark IV."""

import json
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import archivio_locale
import esperienza_locale
import mark_iv_carta_blu as carta_blu
from mark_iv_telemetria import Telemetria

_SCHEMA = ("""
    CREATE TABLE IF NOT EXISTS eventi_mark_iv (
        id INTEGER PRIMARY KEY AUTOINCREMENT, istante REAL NOT NULL, evento TEXT NOT NULL
    )
""",)
_AVVIO = {"mark iv esegui il report di prova di carta blu", "esegui il report di prova di carta blu",
          "mark 4 esegui il report di prova di carta blu"}
_RISULTATO = {"mostrami la correzione di carta blu", "mostra il risultato di carta blu", "stato prova carta blu"}
_TELEMETRIA = {"mostra telemetria", "mostrami la telemetria", "stato mark iv", "stato mark 4"}
_PROCESSI = {"mostra i processi che usano più memoria", "mostrami i processi che usano più memoria"}
_ARRESTO = {"ferma la prova di carta blu", "annulla la prova di carta blu"}


class Kernel:
    def __init__(self, archivio, modello):
        self.archivio = archivio
        self.modello = modello
        self._dati = tempfile.TemporaryDirectory(prefix="jarvis-mark-iv-carta-blu-")
        self.cartella = Path(self._dati.name).resolve()
        self.telemetria = Telemetria(self.cartella, self.pubblica)
        self._blocco = threading.Lock()
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mark-iv-carta-blu")
        self._annulla = threading.Event()
        self._futuro = None
        self._esito = carta_blu.Esito("pronto", 0, "La prova di Carta blu è disponibile.")

    def avvia(self):
        self.telemetria.avvia()

    def pubblica(self, evento):
        try:
            with archivio_locale.connessione(self.archivio, _SCHEMA) as db:
                db.execute(
                    "INSERT INTO eventi_mark_iv (istante, evento) VALUES (?, ?)",
                    (time.time(), json.dumps(evento, ensure_ascii=False)),
                )
                db.execute("DELETE FROM eventi_mark_iv WHERE id <= last_insert_rowid() - 150")
        except archivio_locale.ERRORI as errore:
            print("Registro Mark IV:", type(errore).__name__, flush=True)

    def eventi(self, dopo):
        with archivio_locale.connessione(self.archivio, _SCHEMA) as db:
            righe = db.execute(
                "SELECT id, istante, evento FROM eventi_mark_iv WHERE id > ? ORDER BY id", (dopo,),
            ).fetchall()
        return [{"id": voce["id"], "istante": voce["istante"], **json.loads(voce["evento"])} for voce in righe]

    def stato(self):
        with self._blocco:
            return {"prova": asdict(self._esito), "telemetria": self.telemetria.ultime()}

    def _avanza(self, tentativo):
        with self._blocco:
            self._esito = carta_blu.Esito("in_corso", tentativo, "Prova di Carta blu in corso sulla copia temporanea.")

    def _soluzione(self, nuova=None):
        schema = ("CREATE TABLE IF NOT EXISTS soluzioni_sandbox (impronta TEXT PRIMARY KEY, espressione TEXT)",)
        try:
            with archivio_locale.connessione(self.archivio, schema) as db:
                if nuova is not None:
                    db.execute("INSERT OR REPLACE INTO soluzioni_sandbox VALUES (?, ?)", (carta_blu.impronta(), nuova))
                    return
                riga = db.execute("SELECT espressione FROM soluzioni_sandbox WHERE impronta=?",
                                  (carta_blu.impronta(),)).fetchone()
                return carta_blu._espressione_provabile(riga[0]) if riga else None
        except archivio_locale.ERRORI:
            return None

    def _lavoro(self):
        try:
            precedente = self._soluzione()
            opzioni = {"soluzione": precedente} if precedente else {}
            esito = carta_blu.prova(self.cartella, self.modello, self._annulla, self._avanza, **opzioni)
        except Exception as errore:
            esito = carta_blu.Esito("interrotto", self.stato()["prova"]["tentativi"],
                                   f"Errore del worker di prova. {type(errore).__name__}.")
        if esito.stato == "riuscito":
            espressione = carta_blu._espressione_provabile(esito.aggiornato.partition("    return ")[2])
            if espressione:
                self._soluzione(espressione)
                esperienza_locale.registra(self.archivio, "Report Carta blu",
                                           "riutilizzata" if precedente == espressione else "collaudata")
            testo = f"Prova di Carta blu riuscita al tentativo {esito.tentativi}. Può chiedermi di mostrare la correzione."
        else:
            testo = f"Prova di Carta blu terminata. Esito {esito.stato}, tentativi {esito.tentativi}."
        self.pubblica({"tipo": "lavoro", "gravita": "media", "testo": testo,
                       "esito": esito.stato, "tentativi": esito.tentativi})
        with self._blocco:
            self._esito = esito

    def _accoda(self):
        with self._blocco:
            if self._futuro and not self._futuro.done():
                return "La prova di Carta blu è già in corso.", {}
            self._annulla.clear()
            self._esito = carta_blu.Esito("in_coda", 0, "Prova di Carta blu in coda.")
            self._futuro = self._worker.submit(self._lavoro)
        return "Avvio il report di prova di Carta blu in background, Signore. Può continuare.", {}

    def _risultato(self):
        lavoro = self.stato()["prova"]
        if lavoro["stato"] == "riuscito":
            risposta = f"Il report di Carta blu ha superato le verifiche al tentativo {lavoro['tentativi']}."
        elif lavoro["stato"] in ("fallito", "interrotto"):
            risposta = f"La prova di Carta blu si è fermata dopo {lavoro['tentativi']} tentativi. I dettagli sono sul pannello."
        else:
            risposta = lavoro["dettaglio"]
        righe = [lavoro["dettaglio"]]
        if lavoro["modifica"]:
            righe.append(lavoro["modifica"])
        return _pannello("Report di prova · Carta blu", "\n\n".join(righe), risposta)

    def _telemetria(self):
        misure = self.telemetria.ultime()
        if not misure:
            return "Sto raccogliendo il primo campione di telemetria.", {}
        righe = [
            f"CPU · {misure['cpu_pct']:.1f}%",
            f"RAM disponibile · {misure['ram_disponibile_pct']:.1f}%",
            f"Spazio libero · {misure['disco_libero_pct']:.1f}%",
        ]
        if misure["rete_in_byte_s"] is not None:
            righe.append(f"Rete · {misure['rete_in_byte_s']} byte/s in ingresso, {misure['rete_out_byte_s']} in uscita")
        return _pannello("Telemetria Mark IV", "\n".join(righe), "Ho mostrato le ultime misure del Mac.")

    def rispondi(self, comando):
        if comando in _AVVIO:
            return self._accoda()
        if comando in _RISULTATO:
            return self._risultato()
        if comando in _TELEMETRIA:
            return self._telemetria()
        if comando in _PROCESSI:
            righe = "\n".join(f"{nome} · {byte / 1048576:.0f} MiB" for nome, byte in self.telemetria.processi_memoria())
            return _pannello("Processi per memoria", righe, "Ho mostrato i processi con più memoria residente.")
        if comando in _ARRESTO:
            with self._blocco:
                if self._futuro and not self._futuro.done():
                    self._annulla.set()
                    return "Ho chiesto di interrompere la prova di Carta blu.", {}
            return "La coda di Carta blu è vuota.", {}
        return None

    def chiudi(self):
        self._annulla.set()
        self.telemetria.chiudi()
        self._worker.shutdown(wait=True, cancel_futures=True)
        self._dati.cleanup()


def _pannello(titolo, testo, risposta):
    return risposta, {"pannello": "lettura", "dati_pannello": {"titolo": titolo, "testo": testo}}
