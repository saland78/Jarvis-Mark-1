"""Il corpus personale è locale. Nessun dato audio in Git."""

import json
import os
import unittest
from pathlib import Path

from banco_voce.misura import distanza, parole, punteggi
from banco_voce.riproduci import esegui


class Banco(unittest.TestCase):
    def test_wer_non_perdona_inserimenti(self):
        self.assertEqual(distanza(parole("Ciao, Jarvis!"), parole("Ciao Jarvis")), 0)
        self.assertEqual(distanza(parole("una mail"), parole("una male")), 1)
        self.assertEqual(distanza(["uno"], ["due", "tre"]), 2)

    def test_metrica(self):
        r = dict(
            testo="prepara una mail",
            trascritto="prepara una male",
            chiavi=["mail"],
            intento="bozza",
            capito="altro",
            ms=100,
            mib=2,
            router_ms=7,
        )
        self.assertEqual(punteggi([r])["wer"], 33.33)
        self.assertEqual(punteggi([r])["chiavi"], 0)
        self.assertEqual(punteggi([r])["casi_completi"], 0)
        self.assertEqual(punteggi([r])["risposta_ms"], 107)

    def test_invio_sempre_bloccato(self):
        self.assertEqual(esegui("Prepara una mail per un ristorante e inviala")["capito"], "blocco")

    def test_azione_in_copia(self):
        a = esegui("Prepara una mail per un ristorante")
        self.assertIn("tavoli", a["azione"])


def caso(r):
    def test(self):
        self.assertEqual(r["capito"], r["intento"])
        if r["intento"] == "bozza":
            self.assertIn("tavoli" if "ristorante" in r["testo"] else "soggiorno", r["azione"])

    return test


if os.getenv("JARVIS_RISULTATI_BANCO"):
    dati = json.loads(Path(os.environ["JARVIS_RISULTATI_BANCO"]).read_text())
    for i, r in enumerate(dati["righe"]):
        if r["testo"]:
            setattr(Banco, f"test_frase_{i:03}", caso(r))

    def soglia(self):
        s = dati["riepilogo"]
        self.assertGreaterEqual(s["chiavi"] / s["totale"], 0.9)

    Banco.test_soglia_parole = soglia
