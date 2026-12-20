from unittest import TestCase
from unittest.mock import patch
import test_azienda, server
from jarvis_vi import operativita

class Linguaggio(TestCase):
    setUp = test_azienda.Azienda.setUp
    nota = test_azienda.Azienda.nota
    chiedi = test_azienda.Azienda.chiedi

    def test_domanda_creativa(self):
        for c in ("come posso scrivere una canzone","come posso pubblicare un libro", "come posso salvare una pianta"):
            with self.subTest(c=c):
                self.assertIsNone(operativita.valuta({},None,"solo test",c,c,{}))

    def test_incremento_espresso(self):
        r=self.chiedi("Vorrei aumentare il mio fatturato di 1200 euro al mese")
        self.assertIn("medio",r)
        self.assertIn("3 progetti",self.chiedi("400 euro a progetto"))
        self.assertIn("1 progetto", self.chiedi("Correggo, 1200 euro a progetto"))
        self.assertNotIn("servirebbero 1 progetto",self.chiedi("Riprendiamo il piano di crescita"))
        self.web.assert_not_called()

    def test_due_importi(self):
        r=self.chiedi("Voglio aumentare il fatturato di 1500 euro al mese con 500 euro a progetto")
        self.assertIn("3 progetti",r)
        self.assertIn("1.500",r)
        self.web.assert_not_called()

    def test_non_perde_contesto(self):
        self.chiedi("Analisi di mercato")
        self.chiedi("Vorrei aumentare il mio fatturato")
        for testo in ("150000 euro","50.000 euro","2500000 euro"):
            self.assertNotIn("medio",self.chiedi(testo))
        self.assertIn("medio", self.chiedi("2000 euro"))
        self.assertIn("settore",self.chiedi("riprendiamo l'analisi di mercato"))
        self.web.assert_not_called()

    def test_altre_forme(self):
        self.chiedi("Analisi di mercato")
        for c in ("Ho avuto una pessima giornata, non voglio consigli","Vorrei solo parlare, niente consigli"):
            self.assertIn("ascolto",self.chiedi(c))
        for c in ("Ho mezz'ora libera, come mi organizzo?", "Ho trenta minuti, come mi organizzo?"):
            self.assertIn("30 minuti",self.chiedi(c))
        self.assertIn("settore",self.chiedi("riprendiamo l'analisi di mercato"))
        self.web.assert_not_called()

    def test_confronto_sospeso(self):
        self.chiedi("Devo scegliere tra due progetti")
        self.chiedi("Analisi di mercato")
        self.assertIn("ore",self.chiedi("Riprendiamo il confronto progetti"))
        self.assertIn("60 euro",self.chiedi("Il primo 600 euro in 10 ore, il secondo 800 euro in 20 ore"))

    def test_priorita_cambio(self):
        self.chiedi("Voglio aumentare il fatturato")
        r=self.chiedi("Ho 30 minuti come mi organizzo?")
        self.assertIn("30 minuti",r)
        self.assertIn("mese",self.chiedi("riprendiamo il piano di crescita"))
        self.assertIn("30 minuti",self.chiedi("riprendiamo il piano del tempo"))
        self.web.assert_not_called()

