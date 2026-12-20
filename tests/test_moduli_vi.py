"""Richieste complete attraverso il server, senza servizi né clienti reali."""
import test_azienda
import server, fonti_vault
from unittest import TestCase
from unittest.mock import patch

class Moduli(TestCase):
    setUp = test_azienda.Azienda.setUp
    nota = test_azienda.Azienda.nota
    chiedi = test_azienda.Azienda.chiedi

    def test_riepilogo_e_ripresa(self):
        self.chiedi("Analisi di mercato")
        self.chiedi("gestionali per ristoranti")
        risposta=self.chiedi("A che punto siamo con l'analisi di mercato?")
        self.assertIn("gestionali",risposta)
        self.assertIn("obiettivo",risposta)
        self.assertIn("area",self.chiedi("misurare la domanda"))
        self.web.assert_not_called()

    def test_profilo_separato(self):
        self.chiedi("Analisi di mercato")
        self.chiedi("gelati")
        r,_=server.risposta_whatsapp("A che punto siamo con l'analisi di mercato?",{"_profilo_wa":"altro"})
        self.assertNotIn("gelati",r)
        self.assertIn("nessuna",r.lower())
        self.web.assert_not_called()

    def test_preventivo_consulta_guida(self):
        self.env["JARVIS_BANCA_PRIORITARIA"]="1"
        with patch.object(fonti_vault,"guida",wraps=fonti_vault.guida) as guida:
            self.chiedi("Prepara un preventivo SEO")
            self.assertTrue(any("preventivi" in a.args[1] for a in guida.call_args_list))
        self.web.assert_not_called()

    def test_non_perde_risposta(self):
        with patch.object(server.dialogo_vi,"gestisci",return_value=("  ",{"voce":"Fatto"})):
            r,e=server.risposta_pannello("Come stai?",{"locale":True})
        self.assertTrue(r.strip())
        self.assertNotIn("Fatto",str(e))
        self.assertEqual(e.get("voce",r),r)

    def test_cambio_attivita(self):
        self.chiedi("Analisi di mercato")
        r=self.chiedi("Vorrei un preventivo SEO")
        self.assertNotIn("obiettivo",r)
        self.assertIn("settore",self.chiedi("Riprendiamo l'analisi di mercato"))
        self.web.assert_not_called()

import test_preventivi_vault as pv
class Guida(TestCase):
    setUp=pv.Preventivi.setUp
    scrivi=pv.Preventivi.scrivi
    turno=pv.Preventivi.turno
    def test_struttura_da_indice(self):
        self.scrivi("CLAUDE.md","| Preventivi | `docs/struttura-preventivo-nuova.md` |")
        self.scrivi("docs/struttura-preventivo-nuova.md","| 01 | Obiettivo del progetto | Analisi |")
        r,e=self.turno(pv.DETTATURA)
        self.assertIn("Obiettivo del progetto",e["dati_pannello"]["testo"])
        self.assertIn("docs/struttura-preventivo-nuova.md",e["fonti_preventivo"])
