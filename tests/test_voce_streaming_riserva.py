import base64
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import server


class GestoreFinto:
    """Registra in ordine quello che /tts_stream manda al client."""

    def __init__(self, eventi):
        self.eventi = eventi
        self.stato = None
        self.json = None
        self.wfile = self

    def send_response(self, codice):
        self.stato = codice

    def send_header(self, nome, valore):
        pass

    def end_headers(self):
        pass

    def write(self, dati):
        self.eventi.append(("invia", len(dati)))

    def flush(self):
        pass

    def _json(self, dati, codice=200):
        self.stato, self.json = codice, dati


class StreamingRiserva(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (patch.multiple(server, _RISERVA_MAC=True, _PAUSA_VOCE={}, _ULTIMA_VOCE="",
                                 VOCE_GEMINI_ATTIVA=True, OLLAMA_MODELLO="", CACHE_VOCE=Path(tmp.name)),
                  patch.dict(server.env, {"GEMINI_API_KEY": "prova"}),
                  patch.object(server, "testo_per_gemini_voce", return_value="Prima frase. Seconda frase.")):
            p.start()
            self.addCleanup(p.stop)
        self.eventi = []
        self.limite = urllib.error.HTTPError("https://example.test", 429, "limite", {}, None)

    def _kokoro(self, testo):
        self.eventi.append(("genera", testo))
        return b"\x00\x01" * 100

    def test_con_gemini_al_limite_kokoro_manda_la_prima_frase_prima_di_sintetizzare_la_seconda(self):
        gestore = GestoreFinto(self.eventi)
        with patch.object(server.urllib.request, "urlopen", side_effect=self.limite), \
                patch.object(server.voce_locale, "pcm_locale", side_effect=self._kokoro):
            server.invia_voce_streaming(gestore, "testo da filtrare")
        self.assertEqual(200, gestore.stato)
        self.assertEqual([("genera", "Prima frase."), ("invia", 200),
                          ("genera", "Seconda frase."), ("invia", 200)], self.eventi)
        self.assertIn("riserva", server._ULTIMA_VOCE)

    def test_la_seconda_volta_la_riserva_legge_dalla_cache_senza_rigenerare(self):
        with patch.object(server.urllib.request, "urlopen", side_effect=self.limite), \
                patch.object(server.voce_locale, "pcm_locale", side_effect=self._kokoro) as locale:
            server.invia_voce_streaming(GestoreFinto([]), "testo da filtrare")
            gestore = GestoreFinto(self.eventi)
            self.eventi.clear()
            server.invia_voce_streaming(gestore, "testo da filtrare")
        self.assertEqual(2, locale.call_count)
        self.assertEqual([("invia", 400)], self.eventi)

    def test_con_gemini_disponibile_arriva_la_voce_gemini_e_kokoro_tace(self):
        dati = {"mimeType": "audio/l16", "data": base64.b64encode(b"\x01\x02" * 150).decode()}
        risposta = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": dati}]}}]}).encode()
        gestore = GestoreFinto(self.eventi)
        with patch.object(server.urllib.request, "urlopen", return_value=io.BytesIO(risposta)), \
                patch.object(server.voce_locale, "pcm_locale", side_effect=self._kokoro) as locale:
            server.invia_voce_streaming(gestore, "testo da filtrare")
        locale.assert_not_called()
        self.assertEqual([("invia", 300)], self.eventi)
        self.assertIn("Gemini", server._ULTIMA_VOCE)

    def test_se_anche_kokoro_fallisce_il_client_riceve_un_errore(self):
        gestore = GestoreFinto(self.eventi)
        with patch.object(server.urllib.request, "urlopen", side_effect=self.limite), \
                patch.object(server.voce_locale, "pcm_locale", side_effect=RuntimeError("modello assente")):
            server.invia_voce_streaming(gestore, "testo da filtrare")
        self.assertEqual(502, gestore.stato)
        self.assertEqual([], self.eventi)


if __name__ == "__main__":
    unittest.main()
