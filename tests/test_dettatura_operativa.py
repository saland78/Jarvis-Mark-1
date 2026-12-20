"""Trascrizioni raccolte dalla scrivania e conferme legate alla singola anteprima."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import azioni_file
import diagnostica
import server


class DettaturaOperativa(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / "Documenti"
        (self.root / "preventivi").mkdir(parents=True)
        self.enterContext(patch.dict(server.env, {
            "JARVIS_AREA_LETTURA": str(self.root), "JARVIS_AREA_LAVORO": str(self.root),
            "JARVIS_VAULT_LETTURA": str(base / "vault"), "JARVIS_MARK_III_CRONOLOGIA": str(base / "memoria.db"),
        }))
        self.mark = Mock()
        self.mark.rispondi.return_value = None
        self.mark.promozione.in_attesa.return_value = False
        self.enterContext(patch.object(server, "MARK_V", self.mark))
        self.enterContext(patch.object(server, "chiedi", side_effect=AssertionError("Chat inattesa")))
        self.enterContext(patch.object(server.ollama_locale, "rispondi_progetto", side_effect=AssertionError))
        self.addCleanup(azioni_file._IN_ATTESA.clear)

    def chat(self, testo, token=None, **altro):
        return server.risposta_pannello(testo, dict(anteprima=token, **altro), salva_consultazione=True)

    def prepara(self, nome="Piano.txt"):
        return self.chat(f"Crea il file {nome} nei Documenti con testo Prova")[1]["dati_pannello"]["id"]

    def test_howard_e_confermo_in_un_solo_turno(self):
        from docx import Document
        for formato in ("howard", "word"):
            testo = f"crea il documento {formato} piano nella cartella preventivi contesto consegna prevista lunedì confermo"
            voce, esito = self.chat(testo, dettato=True, locale=True)
            dati = esito["dati_pannello"]
            self.assertIn("escluso", voce)
            self.assertEqual(dati["file"], "preventivi/piano.docx")
            self.assertEqual(dati["dopo"], "consegna prevista lunedì")
            self.assertFalse((self.root / dati["file"]).exists())
            self.chat("annulla" if formato == "howard" else "sì", dati["id"])
        self.assertEqual(Document(self.root / dati["file"]).paragraphs[0].text, "consegna prevista lunedì")

    def test_salva_nuovo_solo_locale_e_senza_dubbi(self):
        from docx import Document
        comando = "salva il documento word offerta nella cartella preventivi contesto consegna"
        file = self.root / "preventivi/offerta.docx"
        for frase, locale in ((comando, False), (comando.replace("word", "howard"), True),
                              (comando + " confermo", True), (comando + " non salvare", True)):
            _, esito = self.chat(frase, dettato=True, locale=locale)
            self.assertFalse(file.exists())
            self.chat("annulla", esito["dati_pannello"]["id"])
        _, anteprima = self.chat(comando, dettato=True, locale=True)
        self.assertFalse(file.exists())
        self.chat("annulla", anteprima["dati_pannello"]["id"])
        self.assertIn("salvato", self.chat(comando, dettato=True, locale=True, concorde=True)[0])
        self.assertIn("esiste", self.chat(comando + " cambiata", dettato=True, locale=True)[0])
        self.assertEqual(Document(file).paragraphs[0].text, "consegna")

    def test_meteo_e_clienti_con_progetto_aperto(self):
        self.chat("Lavora sul progetto Carta blu")
        with patch("meteo_pannello._risorsa", side_effect=OSError):
            voce, esito = self.chat("che tempo fa domani a Londra")
            self.assertEqual("meteo", esito["pannello"])
            self.assertIn("verificare", voce)
        self.assertIn("Non ho cercato", self.chat("trovami nuovi clienti a Modena")[0])
        self.assertIn("italiano", self.chat("mostrami i vocabolari")[0])

    def test_domande_reali_senza_inferenza(self):
        self.chat("Lavora sul progetto Carta blu")
        for testo, titolo, strumento in (
                ("analizza al me", "Stato del Mac", "gestione del Mac"),
                ("Analizza il mio Mac", "Stato del Mac", "gestione del Mac"),
                ("cos'hai imparato", "Esperienza locale", "memoria operativa"),
                ("Cos’hai imparato?", "Esperienza locale", "memoria operativa"),
                ("Cosa hai imparato oggi?", "Esperienza locale", "memoria operativa")):
            with self.subTest(testo=testo):
                _, dati = self.chat(testo)
                self.assertEqual(dati["dati_pannello"]["titolo"], titolo)
                traccia = diagnostica.ultima()
                self.assertEqual(traccia["strumento"], strumento)
                self.assertIsNone(traccia["fallback"])
                self.assertNotIn("inferenza", traccia["tempi_ms"])

    def test_word_dettato_con_o_senza_barra(self):
        for frase in ("crea il film preventivi piano punto doxa nei documenti contesto",
                      "crea il preventivi piano punto docs nei documenti contesto",
                      "crea il file preventivi barra piano punto docx nei documenti con testo",
                      "crea il documento word piano nella cartella preventivi contesto"):
            with self.subTest(frase=frase):
                contenuto = "consegna prevista lunedì, contesto carta blue e punto doxa"
                _, esito = self.chat(frase + " " + contenuto)
                d = esito["dati_pannello"]
                self.assertEqual(d["file"], "preventivi/piano.docx")
                self.assertEqual(d["dopo"], contenuto)
                self.assertFalse((self.root / d["file"]).exists())
                self.chat("no grazie", d["id"])

    def test_nome_esplicito_con_spazi_e_dettato_intatti(self):
        _, esito = self.chat("Crea il file preventivi piano.docx nei Documenti con testo film contesto")
        self.assertEqual(esito["dati_pannello"]["file"], "preventivi piano.docx")
        self.assertEqual(esito["dati_pannello"]["dopo"], "film contesto")

    def test_piu_cartelle_e_formato_incerto_non_scrivono(self):
        (self.root / "preventivi urgenti").mkdir()
        for nome in ("preventivi urgenti piano punto doxa", "piano punto strano", "preventivi barra .. barra nome punto docs"):
            _, esito = self.chat("crea il film " + nome + " nei documenti contesto prova")
            self.assertNotIn("dati_pannello", esito)

    def test_conferme_naturali_monouso(self):
        for i, frase in enumerate(("confermo", "sì", "va bene così", "ok, procedi", "sì, procedi pure",
                                   "fallo pure", "si procede", "puoi procedere", "salvalo", "vai avanti",
                                   "d’accordo", "confermo la scrittura", "ok", "approvo")):
            with self.subTest(frase=frase):
                nome = f"Prova {i}.txt"
                token = self.prepara(nome)
                self.assertIn("salvato", self.chat(frase, token)[0])
                self.assertEqual((self.root / nome).read_text(), "Prova\n")
                self.assertIn("scaduta", self.chat(frase, token)[0])

    def test_conferma_cartella_e_rifiuto(self):
        _, dati = self.chat("Crea una cartella Nuova nei Documenti")
        self.chat("confermo", dati["dati_pannello"]["id"])
        self.assertTrue((self.root / "Nuova").is_dir())
        for frase in ("non salvare", "annulla", "no", "lascia stare"):
            token = self.prepara()
            self.assertIn("annullato", self.chat(frase, token)[0])
            self.assertIn("scaduta", self.chat("ok", token)[0])
            self.assertFalse((self.root / "Piano.txt").exists())

    def test_conferma_ambigua_o_domanda_non_autorizza(self):
        token = self.prepara()
        for frase in ("sì?", "no, aspetta", "sì ma cambia il testo", "non confermo ancora", "forse", "procedi?"):
            self.assertTrue(self.chat(frase, token)[1]["anteprima_in_attesa"])
        for campo in ("promozione_id", "proposta_progetto_id", "lettura_id"):
            self.assertTrue(self.chat("confermo", token, **{campo: "altro"})[1]["anteprima_in_attesa"])
        self.assertFalse((self.root / "Piano.txt").exists())
        self.mark.rispondi.assert_not_called()

    def test_cambio_argomento_o_anteprima_invalida_token(self):
        primo = self.prepara()
        _, esito = self.chat("cos'hai imparato", primo)
        self.assertTrue(esito["anteprima_chiusa"])
        self.assertIn("scaduta", self.chat("sì", primo)[0])
        secondo = self.prepara()
        _, nuovo = self.chat("Crea il file Altro.txt nei Documenti con testo Prova", secondo)
        self.assertIn("scaduta", self.chat("ok", secondo)[0])
        self.chat("sì", nuovo["dati_pannello"]["id"])
        self.assertTrue((self.root / "Altro.txt").exists())
        self.assertFalse((self.root / "Piano.txt").exists())

    def test_senza_anteprima_la_promozione_richiede_ancora_codice(self):
        self.mark.promozione.in_attesa.return_value = True
        self.assertIn("codice", self.chat("confermo", promozione_id="abc")[0])
        self.mark.rispondi.assert_not_called()
