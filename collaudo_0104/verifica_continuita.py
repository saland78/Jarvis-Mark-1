"""Verifica automatica aggiuntiva delle risposte a domande pendenti sui canali di Mark."""
import json
from pathlib import Path
import sys
import unittest

PERCORSI = (
    "test_continuita_commerciale",
    "test_sospesi_regole",
    "test_fase3_memoria",
    "test_ripresa_0104",
    "test_filo_whatsapp.Filo.test_domanda_aperta",
    "test_filo_whatsapp.Filo.test_chiarisce_preventivo_servizio",
    "test_filo_whatsapp.Filo.test_citazione_assente_o_altro_profilo",
    "test_cervello_confini.Confini.test_vocale_e_consenso",
    "test_cervello_confini.Confini.test_ripresa_due_ambiti",
)


class Verifica(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.superati = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.superati.append(test.id())


def verifica(dest):
    if not getattr(sys, "jarvis_collaudo_isolato", False):
        raise SystemExit("Usare la procedura di verifica isolata.")
    suite = unittest.defaultTestLoader.loadTestsFromNames(PERCORSI)
    r = unittest.TextTestRunner(resultclass=Verifica, verbosity=0).run(suite)
    n = len(set(r.superati))
    completo = r.wasSuccessful() and n == r.testsRun and n >= 76
    esito = dict(completo=completo, eseguiti=r.testsRun, distinti=n, superati=r.superati)
    (dest/"continuita.json").write_text(json.dumps(esito, indent=2))
    if not completo:
        raise SystemExit("Collaudo incompleto o fallito. Controllare i test prima del rilascio.")


if __name__ == "__main__":
    verifica(Path(sys.argv[1]))
