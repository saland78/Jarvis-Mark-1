import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import indice_documenti as indice


class Ricerca(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.doc = self.base / "Documenti"
        self.vault = self.doc / "Note"
        self.vault.mkdir(parents=True)
        self.env = dict(JARVIS_AREA_LETTURA=str(self.doc), JARVIS_VAULT_LETTURA=str(self.vault))

    def scrivi(self, p, testo="testo", anno=2026):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(testo)
        data = datetime(anno, 4, 1, tzinfo=ZoneInfo("Europe/Rome")).timestamp()
        os.utime(p, (data, data))
        return p

    def test_incrocia_nome_cliente_cartella_e_anno_senza_duplicati(self):
        a = self.scrivi(self.vault / "projects/clienti/Luna/Preventivo-2023.docx")
        self.scrivi(self.doc / "Luna/Preventivo.docx", anno=2023)
        self.scrivi(self.doc / "Luna/Preventivo-2021.docx", anno=2023)
        self.scrivi(self.doc / "Altri/Preventivo-2023.docx")
        righe = indice.cerca(self.env, ["Luna", "preventivi", "2023"])
        self.assertEqual([r["nome"] for r in righe], [a.name, "Preventivo.docx"])
        self.assertEqual([r["area"] for r in righe], ["Second Brain", "Progetti clienti"])
        self.assertEqual(righe[0]["relativo"], "projects/clienti/Luna/Preventivo-2023.docx")
        self.assertEqual(righe[0]["punteggio"], 26)
        self.assertEqual(righe[1]["punti"]["modifica"], 1)
        self.assertEqual(righe[0]["firma"][1], a.stat().st_ino)
        self.assertFalse(righe.parziale)

    def test_nome_con_accenti_e_contenuto_testuale(self):
        self.scrivi(self.vault / "proposta.md", "Caffè Rosso, fatture per servizi digitali")
        self.scrivi(self.doc / "Caffe Rosso/Fattura.txt")
        self.scrivi(self.doc / "Caffetteria Rosso/Fattura.txt")
        self.scrivi(self.doc / "Rete/fattura.md", "Caffe Rosso\npassword: finta")
        risultati = indice.cerca(self.env, ["caffè rosso", "fattura"])
        self.assertEqual([r["nome"] for r in risultati], ["Fattura.txt", "proposta.md"])
        self.assertEqual(risultati[1]["punti"]["testo"], 9)
        self.assertNotIn("digitali", str(risultati))

    def test_scope_e_rimozione(self):
        x = self.scrivi(self.vault / "Progetto.md")
        self.scrivi(self.doc / "Progetto.pdf")
        self.assertEqual(len(indice.cerca(self.env, ["progetto"], area="Second Brain")), 1)
        self.assertEqual(len(indice.cerca(self.env, ["progetto"], area="Progetti clienti")), 1)
        self.assertFalse(indice.cerca(self.env, ["progetto"], area="altrove"))
        x.unlink()
        self.assertFalse(indice.cerca(self.env, ["progetto"], area="Second Brain"))

    def test_quarantena(self):
        riservato = self.scrivi(self.base / "fuori/accordo.txt")
        (self.doc / "accordo.md").symlink_to(riservato)
        (self.doc / "esterno").symlink_to(riservato.parent, target_is_directory=True)
        os.link(riservato, self.doc / "accordo.txt")
        for percorso in (
            ".git",
            "build",
            "credenziali",
            "api_key",
            "copie-file",
            "workspace/Jarvis",
            "node_modules",
            "privato",
            "a/b/c/d/e/f/g/h/i",
        ):
            self.scrivi(self.doc / percorso / "accordo.pdf")
        self.scrivi(self.doc / "accordo.py")
        self.assertEqual(indice.cerca(self.env, ["accordo"]), [])
        self.assertFalse(indice.cerca({"JARVIS_AREA_LETTURA": str(self.doc / "esterno")}, ["accordo"]))
        self.assertFalse(indice.ammesso(Path("../accordo.pdf")))

    def test_limite_recenza_e_scansione_incompleta(self):
        self.scrivi(self.doc / "Contratto-v1.pdf", anno=2024)
        self.scrivi(self.doc / "Contratto-v2.pdf", anno=2025)
        self.assertEqual(indice.cerca(self.env, ["contratti"], limite=1)[0]["nome"], "Contratto-v2.pdf")
        self.assertFalse(indice.cerca(self.env, []))
        self.assertFalse(indice.cerca(self.env, ["../contratto"]))
        with patch.object(indice, "_MAX_VOCI", 1):
            self.assertTrue(indice.cerca(self.env, ["contratto"]).parziale)

    def test_denominazioni_commerciali_composte(self):
        self.scrivi(self.vault / "blurose/preventivo.md")
        self.scrivi(self.doc / "Blu Rose/Preventivo.pdf")
        for termini in (["Blu", "Rose", "preventivo"], ["blurose", "preventivo"]):
            self.assertEqual(len(indice.cerca(self.env, termini)), 2)
