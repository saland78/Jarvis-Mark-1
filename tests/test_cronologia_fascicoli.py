import sqlite3
import stat
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import server


class CronologiaFascicoli(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.base = Path(area.name)
        self.progetti = self.base / "progetti"
        self.progetti.mkdir()
        self.vault = self.base / "vault"
        self.vault.mkdir()
        self.archivio = self.base / "privato" / "consultazioni.sqlite3"
        for contesto in (
            patch.dict(server.env, {
                "JARVIS_AREA_LETTURA": str(self.progetti), "JARVIS_VAULT_LETTURA": str(self.vault),
                "JARVIS_MARK_III_CRONOLOGIA": str(self.archivio),
            }),
            patch.object(server, "chiedi", side_effect=AssertionError("Uso inatteso del modello")),
        ):
            contesto.start()
            self.addCleanup(contesto.stop)

    def chat(self, frase, dati=None):
        return server.risposta_pannello(frase, dati or {}, salva_consultazione=True)

    def documento(self, nome="dossier-demo.md", testo="Contenuto sintetico riservato."):
        percorso = self.progetti / nome
        percorso.write_text(testo, encoding="utf-8")
        return percorso

    def test_solo_ultime_dieci_nomi_e_metadati_di_letture_riuscite(self):
        for i in range(12):
            file = self.documento(f"prova-{i:02}.md")
            _, esito = self.chat(f"leggi il documento {file.name}")
            self.assertNotIn("_consultazione", esito["dati_pannello"])
            self.assertIn("Contenuto sintetico", esito["dati_pannello"]["testo"])
        self.chat("leggi il documento inesistente.md")
        _, esito = self.chat("Jarvis, mostrami la cronologia")
        testo = esito["dati_pannello"]["testo"]
        self.assertEqual(len(testo.splitlines()), 10)
        self.assertIn("12. Documento · prova-11.md", testo.splitlines()[0])
        self.assertIn("3. Documento · prova-02.md", testo.splitlines()[-1])
        self.assertNotIn("Contenuto sintetico".encode(), self.archivio.read_bytes())
        self.assertNotIn(str(self.progetti).encode(), self.archivio.read_bytes())
        self.assertEqual(stat.S_IMODE(self.archivio.stat().st_mode), 0o600)
        with closing(sqlite3.connect(self.archivio)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM consultazioni").fetchone()[0], 10)

    def test_id_stabile_dopo_una_nuova_consultazione(self):
        primo = self.documento()
        self.chat(f"leggi il documento {primo.name}")
        self.chat("mostrami gli ultimi fascicoli consultati")
        secondo = self.documento("altro-demo.md", "Altro testo sintetico.")
        self.chat(f"leggi il documento {secondo.name}")
        risposta, esito = self.chat("Mark III, riapri la consultazione 1")
        self.assertIn("aperto", risposta)
        self.assertEqual(esito["dati_pannello"]["percorso"], primo.name)
        _, esito = self.chat("riapri l’ultimo documento")
        self.assertEqual(esito["dati_pannello"]["percorso"], primo.name)

    def test_ricerca_ambigua_non_salva_una_voce_prima_della_scelta(self):
        for nome in ("Adele Riva", "Carlo Riva"):
            (self.progetti / nome).mkdir()
        _, opzioni = self.chat("cerca il fascicolo Riva")
        self.assertEqual(len(opzioni["dati_pannello"]["opzioni"]), 2)
        risposta, _ = self.chat("mostrami la cronologia")
        self.assertIn("vuota", risposta)
        self.chat("apri il secondo", {"lettura_id": opzioni["lettura_id"]})
        _, esito = self.chat("mostrami la cronologia")
        self.assertIn("Cartella · Carlo Riva", esito["dati_pannello"]["testo"])

    def test_documento_sostituito_da_un_link_non_viene_riaperto(self):
        file = self.documento()
        self.chat(f"leggi il documento {file.name}")
        file.unlink()
        fuori = self.base / "fuori.md"
        fuori.write_text("Testo estraneo alle aree consentite.")
        file.symlink_to(fuori)
        risposta, esito = self.chat("riapri l'ultimo documento")
        self.assertIn("permessi attuali", risposta)
        self.assertFalse(esito["dati_pannello"])
        with closing(sqlite3.connect(self.archivio)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM consultazioni").fetchone()[0], 1)

    def test_cambio_della_radice_non_riapre_un_omonimo(self):
        file = self.documento()
        self.chat(f"leggi il documento {file.name}")
        altra_radice = self.base / "altra"
        altra_radice.mkdir()
        (altra_radice / file.name).write_text("Documento omonimo.")
        with patch.dict(server.env, {"JARVIS_AREA_LETTURA": str(altra_radice)}):
            risposta, esito = self.chat("riapri l'ultimo documento")
        self.assertIn("non è più abilitata", risposta)
        self.assertFalse(esito)


if __name__ == "__main__":
    unittest.main()
