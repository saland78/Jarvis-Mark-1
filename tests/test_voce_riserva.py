import base64
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import server


class Riserva(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (patch.multiple(server, _RISERVA_MAC=True, _PAUSA_VOCE={}, _ULTIMA_VOCE="",
                                 VOCE_GEMINI_ATTIVA=True, OLLAMA_MODELLO="", CACHE_VOCE=Path(tmp.name)),
                  patch.dict(server.env, {"GEMINI_API_KEY": "prova"})):
            p.start()
            self.addCleanup(p.stop)
        self.limite = urllib.error.HTTPError("https://example.test", 429, "limite", {}, None)

    def test_limite_voce_locale_e_ripresa_gemini(self):
        with patch.object(server, "testo_per_gemini_voce", return_value="Risposta italiana.") as filtro, \
                patch.object(server.urllib.request, "urlopen", side_effect=self.limite) as remoto, \
                patch.object(server.voce_locale, "pcm_locale", return_value=b"\x00\x01" * 100) as locale:
            primo = server.sintesi("testo da filtrare")
            self.assertEqual(primo, server.sintesi("testo da filtrare"))
            self.assertEqual(remoto.call_count, len(server.VOCI_MODELLI))
            locale.assert_called_once_with("Risposta italiana.")
            self.assertEqual(2, filtro.call_count)
            self.assertIn("riserva", server._ULTIMA_VOCE)
            server._PAUSA_VOCE.clear()
            remoto.side_effect = None
            dati = {"mimeType": "audio/l16", "data": base64.b64encode(b"\x01\x02" * 100).decode()}
            remoto.return_value = io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"inlineData": dati}]}}]}).encode())
            secondo = server.sintesi("testo da filtrare")
            self.assertNotEqual(primo, secondo)
            self.assertIn("Gemini", server._ULTIMA_VOCE)
            self.assertEqual(secondo, server.sintesi("testo da filtrare"))
            self.assertEqual(len(server.VOCI_MODELLI) + 1, remoto.call_count)

    def test_nessuna_riserva_senza_opzione_o_per_testo_non_validato(self):
        with patch.object(server.voce_locale, "pcm_locale") as locale, \
                patch.object(server.urllib.request, "urlopen", side_effect=self.limite):
            with patch.object(server, "testo_per_gemini_voce", side_effect=server.voce_scelta.TestoNonPronunciabile):
                with self.assertRaises(server.voce_scelta.TestoNonPronunciabile):
                    server.sintesi("testo")
            with patch.object(server, "testo_per_gemini_voce", return_value="Prova."), patch.object(server, "_RISERVA_MAC", False):
                with self.assertRaises(urllib.error.HTTPError):
                    server.sintesi("testo")
            locale.assert_not_called()
