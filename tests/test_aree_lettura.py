"""Cartelle in lettura: alias, stati distinti, nessuna uscita dalle radici."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import aree_lettura


class AreeLettura(unittest.TestCase):
    def setUp(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        self.base = Path(cartella.name).resolve()
        self.documenti = self.base / "Documenti"
        self.vault = self.documenti / "Banca dati"
        (self.vault / "projects" / "clienti" / "Monica").mkdir(parents=True)
        (self.documenti / "Jarvis").mkdir()
        (self.documenti / "Jarvis" / ".env").write_text("CHIAVE=segreta")
        (self.documenti / "password-cliente.txt").write_text("x")
        (self.documenti / "Vuota").mkdir()
        (self.base / "Fuori").mkdir()
        (self.documenti / "scorciatoia").symlink_to(self.base / "Fuori")
        self.env = {
            "JARVIS_AREA_LETTURA": str(self.documenti),
            "JARVIS_VAULT_LETTURA": str(self.vault),
            "JARVIS_ALIAS_LETTURA": f"Jarvis={self.documenti / 'Jarvis'};Progetti={self.vault / 'projects'};"
                                    f"Fascicoli={self.vault / 'projects' / 'clienti'};Vuota={self.documenti / 'Vuota'};"
                                    f"Fuori={self.base / 'Fuori'};Sparita={self.documenti / 'Sparita'}",
        }

    def stato(self, nome):
        return aree_lettura.stato(nome, self.env).codice

    def test_alias_e_stati_distinti(self):
        self.assertEqual("ok", self.stato("documenti"))
        self.assertEqual("ok", self.stato("second brain"))
        self.assertEqual("ok", self.stato("obsidian"))
        self.assertEqual("ok", self.stato("fascicoli"))
        self.assertEqual("vuota", self.stato("vuota"))
        self.assertEqual("non_autorizzata", self.stato("fuori"))
        self.assertEqual("inesistente", self.stato("sparita"))
        self.assertEqual("sconosciuta", self.stato("pippo"))
        with patch.dict(os.environ, {"HOME": str(self.base)}):
            (self.base / "Desktop").mkdir()
            self.assertEqual("non_autorizzata", self.stato("scrivania"))
            self.assertEqual("inesistente", self.stato("download"))

    def test_permesso_negato(self):
        (self.documenti / "Jarvis").chmod(0)
        self.addCleanup((self.documenti / "Jarvis").chmod, 0o755)
        if os.access(self.documenti / "Jarvis", os.R_OK):
            self.skipTest("L'utente corrente ignora i permessi del file system.")
        self.assertEqual("permesso_negato", self.stato("jarvis"))

    def test_elenco_senza_segreti_ne_collegamenti(self):
        testo, dati = aree_lettura.elenca("documenti", self.env)
        nomi = {e["nome"] for e in dati["elementi"]}
        self.assertIn("Banca dati", nomi)
        self.assertNotIn("password-cliente.txt", nomi)
        self.assertNotIn("scorciatoia", nomi)
        _, dati = aree_lettura.elenca("jarvis", self.env)
        self.assertEqual([], dati["elementi"])
        self.assertIn("Documenti", testo)

    def test_sottocartella_senza_uscire_dalla_radice(self):
        testo, dati = aree_lettura.elenca("documenti", self.env, "banca dati")
        self.assertEqual("Banca dati", dati["titolo"])
        for fuga in ("../Fuori", "scorciatoia", "/etc", "..", "Banca dati/../../Fuori"):
            with self.subTest(fuga=fuga):
                testo, dati = aree_lettura.elenca("documenti", self.env, fuga)
                self.assertNotIn("elementi", dati)

    def test_ultime_note_dal_vault(self):
        nota = self.vault / "projects" / "clienti" / "Monica" / "cliente-monica.md"
        nota.write_text("x")
        (self.vault / "node_modules").mkdir()
        (self.vault / "node_modules" / "readme.md").write_text("x")
        testo, dati = aree_lettura.ultime_note(self.env)
        self.assertEqual(["cliente-monica.md"], [n["nome"] for n in dati["elementi"]])
        self.assertIn("cliente-monica", testo)

    def test_vault_dentro_documenti_non_compare_due_volte(self):
        import fascicoli
        import lettura_progetti
        nota = self.vault / "projects" / "clienti" / "Monica" / "preventivo-monica.md"
        nota.write_text("x")
        radici = aree_lettura.radici(self.env)
        trovate = [p for _, _, p in lettura_progetti._piste(radici, cartella=False) if p.name == nota.name]
        self.assertEqual(1, len(trovate))
        self.assertNotIn("Banca dati", {str(p) for _, _, p in fascicoli._catalogo(radici)})

    def test_radici_legacy_da_una_sola_fonte(self):
        self.assertEqual((("Progetti clienti", str(self.documenti)), ("Second Brain", str(self.vault))),
                         aree_lettura.radici(self.env))
        self.assertEqual(("Second Brain", "/v"), aree_lettura.radici({"JARVIS_OBSIDIAN_VAULT": "/v"})[1])


if __name__ == "__main__":
    unittest.main()
