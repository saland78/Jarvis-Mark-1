"""Verifica di letture sicure e importi con documenti generati solo in un'area temporanea."""

import os
import tempfile
import unittest
from pathlib import Path

import formati_documento as formati
import lettura_documenti as lettore


class LetturaDocumenti(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.vault = self.base / "note"
        self.vault.mkdir()
        (self.vault / "cliente").mkdir()
        self.env = {"JARVIS_VAULT_LETTURA": str(self.vault)}
        self.file = self.vault / "cliente" / "preventivo.md"
        self.file.write_text("Progetto demo\nTotale: 1.230,45 €\n")

    def candidato(self, p=None):
        p = p or self.file
        s = p.stat()
        return dict(
            nome=p.name,
            relativo=str(p.relative_to(self.vault)),
            area="Second Brain",
            mtime=s.st_mtime,
            firma=[s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns],
        )

    def leggi(self, domanda="Dimmi solamente l'importo totale", remoto=False):
        return lettore.leggi(self.env, self.candidato(), domanda, remoto=remoto)

    def test_importo_fonte_e_integrita(self):
        prima = self.candidato()
        risposta, extra = self.leggi()
        self.assertEqual(risposta, "1.230,45 euro.")
        p = extra["dati_pannello"]
        self.assertIn("preventivo.md · riga 2", p["testo"])
        self.assertNotIn("Progetto demo", p["testo"])
        self.assertEqual(p["_consultazione"], ("documento", str(self.vault.resolve())))
        self.assertEqual(prima, self.candidato())

    def test_documento_e_anteprima(self):
        self.file.write_text("inizio " + "abc " * 1500)
        _, extra = self.leggi("Me lo riapri?")
        p = extra["dati_pannello"]
        self.assertTrue(p["estratto"])
        self.assertEqual(p["testo"], self.file.read_text()[:5500])
        self.assertEqual(p["percorso"], "cliente/preventivo.md")

    def test_importi_da_non_inferire(self):
        for testo in (
            "Rata: 300 euro\nSubtotale: 250 euro\nTotale imponibile: 780 euro",
            "Totale: 200 euro\nTotale: 320 euro",
            "Totale: 250 euro + IVA",
            "Totale: 25%",
            "Valuta: USD\nTotale: 75.00",
            "Totale: 7",
            "Totale: 2.500 euro\nStato: annullato",
        ):
            with self.subTest(testo=testo):
                self.file.write_text(testo)
                risposta, extra = self.leggi()
                self.assertNotIn("euro", risposta)
                self.assertNotIn(testo, str(extra))

    def test_firmato(self):
        self.file.write_text("Totale: 1.500 euro\nStato: inviato")
        self.assertNotIn("euro", self.leggi("Quanto era il totale firmato?")[0])
        self.file.write_text("Totale: 510 euro\nStato: inviato\n---\nTotale: 630 euro\nStato: firmato")
        self.assertEqual(self.leggi("Quanto era il totale firmato?")[0], "630 euro.")

    def test_whatsapp_non_trasmette_anteprima(self):
        for d in ("Quanto veniva in totale?", "Mi leggi quel file?"):
            risposta, extra = self.leggi(d, remoto=True)
            self.assertIn("preventivo.md", risposta)
            self.assertFalse(extra)
            self.assertNotIn("Progetto demo", risposta)
            self.assertNotIn("cliente/", risposta)
        self.assertIn("riga 2", self.leggi(remoto=True)[0])

    def test_documenti_reali_pdf_docx(self):
        for tipo in (".pdf", ".docx"):
            with self.subTest(tipo=tipo):
                self.file = self.file.with_suffix(tipo)
                self.file.write_bytes(formati.modifica(tipo, None, "Prezzo\nTotale: 521,60 euro"))
                self.assertEqual(self.leggi()[0], "521,60 euro.")

    def test_fuori_area_e_nomi_protetti(self):
        for nome in ("../preventivo.md", "/tmp/file.md", ".segreto.md", "password.md", "vendor/cliente.md"):
            candidato = dict(self.candidato(), relativo=nome, nome=Path(nome).name)
            self.assertFalse(lettore.leggi(self.env, candidato, "Leggi")[1])
        for env in ({}, {"JARVIS_AREA_LETTURA": str(self.vault)}):
            self.assertFalse(lettore.leggi(env, self.candidato(), "Leggi")[1])

    def test_link_e_sostituzione(self):
        prima = self.candidato()
        os.link(self.file, self.base / "altro.md")
        self.assertFalse(lettore.leggi(self.env, self.candidato(), "Leggi")[1])
        self.file.unlink()
        self.file.symlink_to(self.base / "altro.md")
        self.assertFalse(lettore.leggi(self.env, self.candidato(), "Leggi")[1])
        self.file.unlink()
        self.file.write_text("altro contenuto")
        os.utime(self.file, (prima["mtime"], prima["mtime"]))
        self.assertFalse(lettore.leggi(self.env, prima, "Leggi")[1])
        self.file.parent.rename(self.base / "archivio")
        self.file.parent.symlink_to(self.base / "archivio")
        self.assertFalse(lettore.leggi(self.env, self.candidato(), "Leggi")[1])

    def test_nessuna_anteprima_riservata(self):
        self.file.write_text("Titolo\npassword: DatoDiProva\nTotale: 320 euro")
        for remoto in (True, False):
            self.assertNotIn("DatoDiProva", str(self.leggi("Leggi", remoto)))
            self.assertNotIn("DatoDiProva", str(self.leggi(remoto=remoto)))

    def test_domande_spontanee_su_risultato_indice(self):
        import indice_documenti

        (minimo,) = indice_documenti.cerca(self.env, ["preventivo"])
        for domanda in ("quanto gli avevo chiesto", "quant'era", "quant’era?", "quanto le era costato"):
            self.assertEqual(lettore.leggi(self.env, minimo, domanda)[0], "1.230,45 euro.")

    def test_radice_divenuta_collegamento(self):
        candidato = self.candidato()
        destinazione = self.base / "nuova"
        self.vault.rename(destinazione)
        self.vault.symlink_to(destinazione)
        self.assertFalse(lettore.leggi(self.env, candidato, "Leggi")[1])
