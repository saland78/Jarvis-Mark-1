"""Verifica della coda reale con destinatario fittizio e trasporto simulato."""
from pathlib import Path
import time
from unittest import TestCase
from unittest.mock import patch
import canale_whatsapp as wa
import test_filo_whatsapp as filo
import vi_ripresa
from archivio_locale import connessione
from jarvis_vi import conferma_whatsapp as conferma


class Personale(TestCase):
    def setUp(self):
        f = self.f = filo.Filo()
        self.addCleanup(f.doCleanups)
        f.setUp()
        vault = Path(f.db).parent / "vault"
        vault.mkdir()
        (vault / "CLAUDE.md").write_text("# Studio fittizio")
        f.env.update(JARVIS_VAULT_LETTURA=str(vault), JARVIS_OBSIDIAN_VAULT=str(vault),
                     JARVIS_BANCA_PRIORITARIA="1")
        self.profili = {
            "destinatario": dict(numero=f.cfg["numero"]),
            "whatsapp": f.cfg,
            "risposte-personali": dict(attive=True, profilo=vi_ripresa.impronta(f.cfg["mittente"], f.cfg["numero"])),
        }
        self.enterContext(patch.object(conferma.profili, "leggi", side_effect=self.profili.get))
        self.chiedi = self.enterContext(patch.object(conferma, "chiedi", return_value=False))
        self.cfg = dict(f.cfg, ultimo_ingresso=time.time()-1)

    def test_chat_italiana_senza_anteprime(self):
        t = self.f.turno
        t("ciao jarvis")
        self.assertIn("Sono qui", t("Ciao Mark"))
        t("Ok")
        self.assertIn("saluto", t("Sto aspettando"))
        self.assertIn("Briefing", t("Stato Mark"))
        t("Ok")
        self.assertIn("comandi", t("Sto aspettando"))
        self.chiedi.assert_not_called()
        self.f.web.assert_not_called()
        self.assertEqual(self.f.stato(), [])

    def test_nessun_contesto_non_consegnato(self):
        self.f.turno("Ciao Mark", rifiuto=True)
        self.assertNotIn("saluto", self.f.turno("Sto aspettando"))

    def test_saluto_con_domanda(self):
        self.assertIn("Bene, grazie", self.f.turno("Ciao Mark, come stai?"))
        self.chiedi.assert_not_called()

    def test_scadenza(self):
        self.f.turno("Ciao Mark!")
        with connessione(self.f.db, ()) as c:
            c.execute("UPDATE vi_passaggio_wa SET istante=1")
        self.assertNotIn("saluto", self.f.turno("Sto aspettando"))

    def test_sollecito_non_diventa_un_settore(self):
        t = self.f.turno
        self.assertIn("settore", t("Analisi di mercato"))
        t("Ciao Mark")
        t("Ok")
        self.assertIn("settore", t("Sto aspettando"))
        self.assertIn("obiettivo", t("Gestionali per ristoranti"))
        self.chiedi.assert_not_called()

    def test_vocale_personale(self):
        self.f.api.side_effect = [{"id":"audio"}, {"messages":[{"id":"risposta"}]}]
        with patch.object(wa, "opus", return_value=b"OggSOpusHead"):
            esito = wa.invia("Frase", False, self.cfg, vocale=True, risposta_a=self.cfg["numero"])
        self.assertEqual(esito, "accettato vocale")
        self.chiedi.assert_not_called()
        self.assertEqual([x.args[1] for x in self.f.api.call_args_list], ["/media","/messages"])

    def test_invii_non_richiesti_e_profilo_spento(self):
        self.assertEqual(wa.invia("Avviso", True, self.cfg), "annullato")
        self.profili["risposte-personali"]["attive"] = False
        self.assertEqual(wa.invia("Prova", True, self.cfg, risposta_a=self.cfg["numero"]), "annullato")
        self.assertEqual(self.chiedi.call_count, 2)
        self.f.api.assert_not_called()

    def test_origine_e_profilo_diversi(self):
        for origine in ("987654321", True, ""):
            self.assertEqual(wa.invia("Prova", True, self.cfg, risposta_a=origine), "scartato")
        self.profili["risposte-personali"]["profilo"] = "diverso"
        self.assertEqual(wa.invia("Prova", True, self.cfg, risposta_a=self.cfg["numero"]), "scartato")
        self.chiedi.assert_not_called()
        self.f.api.assert_not_called()

    def test_revoca_durante_upload(self):
        def revoca(*args):
            self.profili["risposte-personali"]["attive"] = False
            return "audio"
        with patch.object(wa, "opus", return_value=b"OggSOpusHead"), patch.object(wa, "_carica", side_effect=revoca):
            self.assertEqual(wa.invia("Prova", False, self.cfg, vocale=True, risposta_a=self.cfg["numero"]), "scartato")
        self.f.api.assert_not_called()
