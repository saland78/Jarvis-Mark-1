from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from jarvis_vi import regole,risposte

class RegistroItaliano(TestCase):
    def setUp(self):
        self.p=Path(self.enterContext(TemporaryDirectory()))/"r.md"
        self.enterContext(patch.object(regole,"FILE",self.p))
        self.p.write_text("")

    def test_regolazioni(self):
        self.p.write_text("Ironia = 75\nFranchezza = 90\nProfilo = mentore\nParla più lentamente.")
        self.assertEqual(regole.leggi()["Profilo"],"mentore")
        self.assertLess(risposte.browser()["ritmo"],1)
        self.assertFalse(regole.libere())

    def test_tatto(self):
        from jarvis_vi import registro
        self.assertIn("Niente ironia",registro.guida("Non funziona ancora"))
        self.assertIn("Niente ironia",registro.guida("Fattura al cliente"))
        self.assertIn("ironia sottile",registro.guida("Ciao"))
        self.p.write_text("Niente ironia.")
        self.assertIn("Niente ironia",registro.guida("Ciao"))

    def test_conflitto(self):
        self.p.write_text("Ironia = 80\nIronia = 0\nFranchezza = 101")
        self.assertIn("1, 2, 3",regole.leggi()["avviso"])
        self.assertEqual(regole.leggi()["Ironia"],"0")

    def test_vocale(self):
        from jarvis_vi import registro
        for dato in ("Posta. esempio@example.org","Posta. https://example.org","Posta. ID 12345678"):
            self.assertEqual(registro.pronuncia(dato,"Dati a schermo."),"Dati a schermo.")
        self.assertEqual(registro.pronuncia("Agenda. Oggi resta un appuntamento.","Dati a schermo."),"Oggi resta un appuntamento.")

    def test_saluto(self):
        self.p.write_text("Niente ironia.")
        s="Bene, grazie, Signore. Il tè è rimasto virtuale, purtroppo. E Lei, come sta?"
        r,e=risposte.applica("Come stai?",(s,{"voce":s}))
        self.assertNotIn("tè",r+e["voce"])
        self.assertIn("tè",risposte.applica("Leggilo per intero",(s,{}))[0])

    def test_franco(self):
        from jarvis_vi import registro
        with patch.object(registro.time,"monotonic",return_value=10) as clock:
            registro.comando("attiva la modalita franca")
            self.assertIn("obiezione",registro.guida("Ciao",locale=True))
            self.assertNotIn("obiezione",registro.guida("Ciao"))
            clock.return_value=131
            self.assertNotIn("obiezione",registro.guida("Ciao",locale=True))
