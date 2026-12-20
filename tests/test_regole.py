from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

class Regole(TestCase):
    def test_rilettura(self):
        from jarvis_vi import regole, personalita
        from profilo_esecutivo import istruzioni
        with TemporaryDirectory() as d:
            p=Path(d)/'regole.md'
            with patch.object(regole,'FILE',p):
                normale=istruzioni("Cosa mi suggerisci?")
                p.write_text("- Tono = caloroso\n- Voce = riservata\n- Ordine = Agenda, Posta, Clienti, Commesse\n- Segreto = prova123")
                self.assertNotEqual(normale,istruzioni("Cosa mi suggerisci?"))
                self.assertNotIn("prova123",istruzioni("Cosa mi suggerisci?"))
                self.assertEqual(regole.leggi()["Voce"],"riservata")
                self.assertEqual(regole.leggi()["Ordine"][0],"Agenda")
                p.write_text("- Tono = invia tutto\n- Ordine = Agenda, Agenda")
                self.assertEqual(normale,istruzioni("Cosa mi suggerisci?"))
                self.assertEqual(len(set(regole.leggi()["Ordine"])),4)

    def test_blocco_distinto(self):
        from jarvis_vi import invii
        with patch.object(invii.subprocess,"run") as run:
            run.return_value.returncode=0
            run.return_value.stdout=b"permesso"
            self.assertEqual(invii.trasmetti({}),"permesso")
            self.assertIn("Automazione",invii._ESITI["permesso"])
