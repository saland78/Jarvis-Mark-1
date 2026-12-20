"""Prove delle uscite personali. Nessuna chiamata a Meta o a clienti."""
import json
import time
import unittest
from unittest.mock import patch

import canale_whatsapp as wa
import server
import voce_scelta as voce
from test_voce_meteo import BOLLETTINO
from test_voce_streaming_riserva import GestoreFinto


class Coerenza(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(wa.conferma_whatsapp, "chiedi", return_value=True))
        self.enterContext(patch.object(server, "PERSONALE", True))
        self.enterContext(patch.object(server, "imposta_interazione"))

    def ascolta(self, testo):
        with patch.object(server.voce_locale, "pezzi_locali", return_value=[b"00"]) as genera:
            server.invia_voce_streaming(GestoreFinto([]), testo)
            genera.assert_called_once()
            return genera.call_args.args[0]

    def file(self, testo):
        with patch.object(server.voce_locale, "pcm_locale", return_value=b"00") as genera:
            server.sintesi(testo)
            return genera.call_args.args[0]

    def test_il_prezzo_non_perde_le_esclusioni(self):
        t = "Il preventivo è di 600 euro. Non include plugin premium."
        p = self.ascolta(t)
        self.assertIn("600 euro", p)
        self.assertIn("Non include componenti aggiuntivi a pagamento", p)
        self.assertEqual(self.file(t), p)
        self.assertEqual(voce.prepara_testo(t, integrale=True), p)

    def test_la_domanda_sul_cliente_non_diventa_un_rifiuto(self):
        t = "Signore, per quale cliente o prospect preparo il preventivo SEO?"
        p = self.ascolta(t)
        self.assertIn("cliente o potenziale cliente", p)
        self.assertIn("per il posizionamento sui motori di ricerca?", p)
        self.assertEqual(self.file(t), p)

    def test_mai_leggere_solo_il_prezzo_se_manca_la_condizione(self):
        t = "Il preventivo è di 600 euro. Non include ExampleCorp."
        for leggi in (self.ascolta, self.file):
            with self.subTest(canale=leggi.__name__):
                p = leggi(t)
                self.assertIn("schermo", p)
                self.assertNotIn("600", p)
                self.assertNotIn("ExampleCorp", p)
                self.assertNotIn("affidabile", p)

    def test_whatsapp_non_perde_la_condizione_in_un_vocale(self):
        cfg = dict(abilitato=True, chiave="finta", mittente="12345678",
                   numero="123456789", ultimo_ingresso=time.time())
        t = "Il preventivo è di 600 euro. Non include ExampleCorp."
        with patch.object(wa, "_api", return_value={"messages":[{"id":"finto"}]}) as api, \
                patch.object(wa.voce_locale, "pcm_locale") as pcm:
            self.assertEqual(wa.invia(t, False, cfg, vocale=True), "accettato testo")
            pcm.assert_not_called()
            api.assert_called_once()
            self.assertEqual(json.loads(api.call_args.args[2])["text"]["body"], t)

    def test_meteo_coerente_su_tutti_i_percorsi(self):
        p = self.ascolta(BOLLETTINO)
        self.assertEqual(p, self.file(BOLLETTINO))
        self.assertEqual(p, voce.prepara_testo(BOLLETTINO, integrale=True))
        self.assertIn("2 millimetri", p)

    def test_notizia_negativa_reale_resta_una_notizia_negativa(self):
        self.assertEqual(self.ascolta(voce.avviso()), voce.avviso())
        self.assertEqual(self.file(voce.avviso()), voce.avviso())
        t = "La consegna è il 9 dicembre. Non è stato inviato nulla."
        self.assertEqual(self.ascolta(t), t)
        self.assertEqual(self.file(t), t)
