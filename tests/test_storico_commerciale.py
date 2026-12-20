import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import commerciale
import crm_fonti
import sviluppo_clienti


class Storico(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.root / "data"
        self.data.mkdir()

    def test_piu_registri(self):
        testo = "| Cliente | Importo | Incassato |\n| [[cliente-prova]], [[progetto-demo]] | € 1.700,00 | no |\n"
        for anno in ("2024", "2026", "2026-copia"):
            (self.data / f"fatturato-{anno}.md").write_text(testo)
        (self.data / "fatturato-2025.md").symlink_to(self.data / "fatturato-2024.md")
        c = dict(nota="cliente-prova")
        crm_fonti.importi_storici(self.root, [c])
        self.assertEqual([x["anno"] for x in c["storico"]], [2026, 2024])
        self.assertEqual(c["storico"][1]["fonte"], "fatturato-2024")
        self.assertNotIn("incassato", c["storico"][0])

    def test_vault_o_posta_irraggiungibile_arrestano_ricerca(self):
        env = {"JARVIS_VAULT_LETTURA": str(self.root)}
        for fonte in ["commerciale.archivio_note.note", "commerciale.storico"]:
            with (
                patch("commerciale.storico", return_value=set()),
                patch(fonte, side_effect=OSError),
                patch("commerciale.fonti.cerca", side_effect=AssertionError),
                patch("sviluppo_clienti._siti", side_effect=AssertionError),
            ):
                self.assertIn(
                    "sospesa",
                    commerciale.cerca("trovami nuovi clienti tra i ristoranti a modena", env, Mock(), True)[
                        0
                    ],
                )
                self.assertIn(
                    "sospesa",
                    sviluppo_clienti.esegui(
                        sviluppo_clienti.Incarico("hotel", "Modena", 2, True, False), env, True, "", Mock()
                    )[0],
                )

    def test_riferimenti_ambigui(self):
        riga = "| [[cliente-prova]], [[progetto-demo]] | € 1.700,00 | no |\n"
        (self.data / "fatturato-2025.md").write_text(
            "| Cliente | Importo | Incassato |\n" + riga * 2 + riga.replace("no |", "si |")
        )
        contatti = [dict(nota="cliente-prova") for _ in range(2)]
        crm_fonti.importi_storici(self.root, contatti)
        self.assertFalse(any(c.get("storico") for c in contatti))
        crm_fonti.importi_storici(self.root, contatti[:1])
        self.assertEqual(len(contatti[0]["storico"]), 2)
