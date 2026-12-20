"""Misura di efficienza di Jarvis: le parti che non toccano la rete."""

import unittest

import misura_efficienza as m


class Riassunto(unittest.TestCase):
    def test_mediana_p90_e_massimo(self):
        r = m.riassunto([1.0, 2.0, 3.0, 4.0, 10.0])
        self.assertEqual(3.0, r["mediana"])
        self.assertEqual(10.0, r["massimo"])
        self.assertEqual(10.0, r["p90"])

    def test_nessun_tempo(self):
        self.assertEqual({"mediana": None, "p90": None, "massimo": None}, m.riassunto([]))


class Controlli(unittest.TestCase):
    def test_risposta_buona(self):
        c = m.controlli("Signore, il preventivo è pronto. Vuole che lo mandi?")
        self.assertEqual(9, c["parole"])
        self.assertFalse(c["oltre_tetto"])
        self.assertFalse(c["elenchi"])
        self.assertEqual([], c["forme_tu"])

    def test_oltre_il_tetto_di_parole(self):
        self.assertTrue(m.controlli("parola " * 91)["oltre_tetto"])
        self.assertFalse(m.controlli("parola " * 90)["oltre_tetto"])

    def test_vede_gli_elenchi(self):
        self.assertTrue(m.controlli("Ecco:\n- primo\n- secondo")["elenchi"])
        self.assertTrue(m.controlli("Passi:\n1. apri\n2. chiudi")["elenchi"])
        self.assertFalse(m.controlli("Costa 1.200 euro, - dice il cliente.")["elenchi"])

    def test_vede_il_tu_rivolto_ad_andrea(self):
        c = m.controlli("Così nessuno può fingersi la tua banca, e vedi il lucchetto.")
        self.assertEqual(["tua", "vedi"], c["forme_tu"])

    def test_risposta_vuota(self):
        c = m.controlli(None)
        self.assertEqual(0, c["parole"])


class MisuraCervello(unittest.TestCase):
    def test_conta_le_risposte_mancate(self):
        risposte = iter(["Una risposta breve.", None])
        esito = m.misura_cervello("finto", lambda sistema, cronologia: next(risposte),
                                  domande=["a?", "b?"], sistema="prompt")
        self.assertEqual(2, len(esito["esiti"]))
        self.assertEqual(1, esito["risposte"])
        self.assertEqual(1, esito["mancate"])
        self.assertIsNotNone(esito["tempi"]["mediana"])

    def test_passa_il_prompt_e_la_domanda_come_cronologia(self):
        visti = []
        m.misura_cervello("finto", lambda s, c: visti.append((s, c)) or "ok",
                          domande=["Ciao?"], sistema="prompt reale")
        self.assertEqual([("prompt reale", [{"ruolo": "user", "testo": "Ciao?"}])], visti)


class MisuraVoce(unittest.TestCase):
    def test_ogni_prova_usa_una_frase_nuova_per_non_leggere_dalla_cache(self):
        import io
        from unittest import mock
        inviati = []

        def post_finto(percorso, corpo, attesa=60):
            inviati.append(corpo["text"])
            return io.BytesIO(b"pcm")

        with mock.patch.object(m, "_post", post_finto):
            esito = m.misura_voce(ripetizioni=3)
        self.assertEqual(3, len(set(inviati)))
        self.assertEqual([], esito["errori"])


class CervelloDalLog(unittest.TestCase):
    def test_legge_chi_ha_risposto(self):
        self.assertEqual("Claude claude-haiku-5-5",
                         m.cervello_dal_log("Jarvis è pronto\nRisposto con Claude claude-haiku-5-5\n"))
        self.assertIsNone(m.cervello_dal_log("Jarvis è pronto\n"))


if __name__ == "__main__":
    unittest.main()
