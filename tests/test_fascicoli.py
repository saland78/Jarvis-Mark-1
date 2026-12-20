"""Regressioni dalla dettatura e controlli di isolamento dei fascicoli."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fascicoli
import server


class Fascicoli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.vault, self.lavoro = base / "vault", base / "lavoro"
        self.lavoro.mkdir()
        self.clienti = self.vault / "projects/clienti"
        self.cliente = self.clienti / "monica-verdi"
        self.scheda = self.cliente / "00-anagrafica/cliente-monica-verdi.md"
        self.scheda.parent.mkdir(parents=True)
        self.scheda.write_text("Testo locale di prova")
        (self.cliente / "01-progetto").mkdir()
        (self.cliente / "01-progetto/Brief.md").write_text("Indicazioni sul progetto")
        (self.cliente / ".env").write_text("riservato")
        (self.cliente / "credenziali.txt").write_text("riservato")
        (self.cliente / "collegamento").symlink_to(base)
        (self.clienti / "Elena Setti").mkdir()
        with_env = patch.dict(server.env, {"JARVIS_AREA_LETTURA": str(self.lavoro),
                                           "JARVIS_VAULT_LETTURA": str(self.vault)})
        with_env.start()
        self.addCleanup(with_env.stop)
        for nome in ("chiedi", "prova_ricerca", "prova_gemini", "prova_groq", "annuncia_ricerca"):
            stub = patch.object(server, nome, side_effect=AssertionError("Uso inatteso di " + nome))
            stub.start()
            self.addCleanup(stub.stop)

    def locale(self, frase, dati=None):
        risposta, esito = server.risposta_pannello(frase, dati or {})
        self.assertEqual("lettura", esito["pannello"])
        self.assertNotIn("riservato", str(esito))
        return risposta, esito

    def test_tre_trascrizioni_delle_1151_poi_documenti_e_scheda(self):
        # Dal 10/12/2026 un solo nome simile si apre subito e Jarvis dice quale (richiesta di Andrea).
        for frase in ("analizza il mio secondo in e vai nella cartella di monica tavoli",
                      "monica verdi la cartella guarda la"):
            risposta, d = self.locale(frase)
            self.assertEqual("projects/clienti/monica-verdi", d["dati_pannello"]["percorso"])
            self.assertIn("Monica Verdi", risposta)
        _, d = self.locale("sì", d)
        self.assertEqual(2, len(d["dati_pannello"]["elementi"]))
        _, d = self.locale("leggi la scheda cliente", d)
        self.assertEqual(self.scheda.read_text(), d["dati_pannello"]["testo"])

    def test_ordine_libero_e_clienti_nuovi(self):
        (self.clienti / "Studio-àlfa").mkdir()
        for f, nome in (("Monica Verdi la cartella guarda la", "monica-verdi"),
                        ("vai nella cartella di elena setti", "Elena Setti"),
                        ("apri il fascicolo del cliente Studio Alfa", "Studio-àlfa"),
                        ("analizza il mio secondo brevi ne vai nella cartella di monica verdi", "monica-verdi"),
                        ("Cerca nel mio second brain la cartella Elena Setti", "Elena Setti")):
            with self.subTest(f=f):
                _, d = self.locale(f)
                self.assertEqual(nome, d["dati_pannello"]["titolo"])

    def test_file_al_plurale_e_scelta_vocale(self):
        for f in ("Mostrami i file di Monica Verdi", "Puoi vedere i documenti di Monica Verdi?"):
            _, d = self.locale(f)
            self.assertEqual(2, len(d["dati_pannello"]["elementi"]))
            _, r = self.locale("apri il secondo", d)
            self.assertEqual("Indicazioni sul progetto", r["dati_pannello"]["testo"])

    def test_scelta_ambigua_tra_aree_e_restrizione_al_vault(self):
        (self.lavoro / "Monica Verdi").mkdir()
        _, d = self.locale("Apri la cartella di Monica Verdi")
        self.assertEqual(2, len(d["dati_pannello"]["opzioni"]))
        _, d = self.locale("Second Brain", d)
        _, d = self.locale("apri la cartella", d)
        self.assertEqual("Second Brain", d["dati_pannello"]["area"])

    def test_altra_scheda_identificatore_falso_e_scadenza(self):
        _, d = self.locale("Apri la cartella di Monica Tavoli")
        for dati in ({}, {"lettura_id": ["../"]}, {"lettura_id": "inventato"}):
            _, r = self.locale("aprila", dati)
            self.assertEqual({}, r["dati_pannello"])
        with patch.object(fascicoli.time, "monotonic", return_value=fascicoli.time.monotonic() + 301):
            _, r = self.locale("aprila", d)
            self.assertEqual({}, r["dati_pannello"])

    def test_vosk_aprile_non_conferma_e_film_richiede_scelta(self):
        _, d = self.locale("puoi vedere i film di monica verdi")
        _, d = self.locale("aprile", d)
        self.assertIn("opzioni", d["dati_pannello"])
        _, d = self.locale("si apri la cartella", d)
        self.assertEqual(2, len(d["dati_pannello"]["elementi"]))

    def test_scelta_sostituita_con_link(self):
        # «i film di» chiede ancora conferma: tra proposta e conferma la cartella diventa un link.
        _, d = self.locale("puoi vedere i film di monica verdi")
        self.assertIn("opzioni", d["dati_pannello"])
        self.cliente.rename(self.vault / "altro")
        self.cliente.symlink_to(self.vault / "altro")
        _, d = self.locale("si apri la cartella", d)
        self.assertNotIn("elementi", d["dati_pannello"])

    def test_cambio_argomento_e_ricerca_web_esplicita(self):
        (self.clienti / "paola-verdi").mkdir()
        _, d = self.locale("apri la cartella di verdi")
        self.assertIn("opzioni", d["dati_pannello"])
        with patch.object(server, "chiedi", return_value="risposta") as normale:
            for frase in ("Che ore sono?", "cerca sul web Monica Verdi", "Chi è Alessandro Manzoni?"):
                _, esito = server.risposta_pannello(frase, d)
                self.assertNotIn("lettura_id", esito)
                normale.assert_called_with(frase)

    def test_scheda_su_richiesta_e_file_esatto(self):
        for frase in ("Leggi il file cliente-monica-verdi.md", "leggi la scheda di Monica Verdi"):
            _, d = self.locale(frase)
            self.assertEqual(self.scheda.read_text(), d["dati_pannello"]["testo"])
        _, d = self.locale("Second brain")
        _, d = self.locale("Monica Verdi", d)
        _, d = self.locale("mostrami il progetto", d)
        self.assertEqual("projects/clienti/monica-verdi/01-progetto", d["dati_pannello"]["percorso"])

    def test_assenza_o_negazione_non_apre_e_non_cerca_in_rete(self):
        for f in ("vai nella cartella di Mario Rossi", "non aprire la cartella di Monica Verdi",
                  "i documenti di Aldo Nessuno", "cerca i file di Mario Rossi"):
            _, d = self.locale(f)
            self.assertNotIn("elementi", d["dati_pannello"])

    def test_avvio_di_scrittura_non_intercettato_dalla_lettura(self):
        with patch.dict(server.env, {"JARVIS_AREA_LAVORO": str(self.lavoro)}):
            _, d = server.risposta_pannello("Crea il file Monica Verdi nel progetto con testo Prova", {})
            self.assertEqual("file", d["pannello"])
            self.assertFalse((self.lavoro / "Monica Verdi.txt").exists())

    def test_audio_con_nome_irriconoscibile_e_cognome_esatto(self):
        risposta, d = self.locale("maniche verdi la cartella guarda")
        self.assertEqual("projects/clienti/monica-verdi", d["dati_pannello"]["percorso"])
        self.assertIn("Monica Verdi", risposta)
        (self.clienti / "paola-verdi").mkdir()
        _, d = self.locale("guarda la cartella di Verdi")
        self.assertEqual(2, len(d["dati_pannello"]["opzioni"]))
        _, d = self.locale("sì", d)
        self.assertNotIn("percorso", d["dati_pannello"])
        _, d = self.locale("Paola Verdi", d)
        self.assertEqual("projects/clienti/paola-verdi", d["dati_pannello"]["percorso"])

    def test_domande_successive_per_clienti_diversi(self):
        for nome in ("Elena Setti", "monica-verdi"):
            _, d = self.locale("Apri la cartella di " + nome)
            for frase in ("si elenca mail", "sì elencameli", "fammi vedere i file della cartella",
                          "mi fai vedere tutti i suoi documenti", "e quanti ce ne sono?",
                          "Non mi hai mostrato i file della cartella di " + nome):
                with self.subTest(nome=nome, frase=frase):
                    risposta, d = self.locale(frase, d)
                    self.assertIn("file", risposta)
                    self.assertEqual(nome, d["dati_pannello"]["titolo"])

    def test_parentesi_senza_conferma_implicita_e_cambio_cliente(self):
        _, d = self.locale("apri la cartella di monica verdi")
        with patch.object(server, "chiedi", return_value="risposta") as normale:
            for frase in ("Che ore sono?", "sì", "Elenca le mail di oggi"):
                _, d = server.risposta_pannello(frase, d)
                normale.assert_called_with(frase)
                self.assertNotIn("pannello", d)
        _, d = self.locale("torniamo ai documenti della cartella", d)
        self.assertEqual("monica-verdi", d["dati_pannello"]["titolo"])
        _, d = self.locale("e ora apri la cartella di Elena Setti", d)
        _, d = self.locale("fammi vedere i suoi documenti", d)
        self.assertEqual("Elena Setti", d["dati_pannello"]["titolo"])
        _, d = self.locale("chiudi la cartella", d)
        self.assertNotIn("lettura_id", d)

    def test_lettore_generico_e_ritorno_dal_file(self):
        archivio = self.vault / "docs" / "Cartografie"
        archivio.mkdir(parents=True)
        (archivio / "Pianta.md").write_text("Piano")
        _, d = self.locale("apri la cartella Cartografie")
        _, d = self.locale("fammi vedere i file della cartella", d)
        self.assertEqual("docs/Cartografie", d["dati_pannello"]["percorso"])
        _, d = self.locale("apri il primo", d)
        self.assertEqual("Piano", d["dati_pannello"]["testo"])
        _, d = self.locale("mostrameli ancora", d)
        self.assertEqual("docs/Cartografie", d["dati_pannello"]["percorso"])

    def test_sottocartella_e_ritorno_al_fascicolo(self):
        _, d = self.locale("apri la cartella di monica verdi")
        _, d = self.locale("e adesso mostrami il progetto", d)
        _, d = self.locale("leggi la scheda cliente", d)
        self.assertEqual(self.scheda.read_text(), d["dati_pannello"]["testo"])
        _, d = self.locale("non aprire la cartella", d)
        self.assertNotIn("elementi", d["dati_pannello"])
        _, d = self.locale("non vedo i documenti", d)
        self.assertEqual("monica-verdi", d["dati_pannello"]["titolo"])

    def test_nuova_domanda_non_sostituisce_il_cliente_con_uno_presunto(self):
        _, d = self.locale("apri la cartella di monica verdi")
        _, r = self.locale("mostrami i file di un altro cliente", d)
        self.assertNotIn("elementi", r["dati_pannello"])
        _, r = self.locale("mostrami i file di Giorgio Rossi", d)
        self.assertNotIn("elementi", r["dati_pannello"])

    def test_nome_corretto_conserva_la_richiesta_originale(self):
        _, d = self.locale("Mostrami i documenti di monica tavoli")
        for _ in range(2):
            self.assertEqual(2, len(d["dati_pannello"]["elementi"]))
            self.assertEqual("File", d["dati_pannello"]["elementi"][0]["tipo"])
            _, d = self.locale("Monica Verdi", d)

    def test_scheda_e_preventivo_restano_riferiti_al_cliente_attivo(self):
        for cliente in (self.cliente, self.clienti / "Elena Setti"):
            (cliente / "preventivo.md").write_text(cliente.name)
        _, d = self.locale("Apri la cartella di Monica Verdi")
        _, d = self.locale("che cosa sai di lei?", d)
        self.assertEqual(self.scheda.read_text(), d["dati_pannello"]["testo"])
        _, d = self.locale("leggi il preventivo", d)
        self.assertEqual("monica-verdi", d["dati_pannello"]["testo"])
        _, d = self.locale("ora leggi il preventivo di Elena Setti", d)
        self.assertEqual("Elena Setti", d["dati_pannello"]["testo"])
        _, d = self.locale("Non ho capito puoi elencarmeli", d)
        self.assertEqual("Elena Setti", d["dati_pannello"]["titolo"])

    def test_domanda_generale_non_diventa_elenco_del_cliente(self):
        _, d = self.locale("Apri la cartella di Elena Setti")
        with patch.object(server, "chiedi", return_value="risposta") as normale:
            _, d = server.risposta_pannello("Quanti abitanti ha Modena?", d)
            normale.assert_called_once()
            self.assertNotIn("pannello", d)

    def test_file_trascritti_come_film_solo_nella_cartella_aperta(self):
        _, d = self.locale("Apri la cartella di Elena Setti")
        _, d = self.locale("fammi vedere i film della cartella", d)
        self.assertEqual("Elena Setti", d["dati_pannello"]["titolo"])
        self.assertIn("elementi", d["dati_pannello"])
        with patch.object(server, "chiedi", return_value="risposta") as normale:
            _, d = server.risposta_pannello("Quali sono i film di Fellini?", d)
            normale.assert_called_once()
            self.assertNotIn("pannello", d)
