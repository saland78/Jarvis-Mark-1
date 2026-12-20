from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import anthropic
import httpx2

import server


def risposta(testo="Buongiorno, signore.", stop="end_turn"):
    blocchi = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=testo)]
    return SimpleNamespace(content=blocchi, stop_reason=stop)


def cliente_finto(esito):
    cliente = MagicMock()
    chiamata = cliente.with_options.return_value.messages.create
    if isinstance(esito, Exception):
        chiamata.side_effect = esito
    else:
        chiamata.return_value = esito
    return cliente, chiamata


class CervelloClaude(unittest.TestCase):
    def setUp(self):
        ambiente = patch.dict(server.env, {"ANTHROPIC_API_KEY": "chiave-di-prova"})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def chiedi_a_claude(self, esito, cronologia=None):
        cliente, chiamata = cliente_finto(esito)
        with patch.object(server, "_cliente_claude", return_value=cliente):
            testo = server.prova_claude("Sei Jarvis.", cronologia=cronologia or [{"ruolo": "user", "testo": "Ciao"}])
        return testo, chiamata

    def test_risponde_con_il_solo_testo(self):
        testo, chiamata = self.chiedi_a_claude(risposta("Buongiorno, signore."))
        self.assertEqual(testo, "Buongiorno, signore.")
        argomenti = chiamata.call_args.kwargs
        self.assertEqual(argomenti["model"], "claude-haiku-5-5")
        self.assertEqual(argomenti["system"], "Sei Jarvis.")
        self.assertEqual(argomenti["messages"], [{"role": "user", "content": "Ciao"}])

    def test_converte_i_ruoli_e_parte_sempre_da_una_domanda(self):
        cronologia = [{"ruolo": "model", "testo": "Bentornato."}, {"ruolo": "user", "testo": "Ciao"},
                      {"ruolo": "model", "testo": "Mi dica."}, {"ruolo": "user", "testo": ""},
                      {"ruolo": "user", "testo": "Che ore sono?"}]
        _, chiamata = self.chiedi_a_claude(risposta(), cronologia)
        self.assertEqual(chiamata.call_args.kwargs["messages"], [
            {"role": "user", "content": "Ciao"}, {"role": "assistant", "content": "Mi dica."},
            {"role": "user", "content": "Che ore sono?"}])

    def test_senza_chiave_non_chiama_nessuno(self):
        with patch.dict(server.env, {"ANTHROPIC_API_KEY": ""}), patch.object(server, "_cliente_claude") as cliente:
            self.assertIsNone(server.prova_claude("Sei Jarvis.", cronologia=[{"ruolo": "user", "testo": "Ciao"}]))
        cliente.assert_not_called()

    def test_errore_di_rete_lascia_il_posto_alla_riserva(self):
        richiesta = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        testo, _ = self.chiedi_a_claude(anthropic.APITimeoutError(request=richiesta))
        self.assertIsNone(testo)

    def test_errore_del_servizio_lascia_il_posto_alla_riserva(self):
        richiesta = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        errore = anthropic.RateLimitError("limite", response=httpx2.Response(429, request=richiesta), body=None)
        testo, _ = self.chiedi_a_claude(errore)
        self.assertIsNone(testo)

    def test_un_rifiuto_lascia_il_posto_alla_riserva(self):
        testo, _ = self.chiedi_a_claude(risposta("", stop="refusal"))
        self.assertIsNone(testo)


class OrdineDeiCervelli(unittest.TestCase):
    def setUp(self):
        impostazioni = patch.multiple(server, CERVELLO_CLOUD=True, OLLAMA_MODELLO="", storia=[], ragionando=False,
                                     _INVIO_DA_CONFERMARE=None)
        impostazioni.start()
        self.addCleanup(impostazioni.stop)

    def test_claude_risponde_per_primo(self):
        with patch.object(server, "prova_claude", return_value="Risposta di Claude.") as claude, \
                patch.object(server, "prova_groq") as groq, patch.object(server, "prova_gemini") as gemini:
            self.assertEqual(server.chiedi("Come posso organizzare la mattinata?"), "Risposta di Claude.")
        claude.assert_called_once()
        groq.assert_not_called()
        gemini.assert_not_called()

    def test_se_claude_tace_risponde_gemini(self):
        # Caso legittimo: senza chiave Anthropic o con il servizio giù, Jarvis risponde come prima.
        with patch.object(server, "prova_claude", return_value=None), \
                patch.object(server, "prova_groq", return_value=None), \
                patch.object(server, "prova_gemini", return_value="Risposta di Gemini."):
            self.assertEqual(server.chiedi("Come posso organizzare la mattinata?"), "Risposta di Gemini.")


if __name__ == "__main__":
    unittest.main()
