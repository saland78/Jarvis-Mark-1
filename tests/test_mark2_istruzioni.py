"""Step 1 del Mark 2: istruzioni da JARVIS-MARK-2.md e registro diverso per voce e testo. Senza rete."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import istruzioni
import profilo_esecutivo
import server
import telegram_bot


class LetturaIstruzioni(unittest.TestCase):
    def test_salta_la_premessa_per_gli_sviluppatori(self):
        with tempfile.TemporaryDirectory() as cartella:
            file = Path(cartella) / "istruzioni.md"
            file.write_text("# Titolo\n\nPremessa che il modello non deve pagare.\n\n## Chi sei\nSei Jarvis.\n",
                            encoding="utf-8")
            testo = istruzioni.leggi(file)
        self.assertTrue(testo.startswith("## Chi sei"))
        self.assertNotIn("Premessa", testo)

    def test_file_mancante_restituisce_vuoto(self):
        self.assertEqual("", istruzioni.leggi(Path("/percorso/che/non/esiste.md")))

    def test_il_file_vero_del_progetto_si_legge(self):
        self.assertIn("## Conferme", istruzioni.leggi(istruzioni.PERCORSO))

    def test_profilo_e_auto_correzione_sono_chiari(self):
        testo = istruzioni.leggi(istruzioni.PERCORSO)
        for frase in ("WooCommerce", "ricerca lead", "auto-correzione", "dopo l'approvazione",
                      "affitti brevi", "non dichiarare di averlo consultato"):
            self.assertIn(frase, testo)
        self.assertIn("WooCommerce", profilo_esecutivo.ASSI)
        self.assertIn("ricerca lead", profilo_esecutivo.ASSI)

    def test_protocollo_analisi_dati_gestisce_errori_e_dubbi(self):
        testo = " ".join(istruzioni.leggi(istruzioni.PERCORSO).split())
        for frase in ("## Analisi dati ed errori", "dato mancante", "blocca solo il KPI",
                      "massimo tre tentativi", "analisi non completata", "validatore prima e dopo"):
            self.assertIn(frase, testo)


class Canale(unittest.TestCase):
    def test_esiste_solo_la_voce(self):
        for valore in (None, "", "video", 3, "testo"):
            self.assertEqual("voce", istruzioni.canale(valore), valore)

    def test_la_voce_ha_un_tetto_di_parole_esplicito(self):
        # Claude Haiku prendeva "fino a otto frasi" alla lettera: 140-199 parole, troppe da ascoltare.
        import re
        for testo in (istruzioni.registro("voce"), istruzioni.leggi()):
            tetto = re.search(r"(\d+) parole", testo)
            self.assertIsNotNone(tetto, testo[:200])
            self.assertLessEqual(int(tetto.group(1)), 100)
        self.assertNotIn("otto frasi", istruzioni.leggi())

    def test_registro_e_budget_della_voce(self):
        self.assertIn("ad alta voce", istruzioni.registro("testo"))
        self.assertEqual(800, istruzioni.budget("testo"))


class ContestoServer(unittest.TestCase):
    def con_canale(self, valore):
        token = server._CANALE.set(valore)
        self.addCleanup(server._CANALE.reset, token)

    def test_il_prompt_contiene_il_mark_2_e_non_la_vecchia_brevita(self):
        testo = server.contesto()
        self.assertIn("## Chi sei", testo)
        self.assertNotIn("una o due frasi", testo)
        self.assertNotIn("al massimo cinque frasi", testo)

    def test_voce_per_chi_non_dichiara_il_canale(self):
        self.assertIn("ad alta voce", server.contesto())

    def test_anche_chi_dichiara_testo_riceve_il_registro_voce(self):
        self.con_canale("testo")
        self.assertIn("ad alta voce", server.contesto())

    def test_un_massimo_esplicito_vince_sul_canale(self):
        corpi = []

        def finta_rete(richiesta, timeout):
            corpi.append(json.loads(richiesta.data))
            raise OSError("niente rete nei test")

        self.con_canale("testo")
        with patch.dict(server.env, {"GROQ_API_KEY": "finta"}), \
                patch.object(server.urllib.request, "urlopen", side_effect=finta_rete):
            server.prova_groq("", cronologia=[], massimo=3000)
        self.assertTrue(all(c["max_completion_tokens"] == 3000 for c in corpi))

    def test_la_richiesta_porta_il_canale_fino_al_cervello(self):
        visti = []

        def finto_chiedi(messaggio):
            visti.append(server._CANALE.get())
            return "ok"

        with patch.object(server, "chiedi", side_effect=finto_chiedi), \
                patch.object(server, "_risposta_con_radici", side_effect=lambda m, d, c, r: (server.chiedi(m), {})), \
                patch.object(server, "registra_scambio"):
            server.risposta_pannello("domanda qualsiasi", {"canale": "testo"})
            server.risposta_pannello("domanda qualsiasi", {})
        self.assertEqual(["voce", "voce"], visti)
        self.assertEqual("voce", server._CANALE.get())


class CanaleTelegram(unittest.TestCase):
    def test_telegram_non_dichiara_piu_un_canale(self):
        inviati = []

        def finto_jarvis(pagina, corpo, tipo="application/json", limite=None):
            inviati.append(corpo)
            return json.dumps({"reply": "ok"}).encode()

        with patch.object(telegram_bot, "jarvis", side_effect=finto_jarvis), \
                patch.object(telegram_bot, "chiamata"):
            telegram_bot.gestisci("token", "42", {"chat": {"id": 42, "type": "private"}, "text": "ciao"})
        self.assertNotIn("canale", inviati[0])


if __name__ == "__main__":
    unittest.main()
