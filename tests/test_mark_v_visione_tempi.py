"""Analisi del diff: tempo concesso al modello locale."""

import unittest
from unittest.mock import patch


class AnalisiDiff(unittest.TestCase):
    def test_tempo_sufficiente_per_il_modello_locale(self):
        # Collaudo del 15 dicembre: 38 s riuscito, 40 s scaduto con qwen3:4b sul Mac Intel.
        import mark_v_visione
        with patch.object(mark_v_visione.ollama_locale, "modello_installato", return_value=True), \
                patch.object(mark_v_visione.ollama_locale, "_richiedi",
                             return_value={"message": {"content": "ok"}}) as richiesta:
            mark_v_visione.analizza_diff("diff", "qwen3:4b")
        self.assertGreaterEqual(richiesta.call_args.kwargs["timeout"], 90)


if __name__ == "__main__":
    unittest.main()
