"""Verifiche locali attraverso lo stesso gestore usato da POST /chat."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import azioni_file
import diagnostica
import esperienza_locale
import normalizzazione_voce
import ricerca_pubblica
import server


class Operativo(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.area = base / "Documenti"
        self.vault = self.area / "Banca dati"
        self.vault.mkdir(parents=True)
        self.db = base / "archivio.sqlite3"
        self.copie = base / "copie-file"
        self.enterContext(patch.dict(server.env, {
            "JARVIS_AREA_LETTURA": str(self.area), "JARVIS_AREA_LAVORO": str(self.area),
            "JARVIS_VAULT_LETTURA": str(self.vault), "JARVIS_SCRITTURA_VAULT": "0",
            "JARVIS_MARK_III_CRONOLOGIA": str(self.db),
        }))
        self.enterContext(patch.object(server, "MARK_V", Mock(rispondi=Mock(return_value=None))))
        self.enterContext(patch.object(server.ollama_locale, "rispondi_progetto", side_effect=AssertionError))

    def chat(self, testo, token=None):
        return server.risposta_pannello(testo, {"anteprima": token}, salva_consultazione=True)

    def salva(self, testo):
        risposta, esito = self.chat(testo)
        self.assertEqual(esito.get("pannello"), "file", risposta)
        token = esito["dati_pannello"]["id"]
        self.assertTrue(self.chat("sì, però aspetta", token)[1]["anteprima_in_attesa"])
        self.assertTrue(self.chat("Confermo la scrittura", token)[0].startswith("Ho "))
        self.assertIn("scaduta", self.chat("Confermo la scrittura", token)[0])

    def test_file_anche_con_progetto_attivo_e_dettato_intatto(self):
        self.chat("Lavora sul progetto Carta blu")
        self.salva("Crea una cartella Prove nei Documenti")
        self.salva("Crea il file Prove/Test.txt nei Documenti con testo sé con brain")
        self.salva("Aggiorna il file Prove/Test.txt nei Documenti con testo carta blue")
        self.assertEqual((self.area / "Prove/Test.txt").read_text(), "carta blue\n")
        self.assertEqual(next(self.copie.glob("*.txt")).read_text(), "sé con brain\n")
        self.assertNotIn("carta blue", esperienza_locale.elenco(self.db)[1]["dati_pannello"]["testo"])

    def test_formati_e_storico(self):
        for est in ("docx", "xlsx", "pptx", "pdf", "odt", "ods", "odp", "txt", "md", "csv"):
            with self.subTest(est=est):
                nome = "Piano." + est
                self.salva("Crea il file " + nome + " nei Documenti con testo Caffè")
                originale = (self.area / nome).read_bytes()
                if est == "pdf":
                    self.salva("Aggiungi al file Piano.pdf nei Documenti con testo Revisione")
                else:
                    self.salva("Modifica il file " + nome + " nei Documenti, sostituisci «Caffè» con «Revisione»")
                self.assertEqual(next(self.copie.glob("*." + est)).read_bytes(), originale)
                self.assertIn("Revisione", self.chat("Leggi " + nome + " nei Documenti")[1]["dati_pannello"]["testo"])
                self.assertIn("Revisione", self.chat("Riapri l'ultimo documento")[1]["dati_pannello"]["testo"])

    def test_protezione_percorsi(self):
        (self.area / "Alias").symlink_to(self.vault, target_is_directory=True)
        for nome in ("../Appunti.md", "Alias/nota.md", "Banca dati/nota.md", ".env", "password.txt", "foo.exe"):
            self.assertNotIn("dati_pannello", self.chat(f"Crea il file {nome} nei Documenti con testo prova")[1])
        self.assertEqual(list(self.vault.iterdir()), [])

    def test_documento_illeggibile_e_sostituzione_ambigua(self):
        (self.area / "Falso.pdf").write_bytes(b"errore")
        self.assertNotIn("pannello", self.chat("Leggi Falso.pdf nei Documenti")[1])
        (self.area / "Piano.md").write_text("oggi oggi")
        self.assertNotIn("pannello", self.chat("Modifica Piano.md nei Documenti, sostituisci «oggi» con «domani»")[1])
        self.assertEqual((self.area / "Piano.md").read_text(), "oggi oggi")

    def test_xlsx_non_esegue_formule_dettate(self):
        import openpyxl
        self.salva("Crea il file Piano.xlsx nei Documenti con testo =1+1")
        doc = openpyxl.load_workbook(io.BytesIO((self.area / "Piano.xlsx").read_bytes()))
        self.assertEqual(doc.active["A1"].data_type, "s")

    def test_domanda_non_autorizza_scrittura(self):
        r = self.chat("Crea il file Richiesta.txt nei Documenti con testo ciao")[1]["dati_pannello"]
        self.chat("Confermo la scrittura?", r["id"])
        self.assertFalse((self.area / "Richiesta.txt").exists())
        self.chat("Annulla la scrittura", r["id"])
        self.chat("Conferma codice 123456?")
        server.MARK_V.rispondi.assert_not_called()

    def test_rifiuta_conferma_scaduta(self):
        r = self.chat("Crea il file Test.txt nei Documenti con testo ciao")[1]["dati_pannello"]
        with patch.object(azioni_file.time, "monotonic", return_value=10**14):
            self.assertIn("scaduta", self.chat("Confermo la scrittura", r["id"])[0])
        self.assertFalse((self.area / "Test.txt").exists())

    def test_errori_persistenti_non_contengono_dati(self):
        for _ in range(2):
            risposta, _ = self.chat("Leggi Riservato.txt nei Documenti")
        self.assertIn("nome esatto", risposta)
        self.assertNotIn("Riservato", str(diagnostica.ultima()))
        self.assertIn("mancante (2)", str(esperienza_locale.elenco(self.db)))
        self.assertNotIn("Riservato", str(esperienza_locale.elenco(self.db)))

    def test_mac_e_vosk(self):
        self.assertEqual(normalizzazione_voce.normalizza("vuoi guardare nel mio secondo breve").normalizzato,
                         "vuoi guardare nel mio Second Brain")
        self.assertIn("Processi", self.chat("analizza il me")[1]["dati_pannello"]["testo"])

    def test_apertura_solo_app_del_catalogo(self):
        import operazioni_mac
        with patch.object(operazioni_mac.subprocess, "run", return_value=Mock(returncode=0)) as run, \
                patch.object(Path, "exists", return_value=True):
            self.assertIsNone(operazioni_mac._mac("apri calcolatrice e invia", {}))
            operazioni_mac._mac("apri la calcolatrice", {})
            self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "/System/Applications/Calculator.app"])

    def test_privato_escluso(self):
        for frase in ("Cerca sul web Carta blu", "Cerca sul web il progetto", "Cerca sul web Piano.pdf",
                      "Cerca sul web i clienti", "Cerca sul web /Users/mac/test"):
            with self.subTest(frase=frase):
                self.assertFalse(ricerca_pubblica.consentita(frase))
                with patch.object(server, "prova_ricerca") as cerca:
                    self.chat(frase)
                    cerca.assert_not_called()

    def test_dubbio_locale_usa_solo_domanda_e_riusa_fonte(self):
        domanda = "Come funziona la fotosintesi?"
        with patch.multiple(server, CERVELLO_CLOUD=False, OLLAMA_MODELLO="test"), \
                patch.object(server, "contesto", return_value=""), \
                patch.object(server.ollama_locale, "rispondi", return_value="Non lo so."), \
                patch.object(server, "prova_ricerca", return_value="Risposta [FONTE: https://example.org/]") as cerca:
            self.assertIn("[FONTE:", server.chiedi(domanda))
            self.assertIn("salvata", server.chiedi(domanda))
            cerca.assert_called_once_with(domanda)
            server.chiedi("Come funziona il mio progetto?")
            self.assertEqual(cerca.call_count, 1)

    def test_domanda_pubblica_senza_fonti_viene_ritentata(self):
        cerca = Mock(return_value="Fonti insufficienti")
        for _ in range(2):
            esperienza_locale.consulta(self.db, "Prova", cerca)
        self.assertEqual(cerca.call_count, 2)
