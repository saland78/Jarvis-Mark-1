import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import mark_iii
import ollama_locale
import server


class MarkIII(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.radice = Path(area.name)
        self.progetti = self.radice / "progetti"
        self.vault = self.radice / "vault"
        self.vault.mkdir()
        for nome in ("Adele Riva", "Carlo Riva"):
            (self.progetti / nome).mkdir(parents=True)
        for contesto in (
            patch.dict(server.env, {
                "JARVIS_AREA_LETTURA": str(self.progetti), "JARVIS_VAULT_LETTURA": str(self.vault),
                "JARVIS_MARK_III_OLLAMA": "modello-di-prova", "JARVIS_MARK_III_HAIKU": "1",
                "ANTHROPIC_API_KEY": "chiave-sintetica",
            }),
            patch.object(mark_iii, "_prossimo_tentativo", 0.0),
        ):
            contesto.start()
            self.addCleanup(contesto.stop)

    def test_diagnostica_verifica_l_archivio_anche_quando_diventa_irraggiungibile(self):
        with patch.object(ollama_locale, "scegli_strumento", return_value="stato_servizi") as ollama, \
                patch.object(server, "strumento_haiku") as haiku:
            frase = "Jarvis, diagnostica. Controlla se posso consultare la Banca dati."
            risposta, esito = server.risposta_pannello(frase, {})
            self.assertIn("raggiungibile in sola lettura", risposta)
            self.assertIn("Fonte: verifica diretta", esito["dati_pannello"]["testo"])
            self.assertEqual(esito["mark_iii"]["motore"], "Ollama")
            self.vault.rmdir()
            risposta, _ = server.risposta_pannello(frase, {})
        self.assertIn("non è raggiungibile", risposta)
        self.assertEqual(ollama.call_count, 2)
        haiku.assert_not_called()

    def test_fascicoli_ambigui_mostra_i_nomi_e_apre_solo_la_scelta(self):
        with patch.object(ollama_locale, "scegli_strumento", return_value="cerca_fascicolo"), \
                patch.object(server, "strumento_haiku") as haiku:
            risposta, esito = server.risposta_pannello("Workshop, cerca il fascicolo Riva", {})
            self.assertIn("Quale apro?", risposta)
            self.assertEqual([o["nome"] for o in esito["dati_pannello"]["opzioni"]], ["Adele Riva", "Carlo Riva"])
            self.assertNotIn("percorso", esito["dati_pannello"])
            risposta, esito = server.risposta_pannello("apri il secondo", {"lettura_id": esito["lettura_id"]})
        self.assertIn("Carlo Riva", risposta)
        self.assertEqual(esito["dati_pannello"]["percorso"], "Carlo Riva")
        haiku.assert_not_called()

    def test_haiku_riceve_solo_la_richiesta_neutra_e_ollama_attende_prima_di_riprovare(self):
        cliente = Mock()
        crea = cliente.with_options.return_value.messages.create
        blocco = SimpleNamespace(type="tool_use", name="cerca_fascicolo", input={})
        crea.return_value = SimpleNamespace(content=[blocco], stop_reason="tool_use")
        with patch.object(ollama_locale, "scegli_strumento", side_effect=TimeoutError) as ollama, \
                patch.multiple(server, _cliente_claude=Mock(return_value=cliente), CLAUDE_MODELLO="claude-haiku-prova"):
            for nome in ("Adele Riva", "Carlo Riva"):
                risposta, esito = server.risposta_pannello(f"Briefing, cerca il fascicolo {nome}", {})
                self.assertIn(nome, risposta)
                self.assertEqual(esito["mark_iii"]["motore"], "Claude Haiku")
        ollama.assert_called_once()
        self.assertEqual(crea.call_count, 2)
        for chiamata in crea.call_args_list:
            self.assertEqual(chiamata.kwargs["messages"], [{
                "role": "user", "content": "Cerca in sola lettura un fascicolo locale il cui nome è riservato.",
            }])
            self.assertNotIn("Riva", str(chiamata.kwargs))

    def test_riserva_locale_ignora_uno_strumento_diverso_da_quello_richiesto(self):
        with patch.object(ollama_locale, "scegli_strumento", return_value="stato_servizi"), \
                patch.object(server, "strumento_haiku", return_value="stato_servizi"), \
                patch.object(mark_iii, "_stato") as stato:
            risposta, esito = server.risposta_pannello("Mark III, apri il fascicolo Adele Riva", {})
        stato.assert_not_called()
        self.assertIn("Adele Riva", risposta)
        self.assertEqual(esito["mark_iii"]["motore"], "Comandi locali")

    def test_mark_tre_non_inoltra_una_richiesta_di_scrittura(self):
        with patch.object(server.azioni_file, "proponi") as scrivi, \
                patch.object(ollama_locale, "scegli_strumento") as ollama:
            risposta, _ = server.risposta_pannello("Mark tre, cancella il fascicolo Adele Riva", {})
        self.assertIn("consultare i fascicoli", risposta)
        scrivi.assert_not_called()
        ollama.assert_not_called()

    def test_ollama_ignora_argomenti_non_previsti(self):
        funzione = {"name": "cerca_fascicolo", "arguments": {"percorso": "/tmp"}}
        with patch.object(ollama_locale, "_richiedi", return_value={"message": {"tool_calls": [{"function": funzione}]}}):
            self.assertIsNone(ollama_locale.scegli_strumento("prova", "sistema", "domanda", [], 2))


if __name__ == "__main__":
    unittest.main()
