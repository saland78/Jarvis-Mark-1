import re
import unittest
from pathlib import Path

import calendario_jarvis

SORGENTE_APP = Path(__file__).resolve().parent.parent / "calendario_mac" / "Calendario.swift"


class CartellaRisposteCalendario(unittest.TestCase):
    def test_il_server_legge_dove_l_app_del_calendario_scrive(self):
        # L'app compilata scrive in un percorso fisso: se il server guarda altrove, ogni domanda
        # sull'agenda finisce in "Non riesco a leggere il calendario", anche con il permesso dato.
        sorgente = SORGENTE_APP.read_text(encoding="utf-8")
        relativo = re.search(r'appendingPathComponent\("([^"]*calendario-risposte)"\)', sorgente).group(1)
        self.assertEqual(calendario_jarvis.RISPOSTE, Path.home() / relativo)

    def test_l_app_resta_quella_accanto_al_server(self):
        # Caso legittimo: l'app si apre dalla cartella del servizio, ovunque essa sia.
        self.assertEqual(calendario_jarvis.APP, calendario_jarvis.CARTELLA / "Jarvis Calendario.app")


if __name__ == "__main__":
    unittest.main()
