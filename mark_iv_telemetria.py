"""Campionamento locale e osservazione della sola cartella di Carta blu."""

import os
import threading
import time
from pathlib import Path

INTERVALLO = 10
DURATA_SOGLIA = 30
_SOGLIE = (
    ("cpu_pct", 90, lambda valore, limite: valore > limite,
     "Signore, la CPU supera il 90 per cento da almeno 30 secondi. Posso mostrarle lo stato della telemetria."),
    ("ram_disponibile_pct", 10, lambda valore, limite: valore < limite,
     "Signore, la memoria disponibile è sotto il 10 per cento da almeno 30 secondi. Posso mostrarle i processi che ne usano di più."),
    ("disco_libero_pct", 10, lambda valore, limite: valore < limite,
     "Signore, lo spazio libero è sotto il 10 per cento da almeno 30 secondi. Posso mostrarle la telemetria."),
)


class Soglie:
    def __init__(self):
        self.da = {}
        self.segnalate = set()

    def valuta(self, misure, adesso):
        avvisi = []
        for metrica, soglia, supera, messaggio in _SOGLIE:
            valore = misure[metrica]
            if not supera(valore, soglia):
                self.da.pop(metrica, None)
                self.segnalate.discard(metrica)
                continue
            durata = adesso - self.da.setdefault(metrica, adesso)
            if durata >= DURATA_SOGLIA and metrica not in self.segnalate:
                avvisi.append({
                    "tipo": "telemetria", "gravita": "alta", "testo": messaggio,
                    "metrica": metrica, "valore": round(valore, 1),
                    "soglia": soglia, "durata_s": int(durata),
                })
                self.segnalate.add(metrica)
        return avvisi


class Telemetria:
    def __init__(self, cartella, pubblica):
        self.cartella = cartella
        self.pubblica = pubblica
        self.soglie = Soglie()
        self._stop = threading.Event()
        self._misure = {}
        self._rete_precedente = None
        self._ultimo_file = 0.0
        self._osservatore = None
        self._thread = None

    def avvia(self):
        import psutil
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer

        telemetria = self

        class FileDiProva(FileSystemEventHandler):
            def on_any_event(self, evento):
                if not evento.is_directory and evento.event_type in ("created", "modified"):
                    telemetria._notifica_file(Path(os.fsdecode(evento.src_path)))

        self._osservatore = Observer()
        self._osservatore.schedule(FileDiProva(), str(self.cartella), recursive=False)
        self._osservatore.start()
        self._thread = threading.Thread(target=self._campiona, args=(psutil,), name="mark-iv-telemetria", daemon=True)
        self._thread.start()

    def ultime(self):
        return dict(self._misure)

    def processi_memoria(self):
        import psutil

        processi = [(p.info["name"], p.info["memory_info"].rss)
                    for p in psutil.process_iter(("name", "memory_info"))
                    if p.info["name"] and p.info["memory_info"] is not None]
        return sorted(processi, key=lambda voce: voce[1], reverse=True)[:5]

    def _notifica_file(self, file):
        if file != self.cartella / "report_carta_blu.py":
            return
        adesso = time.monotonic()
        if adesso - self._ultimo_file >= 2:
            self._ultimo_file = adesso
            self.pubblica({"tipo": "cartella", "gravita": "bassa", "testo": "Aggiornata la copia di prova di Carta blu."})

    def _velocita_rete(self, rete, adesso):
        precedente = self._rete_precedente
        self._rete_precedente = (adesso, rete) if rete is not None else None
        if precedente is None or rete is None:
            return None, None
        istante, contatori = precedente
        intervallo = adesso - istante
        return (
            max(0, round((rete.bytes_recv - contatori.bytes_recv) / intervallo)),
            max(0, round((rete.bytes_sent - contatori.bytes_sent) / intervallo)),
        )

    def _campiona(self, psutil):
        psutil.cpu_percent(interval=None)
        attesa = 0.2
        while not self._stop.wait(attesa):
            attesa = INTERVALLO
            try:
                adesso = time.monotonic()
                memoria = psutil.virtual_memory()
                disco = psutil.disk_usage(self.cartella)
                ingresso, uscita = self._velocita_rete(psutil.net_io_counters(), adesso)
                misure = {
                    "cpu_pct": psutil.cpu_percent(interval=None),
                    "ram_disponibile_pct": 100 * memoria.available / memoria.total,
                    "disco_libero_pct": 100 * disco.free / disco.total,
                    "rete_in_byte_s": ingresso,
                    "rete_out_byte_s": uscita,
                }
                self._misure = misure
                for evento in self.soglie.valuta(misure, adesso):
                    self.pubblica(evento)
            except (OSError, psutil.Error) as errore:
                print("Campione Mark IV:", type(errore).__name__, flush=True)

    def chiudi(self):
        self._stop.set()
        if self._osservatore and self._osservatore.is_alive():
            self._osservatore.stop()
            self._osservatore.join()
        if self._thread:
            self._thread.join()
