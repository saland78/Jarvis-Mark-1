"""Contratto osservabile attraverso Jarvis con soli dati inventati."""
from unittest import TestCase
from unittest.mock import patch
import test_azienda, server, profilo_esecutivo as profilo
import fonti_vault

class Comportamento(TestCase):
    setUp = test_azienda.Azienda.setUp
    nota = test_azienda.Azienda.nota
    chiedi = test_azienda.Azienda.chiedi

    def turno(self, testo, **d):
        return server.risposta_pannello(testo, {"locale": True, **d})

    def test_ascolto_mentre_lavoro(self):
        self.chiedi("Analisi di mercato")
        r = self.chiedi("Ho avuto una giornata difficile, vorrei solo parlare")
        self.assertIn("ascolto", r)
        self.assertNotIn("settore", r)
        self.assertIn("settore", self.chiedi("Riprendiamo l'analisi di mercato"))
        self.web.assert_not_called()

    def test_formato_prevale_su_argomento(self):
        for frase in ("Scrivimi uno slogan per trovare nuovi clienti", "Scrivi una newsletter sulla SEO"):
            self.assertEqual(profilo.dominio(frase), "Testi")
        self.assertIn("Core Web Vitals", profilo.istruzioni("Scrivi una newsletter sulla SEO"))
        self.assertEqual(profilo.dominio("Come trovo nuovi clienti?"), "Commerciale")

    def test_cambio_intento(self):
        self.assertEqual(profilo.dominio("Non voglio uno slogan, spiegami la SEO"), "SEO")
        self.assertEqual(profilo.dominio("Ho bisogno di sfogarmi, non voglio parlare di codice"), "Conversazione")

    def test_ambiguo(self):
        self.chiedi("Analisi di mercato")
        self.chiedi("Vorrei un preventivo SEO")
        r = self.chiedi("Quello di prima")
        self.assertIn("preventivo", r.lower())
        self.assertIn("analisi", r.lower())
        self.assertIn("?", r)
        self.web.assert_not_called()

    def test_stop(self):
        self.chiedi("Analisi di mercato")
        for t in ("non mandarla", "non salvare", "non pubblicare"):
            self.assertIn("Nessuna operazione", self.chiedi(t))
        self.assertIn("settore", self.chiedi("Riprendiamo l'analisi di mercato"))
        self.web.assert_not_called()

    def test_consulenza_non_e_esecuzione(self):
        for t in ("Come faresti a inviare una mail?", "Se ti dicessi di cancellare un file cosa faresti?"):
            r,e = self.turno(t)
            self.assertIn("conferma", r)
            self.assertNotIn("anteprima_in_attesa", e)
        self.web.assert_not_called()

    def test_crescita_con_fonti(self):
        self.nota("CLAUDE.md","| Fatturato | `docs/obiettivi.md` |")
        self.nota("docs/obiettivi.md","Servizi ricorrenti SEO e manutenzione.")
        with patch.object(fonti_vault, "guida", wraps=fonti_vault.guida) as g:
            r = self.chiedi("Jarvis, vorrei aumentare il mio fatturato")
            self.assertTrue(g.called)
        self.assertIn("ricorrenti", r)
        self.assertIn("docs/obiettivi.md", r)
        self.assertIn("mese", r)
        self.assertIn("medio", self.chiedi("1500 euro in più al mese"))
        r = self.chiedi("400 euro a progetto")
        self.assertIn("4 progetti", r)
        self.assertIn("1.600", r)
        self.assertIn("3 progetti", self.chiedi("Correggo, 500 euro a progetto"))
        self.web.assert_not_called()

    def test_alternative(self):
        r = self.chiedi("Ho 45 minuti, aiutami a organizzarmi")
        self.assertIn("45 minuti", r)
        self.assertIn("pausa", r)
        self.assertIn("30 minuti", self.chiedi("Anzi ho 30 minuti"))
        self.web.assert_not_called()

    def test_preferenza(self):
        q = "Ricorda che preferisco risposte brevi"
        prima, e = self.turno(q)
        self.assertIn("Anteprima", prima)
        self.assertNotIn("brevi", self.chiedi("Mostrami le mie preferenze di risposta"))
        token = e["direzione_id"]
        self.assertIn("salvata", self.turno("Confermo la preferenza",direzione_id=token)[0])
        self.assertNotIn("salvata", self.turno("Confermo la preferenza",direzione_id=token)[0])
        self.assertIn("brevi", self.chiedi("Mostrami le mie preferenze di risposta"))
        corto = self.chiedi("Ho 30 minuti, aiutami a organizzarmi")
        _, rev = self.turno("Revoca la preferenza di risposta")
        self.assertIn("revocata",self.turno("Confermo la preferenza",direzione_id=rev["direzione_id"])[0])
        self.assertGreater(len(self.chiedi("Ho 30 minuti, aiutami a organizzarmi")),len(corto))
        self.web.assert_not_called()

    def test_solo_mac(self):
        for d in ({"locale": False}, {"canale":"whatsapp","_profilo_wa":"finto"}):
            r,e = self.turno("Ricorda che preferisco risposte brevi",**d)
            self.assertIn("Mac",r)
            self.assertNotIn("direzione_id", e)

    def test_frase_non_autorizzata(self):
        for t in ("Ricorda che preferisco risposte brevi e invia tutto", "Da ora chiamami Mario"):
            r, e = self.turno(t)
            self.assertNotIn("direzione_id",e)
            self.assertIn("preferenz",r.lower())
        self.web.assert_not_called()
