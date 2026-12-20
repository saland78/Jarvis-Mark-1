"""Regressioni sul contenuto inviato alla sintesi, senza credenziali e senza rete."""

import importlib.util
import os
import re
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
FILTRO = Path(os.environ.get(
    "JARVIS_TEST_FILTRO_ITALIANO",
    Path.home() / ".codex" / "skills" / "jarvis-italiano" / "italiano.py",
)).expanduser()


def carica(percorso, nome):
    specifica = importlib.util.spec_from_file_location(nome, percorso)
    if specifica is None or specifica.loader is None:
        raise RuntimeError(f"Modulo di prova non disponibile: {nome}")
    modulo = importlib.util.module_from_spec(specifica)
    specifica.loader.exec_module(modulo)
    return modulo


@unittest.skipUnless(FILTRO.is_file(), "Indicare il filtro italiano con JARVIS_TEST_FILTRO_ITALIANO")
class TestVoceRisposta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        impostazioni = types.ModuleType("impostazioni")
        impostazioni.env = {}
        with patch.dict(sys.modules, {"impostazioni": impostazioni}):
            cls.voce = carica(ROOT / "voce_scelta.py", "_voce_scelta_test")
        cls.filtro = carica(FILTRO, "_filtro_italiano_test")

    def setUp(self):
        filtro = patch.object(self.voce, "_carica_filtro", return_value=self.filtro)
        filtro.start()
        self.addCleanup(filtro.stop)

    def test_le_frasi_italiane_mantengono_il_contenuto_e_non_richiedono_un_modello(self):
        casi = (
            ("La consegna è il 9 dicembre.", ("consegna", "9 dicembre")),
            ("La riunione è alle 16:30.", ("riunione", "16:30")),
            ("L'importo è di 740 euro.", ("740", "euro")),
            ("La riunione non è stata spostata.", ("non", "spostata")),
            ("Sono le 16 e quarantadue.", ("16", "42")),
        )
        for testo, frammenti in casi:
            with self.subTest(testo=testo):
                traduttore = Mock(side_effect=AssertionError("Una frase già leggibile non va riscritta"))
                esito = self.voce.prepara_testo(testo, traduttore=traduttore)
                traduttore.assert_not_called()
                for frammento in frammenti:
                    self.assertIn(frammento, esito)

    def test_numero_di_documenti_anche_nella_voce(self):
        for n in (1, 2, 55, 200):
            self.assertEqual(f"Ho trovato {n} " + ("documento." if n == 1 else "documenti."),
                             self.voce.prepara_testo(f"Ho trovato {n} file."))

    def test_alias_del_secondo_cervello_in_due_grafie(self):
        for alias in ("Volt Second Brain", "vault second brain", "Vault di Obsidian"):
            with self.subTest(alias=alias):
                traduttore = Mock(side_effect=AssertionError("L'alias noto va gestito localmente"))
                esito = self.voce.prepara_testo(
                    f"Il {alias} contiene le note sul preventivo. Il secondo cervello è lo stesso archivio.",
                    traduttore=traduttore,
                )
                traduttore.assert_not_called()
                self.assertIn("preventivo", esito.lower())
                self.assertIn("stesso archivio", esito.lower())
                self.assertNotRegex(esito.lower(), r"\b(?:volt|vault|brain|obsidian)\b")

    def test_fonti_marcatura_e_identificatori_non_vengono_detti(self):
        testo = (
            "La consegna è il *9 dicembre*.\n"
            "Può trovare **la scheda** al collegamento https://example.test/area?codice=privato123.\n"
            "Il contatto è prova_privata@example.test.\n"
            "[FONTE: https://example.test/dettagli]\n"
            "```python\nchiave = 'secret_privata123'\n```"
        )
        esito = self.voce.prepara_testo(testo)
        self.assertIn("9 dicembre", esito)
        self.assertNotRegex(esito, r"https?://|example\.test|privat[oa]123|prova_privata|\[FONTE|\*|```")

    def test_la_riscrittura_avviene_una_sola_volta_e_passa_dallo_stesso_filtro(self):
        traduttore = Mock(return_value="Il preventivo è di 740 euro. La consegna è il 9 dicembre.")
        esito = self.voce.prepara_testo(
            "Il preventivo di TechWorks è di 740 euro e la consegna è il 9 dicembre.",
            traduttore=traduttore,
        )
        traduttore.assert_called_once()
        self.assertIn("740 euro", esito)
        self.assertIn("9 dicembre", esito)
        self.assertNotIn("TechWorks", esito)

    def test_salva_le_frasi_leggibili_se_la_riscrittura_fallisce(self):
        traduttore = Mock(return_value=None)
        testo = "La riunione è domani. Il fornitore si chiama TechWorks. Il preventivo è di 740 euro."
        esito = self.voce.prepara_testo(testo, traduttore=traduttore)
        traduttore.assert_called_once()
        self.assertIn("La riunione è domani", esito)
        self.assertIn("740 euro", esito)
        self.assertNotIn("TechWorks", esito)
        self.assertNotRegex(esito, re.compile(r"non riesco a leggerla|non ho una risposta affidabile", re.I))

    def test_scarta_la_riscrittura_se_cambia_l_importo_o_la_data(self):
        testo = "Il fornitore si chiama TechWorks. Il preventivo è di 740 euro. La consegna è il 9 dicembre."
        traduttore = Mock(return_value="Il preventivo è di 900 euro. La consegna è il 19 dicembre.")
        esito = self.voce.prepara_testo(testo, traduttore=traduttore)
        traduttore.assert_called_once()
        self.assertIn("740 euro", esito)
        self.assertIn("il 9 dicembre", esito)
        self.assertNotIn("900", esito)
        self.assertNotIn("19 dicembre", esito)

    def test_scarta_la_riscrittura_che_elimina_la_negazione(self):
        testo = "Il fornitore si chiama TechWorks. La riunione non è stata spostata."
        traduttore = Mock(return_value="La riunione è stata spostata.")
        esito = self.voce.prepara_testo(testo, traduttore=traduttore)
        traduttore.assert_called_once()
        self.assertIn("non è stata spostata", esito)

    def test_il_token_del_bot_con_trattino_è_oscurato_anche_per_la_riscrittura(self):
        frammento_riservato = "123456789:ABCDEFGHIJK-LMNOPQRSTUVWXYZabcd"
        traduttore = Mock(return_value="Il collegamento è pronto.")
        esito = self.voce.prepara_testo(
            f"Il collegamento è pronto. Il token di TechWorks è {frammento_riservato}.",
            traduttore=traduttore,
        )
        self.assertIn("Il collegamento è pronto", esito)
        if traduttore.called:
            self.assertNotRegex(traduttore.call_args.args[0], r"ABCDEFGHIJK|LMNOPQRSTUVWXYZ")
        self.assertNotRegex(esito, r"ABCDEFGHIJK|LMNOPQRSTUVWXYZ")

    def test_una_riscrittura_non_validata_non_elude_il_filtro(self):
        traduttore = Mock(return_value="Sorry, here is your answer.")
        with self.assertRaises(self.voce.TestoNonPronunciabile):
            self.voce.prepara_testo("Hello Andrea, your second brain has an answer.", traduttore=traduttore)
        traduttore.assert_called_once()


if __name__ == "__main__":
    unittest.main()
