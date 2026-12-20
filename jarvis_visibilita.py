"""
Jarvis – quando mostrare le finestre dello schermo.

Lo usano l'HUD e le finestre dati: un thread controlla ogni mezzo secondo quale app è in primo piano
e che modo hai scelto col tasto FINESTRE (AUTO, SEMPRE, NASCOSTE).
  AUTO      le finestre ci sono quando la scrivania è libera (Finder) o quando clicchi su una di loro,
            oppure quando Jarvis ascolta o parla; si dissolvono quando lavori in un'altra app (Safari, Chrome...).
  SEMPRE    sempre visibili.      NASCOSTE   sempre nascoste.
Se il sistema (macOS o Windows) non permette di vedere l'app in primo piano, le finestre restano sempre visibili.
"""
import json
import threading
import time
import urllib.request

from jarvis_config import SERVER
from piattaforma import APP_SCRIVANIA, app_in_primo_piano   # Finder sul Mac, la scrivania (explorer) su Windows
SECONDI_DOPO_JARVIS = 8                 # dopo che Jarvis ha parlato, le finestre restano visibili ancora un po'


class Visibilita(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.mostra = True
        self.modo = "auto"
        self.voce = True
        self.app = None
        self.ultima_attivita = 0.0

    def run(self):
        while True:
            self.app = app_in_primo_piano()
            interazione = "riposo"
            try:
                with urllib.request.urlopen(SERVER + "/visibilita", timeout=2) as r:
                    d = json.loads(r.read())
                self.modo = d.get("modo", "auto")
                self.voce = d.get("voce", True)
                interazione = d.get("interazione", "riposo")
            except Exception:
                pass                    # server spento: tengo l'ultimo modo
            ora = time.time()
            if interazione != "riposo":
                self.ultima_attivita = ora
            if self.modo == "sempre":
                self.mostra = True
            elif self.modo == "nascoste":
                self.mostra = False
            else:
                self.mostra = (self.app is None or self.app in APP_SCRIVANIA
                               or ora - self.ultima_attivita < SECONDI_DOPO_JARVIS)
            time.sleep(0.5)
