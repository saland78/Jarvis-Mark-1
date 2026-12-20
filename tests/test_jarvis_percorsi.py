import base64
import io
import wave
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import archivio_nome
import server


class PercorsiJarvis(unittest.TestCase):
    def setUp(self):
        impostazioni = patch.multiple(server, CERVELLO_CLOUD=True, OLLAMA_MODELLO="", storia=[], ragionando=False,
                                     _INVIO_DA_CONFERMARE=None)
        impostazioni.start()
        self.addCleanup(impostazioni.stop)
        # Nessuna chiamata vera a Claude: questi test provano i percorsi, non il cervello.
        senza_claude = patch.dict(server.env, {"ANTHROPIC_API_KEY": ""})
        senza_claude.start()
        self.addCleanup(senza_claude.stop)

    def test_equivalenza_testuale_e_trascrizioni(self):
        for frase in (
            "Volt Second Brain e secondo cervello sono sinonimi.",
            "Vault Second Brain e secondo cervello sono la stessa cosa.",
            "Jarvis, secondo cervello e Second Brain hanno lo stesso significato.",
            "Vault Second Brain significa secondo cervello.",
            "volte second line secondo cervello sono sinonimi",
            "volte con brahimi secondo cervello sono sinonimi",
        ):
            with self.subTest(frase=frase), patch.object(server, "prova_gemini") as gemini:
                self.assertIn("stesso archivio di appunti", server.chiedi(frase))
                gemini.assert_not_called()

    def test_non_interpreta_ogni_volt_come_archivio(self):
        for frase in ("Il circuito funziona a 5 volt.", "Parlami delle volte con Brahimi."):
            with self.subTest(frase=frase):
                self.assertEqual(frase, archivio_nome.normalizza(frase))
                self.assertIsNone(archivio_nome.spiegazione(frase))

    def test_equivalenza_non_intercetta_negazioni_o_altri_comandi(self):
        for frase in (
            "Volt Second Brain e secondo cervello non sono sinonimi.",
            "Cerca negli appunti se Vault Second Brain e secondo cervello sono sinonimi.",
            "Volt Second Brain e secondo cervello sono sinonimi. Cerca però la nota sulla consegna.",
        ):
            with self.subTest(frase=frase):
                self.assertIsNone(archivio_nome.spiegazione(frase))

    def test_alias_nel_percorso_degli_appunti(self):
        with patch.object(server, "cerca_nel_cervello", return_value="Nota: la consegna è domani.") as cerca, \
                patch.object(server, "prova_gemini", return_value="La consegna è domani.") as gemini, \
                patch.object(server, "prova_ricerca") as web:
            esito = server.chiedi("Cerca nel Volt Second Brain la consegna.")
            self.assertEqual("La consegna è domani.", esito)
            self.assertIn("secondo cervello", cerca.call_args.args[0])
            self.assertIn("Nota: la consegna è domani.", gemini.call_args.args[0])
            web.assert_not_called()

    def test_domanda_generica_sul_vault_controlla_lo_stato_dal_mac(self):
        richieste = (
            "Puoi guardare il mio second brain, il mio Vault?",
            "Jarvis, puoi vedere il mio Vault?",
            "vuoi guardare il mio secondo brain il mio volte",
            "vuoi vedere il mio volte",
            "Puoi accedere al mio secondo cervello?",
            "Riesci a consultare le mie note?",
            "Hai accesso a Obsidian?",
            "Il mio Vault è ancora collegato?",
            "Mi puoi dire se hai accesso al mio Vault?",
        )
        with patch.object(server, "prova_gemini") as gemini, \
                patch.object(server, "cerca_nel_cervello") as cerca, \
                patch.object(server.cervello, "radice_obsidian", return_value=Path("/archivio-di-prova")) as vault:
            for domanda in richieste:
                with self.subTest(domanda=domanda):
                    self.assertIn("sola lettura", server.chiedi(domanda))
            vault.return_value = None
            # Senza vault in lettura nel .env di questa copia: la prova non dipende dalla configurazione locale.
            with patch.dict(server.env, {"JARVIS_VAULT_LETTURA": ""}):
                self.assertIn("Non riesco ad accedere", server.chiedi(richieste[0]))
            gemini.assert_not_called()
            cerca.assert_not_called()

    def test_richiesta_mirata_al_vault_non_va_alla_posta_o_al_web(self):
        domanda = "Puoi guardare nel mio Vault la mail sulla consegna?"
        with patch.object(server, "cerca_nel_cervello", return_value="Nota: consegna domani.") as cerca, \
                patch.object(server, "prova_gemini", return_value="La consegna è domani."), \
                patch.object(server, "leggi_posta") as posta, patch.object(server, "prova_ricerca") as web, \
                patch.object(server, "ragionando", True):
            self.assertEqual("La consegna è domani.", server.chiedi(domanda))
            self.assertIn("secondo cervello", cerca.call_args.args[0])
            posta.assert_not_called()
            web.assert_not_called()

    def test_correzione_esplicita_salva_il_testo_originale_e_lo_rende_recuperabile(self):
        with TemporaryDirectory() as cartella:
            memoria = Path(cartella) / "cervello"
            with patch.object(server, "CERVELLO", memoria), patch.object(server.cervello, "CERVELLO", memoria), \
                    patch.object(server.cervello, "radice_obsidian", return_value=None), \
                    patch.object(server, "prova_gemini") as gemini:
                self.assertIn("Ho salvato l'appunto", server.chiedi(
                    "Jarvis, ricordati che Volt Second Brain e secondo cervello sono sinonimi."))
                contenuto = "Volt Second Brain e secondo cervello sono sinonimi."
                self.assertIn(contenuto, (memoria / "note.md").read_text(encoding="utf-8"))
                self.assertIn(contenuto, server.cervello.cerca("Che cosa ricordi sui sinonimi?"))
                gemini.assert_not_called()

    def test_segnala_errore_di_scrittura_e_chiede_il_testo_mancante(self):
        with patch.object(server, "salva_appunto", side_effect=OSError) as salva:
            self.assertEqual("Che cosa devo annotare?", server.chiedi("Appunta."))
            salva.assert_not_called()
            self.assertIn("Non sono riuscito", server.chiedi("Appunta la consegna."))

    def test_domanda_sull_ora_risponde_dal_mac_senza_modello(self):
        with patch.object(server, "data_oggi", return_value="mercoledì 9 dicembre 2026, ore 09:07"), \
                patch.object(server, "prova_gemini") as gemini:
            self.assertEqual("Sono le 09:07.", server.chiedi("Jarvis, che ore sono?"))
            self.assertEqual("Oggi è mercoledì 9 dicembre 2026.", server.chiedi("Che giorno è oggi?"))
            self.assertIsNone(server.risposta_orologio("Che ore sono a New York?"))
            gemini.assert_not_called()

    def test_incertezza_pubblica_avvia_una_sola_ricerca(self):
        domanda = "Mi racconti la storia del romanzo di Manzoni?"
        with patch.object(server, "prova_groq", return_value=None), \
                patch.object(server, "prova_gemini", return_value="[CERCA_IN_RETE]"), \
                patch.object(server, "prova_ricerca", return_value="Risposta documentata.") as web:
            self.assertEqual("Risposta documentata.", server.chiedi(domanda))
            web.assert_called_once_with(domanda)

    def test_refusi_di_archivio_hanno_bisogno_di_contesto_personale(self):
        for frase in ("Puoi vedere il mio Vualt?", "Puoi consultare il mio Obsidan?"):
            with self.subTest(frase=frase), patch.object(server.cervello, "radice_obsidian", return_value=Path("/prova")):
                self.assertIn("sola lettura", server.chiedi(frase))
        for frase in ("Il mio volto è illuminato.", "Che cos'è HashiCorp Vault?", "Funziona a 5 volt."):
            self.assertEqual(frase, archivio_nome.normalizza_richiesta(frase))

    def test_dettatura_usa_un_alternativa_solo_se_due_letture_concordano(self):
        dubbia = "vuoi guardare il mio secondo breaking il mio volte"
        chiara = "vuoi guardare il mio secondo brain il mio volte"
        altra = "puoi guardare il mio vault"
        self.assertTrue(archivio_nome.dubbio_accesso(dubbia))
        self.assertIn("Vuole sapere", server.chiedi(dubbia))
        self.assertIsNone(archivio_nome.intesa_alternativa([dubbia, chiara, chiara]))
        self.assertEqual(chiara, archivio_nome.intesa_alternativa([dubbia, chiara, altra]))
        self.assertFalse(archivio_nome.dubbio_accesso("Vuoi guardare il mio volto?"))

    def test_senza_argomento_o_con_due_fonti_chiede_una_precisazione(self):
        richieste = (
            ("Cerca sul web, per favore.", "Quale informazione"),
            ("Cerca nel mio Vault.", "Quale argomento"),
            ("Controlla la posta e il mio calendario.", "nella posta o nel calendario"),
        )
        with patch.object(server, "prova_gemini") as gemini, \
                patch.object(server, "prova_ricerca") as web, patch.object(server, "leggi_posta") as posta:
            for frase, atteso in richieste:
                with self.subTest(frase=frase):
                    self.assertIn(atteso.lower(), server.chiedi(frase).lower())
            gemini.assert_not_called()
            web.assert_not_called()
            posta.assert_not_called()

    def test_fatto_pubblico_cerca_prima_di_generare_e_rispetta_il_divieto(self):
        with patch.object(server, "prova_ricerca", return_value="Risposta verificata.") as web, \
                patch.object(server, "prova_gemini") as gemini:
            self.assertEqual("Risposta verificata.", server.chiedi("Chi ha scritto I promessi sposi?"))
            self.assertIn("mi serve una fonte", server.chiedi("Non cercare in rete: chi ha scritto I promessi sposi?"))
            web.assert_called_once_with("Chi ha scritto I promessi sposi?")
            gemini.assert_not_called()

    def test_telegram_distingue_un_ordine_da_un_rifiuto_o_una_domanda(self):
        with patch.object(server, "telegram_richiesto", return_value="Invio simulato") as invio, \
                patch.object(server, "prova_gemini", return_value="Posso spiegarglielo."), \
                patch.object(server, "prova_groq", return_value=None):
            server.chiedi("Non mandare nulla su Telegram.")
            server.chiedi("Come inviare un messaggio su Telegram?")
            invio.assert_not_called()
            self.assertEqual("Invio simulato", server.chiedi("Jarvis, mandamelo su Telegram."))
            self.assertEqual("Invio simulato", server.chiedi("Scrivimi su Telegram una lista della spesa."))

    def test_invio_telegram_richiede_anteprima_conferma_unica_ed_esito_reale(self):
        server.storia = [{"ruolo": "model", "testo": "Testo della prova.", "riservato": False}]
        with patch.dict(server.env, {"TELEGRAM_BOT_TOKEN": "finto", "TELEGRAM_CHAT_ID": "42"}), \
                patch.object(server, "pubblica_nota") as anteprima, \
                patch.object(server, "invia_telegram", side_effect=[True, False]) as invio:
            self.assertIn("confermo invio Telegram", server.chiedi("Mandamelo su Telegram."))
            anteprima.assert_called_once_with("ANTEPRIMA TELEGRAM", "Testo della prova.")
            invio.assert_not_called()
            self.assertIn("è stato inviato", server.chiedi("Confermo invio Telegram."))
            invio.assert_called_once_with("Testo della prova.")
            self.assertIn("Non c'è un invio", server.chiedi("Confermo invio Telegram."))
            server.chiedi("Mandamelo su Telegram.")
            server.chiedi("Non mandare nulla su Telegram.")
            self.assertIn("Non c'è un invio", server.chiedi("Confermo invio Telegram."))
            self.assertEqual(1, invio.call_count)
            server.chiedi("Mandamelo su Telegram.")
            self.assertIn("Non sono riuscito", server.chiedi("Confermo invio Telegram."))
            self.assertEqual(2, invio.call_count)

    def test_ragionamento_espone_i_dettagli_sul_pannello_senza_inviarli(self):
        with patch.object(server, "prova_groq", return_value="Sintesi.\n---\nTesto completo."), \
                patch.object(server, "pubblica_nota") as nota, patch.object(server, "invia_telegram") as invio:
            self.assertIn("pannello", server.confronto("Esamina questa idea."))
            nota.assert_called_once_with("RISPOSTA", "Testo completo.")
            invio.assert_not_called()

    def test_calendario_interpreta_una_data_o_segnala_l_ambiguita(self):
        modulo = server.calendario_jarvis
        oggi = datetime(2026, 12, 9, 8, tzinfo=modulo.ROMA)
        periodo = modulo.intervallo("appuntamenti del 12 dicembre", oggi)
        self.assertEqual((12, 13), tuple(d.day for d in periodo))
        self.assertIsNone(modulo.intervallo("appuntamenti 31 febbraio", oggi))
        self.assertFalse(modulo.richiesta_personale("Chi ha inventato il calendario gregoriano?"))

    def test_sintesi_moderno_separa_il_copione_dallo_stile(self):
        testo = "È lo stesso archivio di appunti."
        richiesta = server.richiesta_voce_gemini("gemini-3.8-flash-lite-tts", testo)
        parte = richiesta["contents"][0]["parts"][0]
        self.assertEqual(testo, parte["text"])
        self.assertIn("style", parte["speechMetadata"])

    def test_sintesi_accetta_wav_senza_inserire_un_secondo_header(self):
        pcm = b"\x00\x01" * 100
        wav = server._in_wav(pcm)
        parte = {"data": base64.b64encode(wav).decode(), "mimeType": "audio/wav"}
        self.assertEqual(wav, server.wav_gemini(parte))
        parte = {"data": base64.b64encode(pcm).decode(), "mimeType": "audio/L16;rate=24000"}
        with wave.open(io.BytesIO(server.wav_gemini(parte)), "rb") as audio:
            self.assertEqual(pcm, audio.readframes(audio.getnframes()))
        parte = {"data": base64.b64encode(wav[:-2]).decode(), "mimeType": "audio/wav"}
        with self.assertRaises(ValueError):
            server.wav_gemini(parte)

    def test_richiesta_privata_non_va_alla_ricerca_pubblica(self):
        with patch.object(server, "prova_groq", return_value=None), \
                patch.object(server, "prova_gemini", return_value="[CERCA_IN_RETE]"), \
                patch.object(server, "prova_ricerca") as web:
            risposta = server.chiedi("Qual è il mio codice?")
            self.assertNotIn("[CERCA_IN_RETE]", risposta)
            web.assert_not_called()

    def test_risposta_di_ricerca_rimanda_alla_fonte_selezionata(self):
        fonti = [("Manzoni", "Alessandro Manzoni fu uno scrittore.", "https://it.wikipedia.org/?curid=123")]
        with patch.object(server.ricerca_pubblica, "google", return_value=None), \
                patch.object(server.ricerca_pubblica, "enciclopedia", return_value=fonti), \
                patch.object(server, "cerca_web", return_value=[]), \
                patch.object(server, "prova_gemini") as gemini:
            for risposta in ("Manzoni fu uno scrittore. [FONTE: 1]", "Manzoni fu uno scrittore [FONTE: 1]."):
                with self.subTest(risposta=risposta):
                    gemini.return_value = risposta
                    self.assertEqual(
                        "Manzoni fu uno scrittore.\n[FONTE: https://it.wikipedia.org/?curid=123]",
                        server.prova_ricerca("Cerca Manzoni"),
                    )

    def test_ricerca_senza_fonti_non_finge_di_aver_risposto(self):
        with patch.object(server.ricerca_pubblica, "google", return_value=None), \
                patch.object(server.ricerca_pubblica, "enciclopedia", return_value=[]), \
                patch.object(server, "cerca_web", return_value=[]), \
                patch.object(server, "prova_gemini") as gemini:
            self.assertIn("non ho trovato fonti pertinenti", server.prova_ricerca("Cerca un fatto storico"))
            gemini.assert_not_called()

    def test_ricerca_composta_interroga_la_fonte_sul_soggetto(self):
        domanda = "Cerca Alessandro Manzoni. Dimmi in una frase il titolo del suo romanzo più noto."
        risposta_http = b'{"query":{"pages":[{"title":"Alessandro Manzoni","pageid":123,"extract":"Scrisse I promessi sposi."}]}}'
        with patch.object(server.ricerca_pubblica.urllib.request, "urlopen", return_value=io.BytesIO(risposta_http)) as apri:
            self.assertIn("I promessi sposi", server.ricerca_pubblica.enciclopedia(domanda)[0][1])
        richiesta = apri.call_args.args[0]
        self.assertEqual(["Alessandro Manzoni"], parse_qs(urlsplit(richiesta.full_url).query)["gsrsearch"])

    def test_ricerca_composta_non_sostituisce_un_fatto_con_un_riassunto(self):
        fonti = [("Alessandro Manzoni", "Alessandro Manzoni fu uno scrittore.", "https://it.wikipedia.org/?curid=123")]
        domanda = "Cerca Alessandro Manzoni. Dimmi in una frase il titolo del suo romanzo più noto."
        with patch.object(server.ricerca_pubblica, "google", return_value=None), \
                patch.object(server.ricerca_pubblica, "enciclopedia", return_value=fonti), \
                patch.object(server, "cerca_web", return_value=[]), \
                patch.object(server, "prova_gemini", return_value="VERIFICA_INSUFFICIENTE") as gemini:
            self.assertIn("non bastano", server.prova_ricerca(domanda))
            self.assertEqual(domanda, gemini.call_args.kwargs["cronologia"][0]["testo"])


if __name__ == "__main__":
    unittest.main()
