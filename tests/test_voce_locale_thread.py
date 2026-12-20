import threading
import unittest
from unittest.mock import patch

import numpy as np

import voce_locale


class KokoroFinto:
    """Registra in quale thread gira ogni sintesi."""

    def __init__(self, errore=None):
        self.thread = []
        self.errore = errore

    def create(self, testo, voice, speed, lang):
        # L'oggetto, non get_ident(): l'identificativo di un thread finito viene
        # riusato dal successivo e farebbe sembrare uguali due thread diversi.
        self.thread.append(threading.current_thread())
        if self.errore:
            raise self.errore
        return np.full(10, 0.5, dtype=np.float32), 24000


def in_thread_nuovo(funzione, *argomenti):
    """Chiama la funzione come fa il server: ogni richiesta in un thread suo."""
    esito = {}

    def corpo():
        try:
            esito["valore"] = funzione(*argomenti)
        except Exception as errore:
            esito["errore"] = errore

    t = threading.Thread(target=corpo)
    t.start()
    t.join()
    return esito


class SintesiSempreNelloStessoThread(unittest.TestCase):
    def test_richieste_da_thread_diversi_sintetizzano_nello_stesso_thread(self):
        # phonemizer tiene il suo motore per thread: un thread nuovo a ogni
        # richiesta lo ricostruisce da zero e costa circa 1,5 s.
        finto = KokoroFinto()
        with patch.object(voce_locale, "_carica", return_value=(finto, None)):
            in_thread_nuovo(voce_locale.pcm_locale, "Prima richiesta.")
            in_thread_nuovo(voce_locale.pcm_locale, "Seconda richiesta.")
        self.assertEqual(2, len(finto.thread))
        self.assertIs(finto.thread[0], finto.thread[1])

    def test_chi_chiama_riceve_ancora_l_audio(self):
        finto = KokoroFinto()
        with patch.object(voce_locale, "_carica", return_value=(finto, None)):
            esito = in_thread_nuovo(voce_locale.pcm_locale, "Buongiorno.")
            pezzi = list(voce_locale.pezzi_locali("Uno. Due."))
        atteso = (np.full(10, 0.5) * 32767).astype(np.int16).tobytes()
        self.assertEqual(atteso, esito["valore"])
        self.assertEqual([atteso, atteso], pezzi)

    def test_un_errore_di_kokoro_arriva_a_chi_chiama(self):
        finto = KokoroFinto(errore=RuntimeError("modello guasto"))
        with patch.object(voce_locale, "_carica", return_value=(finto, None)):
            esito = in_thread_nuovo(voce_locale.pcm_locale, "Buongiorno.")
        self.assertIsInstance(esito.get("errore"), RuntimeError)

    def test_testo_vuoto_non_disturba_kokoro(self):
        finto = KokoroFinto()
        with patch.object(voce_locale, "_carica", return_value=(finto, None)):
            self.assertEqual(b"", voce_locale.pcm_locale("   "))
        self.assertEqual([], finto.thread)


if __name__ == "__main__":
    unittest.main()
