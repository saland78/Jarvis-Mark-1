"""La chat del 10/12/2026 con Jarvis: trovare cartelle e file per nome, mai per iniziali."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server

PREVENTIVO = """---
title: "Preventivo identità e sito Dott.ssa Monica Verdi"
summary: "Revisione 5 firmata l'11 settembre 2026: 3.000 euro in tre rate da mille."
status: firmato
---

# Preventivo identità e sito Dott.ssa Monica Verdi

Testo completo del preventivo.
"""


class NomeVero(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.vault, lavoro = base / "vault", base / "lavoro"
        lavoro.mkdir()
        self.clienti = self.vault / "projects/clienti"
        cliente = self.clienti / "monica-verdi"
        file = {
            "00-anagrafica/cliente-monica-verdi.md": "Scheda di Monica",
            "01-progetto/brief.md": "Brief",
            "02-preventivi-e-accordi/preventivo-monica-verdi.md": PREVENTIVO,
            "02-preventivi-e-accordi/accordo-riservatezza-monica-verdi.md": "Accordo",
            "02-preventivi-e-accordi/allegati/Preventivo 2 - Dott.ssa Monica Verdi.pdf": "%PDF",
            "02-preventivi-e-accordi/allegati/preventivo-2-monica-verdi-sorgente.html": "<p>vecchio</p>",
            "03-materiale-ricevuto/logo.png": "png",
            "03-materiale-ricevuto/foto.jpg": "jpg",
            "04-accessi-e-tecnica/note.md": "Note tecniche",
        }
        for nome, testo in file.items():
            (cliente / nome).parent.mkdir(parents=True, exist_ok=True)
            (cliente / nome).write_text(testo)
        (self.clienti / "Elena Setti").mkdir()
        for p in (patch.dict(server.env, {"JARVIS_AREA_LETTURA": str(lavoro), "JARVIS_VAULT_LETTURA": str(self.vault)}),
                  *(patch.object(server, nome, side_effect=AssertionError("Uso inatteso di " + nome))
                    for nome in ("chiedi", "prova_ricerca", "prova_gemini", "prova_groq", "annuncia_ricerca"))):
            p.start()
            self.addCleanup(p.stop)

    def chiedi(self, frase, dati=None):
        risposta, esito = server.risposta_pannello(frase, dati or {})
        self.assertNotIn("iniziali", risposta)
        return risposta, esito

    def test_nome_capito_male_apre_la_cartella_e_dice_il_nome_vero(self):
        risposta, esito = self.chiedi("allora ho bisogno che tu cerchi la cartella monica tavoli che e mi dici che cosa c'è dentro")
        self.assertEqual("projects/clienti/monica-verdi", esito["dati_pannello"].get("percorso"))
        self.assertIn("Monica Verdi", risposta)

    def test_elenco_completo_dice_le_sezioni_e_propone_il_preventivo(self):
        _, esito = self.chiedi("confermo la cartella monica verdi")
        risposta, esito = self.chiedi("sì fammi un elenco completo di tutti i file dentro quella cartella", esito)
        self.assertNotIn("Mi dica il numero", risposta)
        for parte in ("9 file", "4 tra preventivi e accordi", "2 nel materiale ricevuto", "preventivo"):
            self.assertIn(parte, risposta)
        self.assertLessEqual(len(risposta.split()), 90)
        risposta, esito = self.chiedi("sì", esito)
        self.assertEqual(PREVENTIVO, esito["dati_pannello"].get("testo"))

    def test_il_preventivo_di_monica_tavoli_apre_il_preventivo_e_lo_riassume(self):
        _, elenco = self.chiedi("confermo la cartella monica verdi")
        _, elenco = self.chiedi("sì fammi un elenco completo di tutti i file dentro quella cartella", elenco)
        for dati in ({}, elenco):
            with self.subTest(contesto=bool(dati)):
                risposta, esito = self.chiedi("fammi dimmi il preventivo che avevamo fatto monica tavoli", dati)
                self.assertEqual(PREVENTIVO, esito["dati_pannello"].get("testo"))
                self.assertIn("firmato", risposta)
                self.assertIn("3.000 euro in tre rate da mille", risposta)
                self.assertIn("altre 2 versioni", risposta)

    def test_un_preventivo_lungo_come_quello_vero_si_apre(self):
        # Il preventivo vero di Monica Verdi pesa 41 KB: la lettura non deve fermarsi ai 32 KB della scrittura.
        lungo = PREVENTIVO + ("Riga del preventivo con voci, importi e note. " * 1000)
        self.assertGreater(len(lungo.encode()), 41000)
        (self.clienti / "monica-verdi/02-preventivi-e-accordi/preventivo-monica-verdi.md").write_text(lungo)
        risposta, esito = self.chiedi("fammi dimmi il preventivo che avevamo fatto monica tavoli")
        self.assertEqual(lungo[:5500], esito["dati_pannello"].get("testo"))
        self.assertIn("3.000 euro in tre rate da mille", risposta)

    def test_due_clienti_con_lo_stesso_cognome_vengono_detti_per_nome(self):
        (self.clienti / "paola-verdi").mkdir()
        risposta, esito = self.chiedi("guarda la cartella di Verdi")
        self.assertNotIn("percorso", esito["dati_pannello"])
        self.assertIn("Monica Verdi", risposta)
        self.assertIn("Paola Verdi", risposta)



if __name__ == "__main__":
    unittest.main()
