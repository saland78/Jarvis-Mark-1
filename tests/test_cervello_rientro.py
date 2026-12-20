from unittest import TestCase
import server, test_azienda, vi_correzioni
from memoria_progetti import MemoriaProgetti
from jarvis_vi import operativita

class Rientro(TestCase):
    setUp = test_azienda.Azienda.setUp
    nota = test_azienda.Azienda.nota
    chiedi = test_azienda.Azienda.chiedi

    def turno(self, testo, token=None):
        return server.risposta_pannello(testo, {"locale":True,"direzione_id":token})

    def test_non_salvare_consuma_la_correzione(self):
        for frase in ("non salvare", "non mandarla","non mi hai capito","preferisco risposte brevi"):
            with self.subTest(testo=frase):
                _,e = self.turno("Correzione, quando dico vetrina intendo sito aziendale")
                token = e["direzione_id"]
                self.turno(frase, token)
                self.assertNotIn("ho salvato", self.turno("sì",token)[0])
                self.assertEqual(vi_correzioni.elenco(self.env["JARVIS_MARK_III_CRONOLOGIA"]), [])

    def test_metodo(self):
        for c in ("come si fa a pubblicare un libro su kdp","come posso salvare un file in pdf",
                  "come potrei modificare il file robots txt","come posso pubblicare un articolo su wordpress",
                  "chiamami domani alle 10","chiamami tra un ora"):
            for d in ({"locale": True},{"canale":"whatsapp"}):
                with self.subTest(c=c,d=d):
                    self.assertIsNone(operativita.valuta({},None,"test",c,c,d))

    def test_progetto(self):
        memoria=MemoriaProgetti(self.env["JARVIS_MARK_III_CRONOLOGIA"])
        memoria.gestisci_comando("Lavora sul progetto Alfa fittizio",None)
        self.chiedi("Analisi di mercato")
        self.chiedi("Vorrei un preventivo SEO")
        self.assertIsNone(operativita.valuta(self.env, memoria.destinazione,
            server.vi_dialoghi.apri(memoria.destinazione,{}),"Riprendiamo il lavoro","riprendiamo il lavoro",{"locale":True}))
        self.assertEqual(memoria.attivo()["nome"],"Alfa fittizio")

    def test_spazi_progetto(self):
        memoria=MemoriaProgetti(self.env["JARVIS_MARK_III_CRONOLOGIA"])
        memoria.gestisci_comando("Lavora sul progetto Alfa fittizio",None)
        _,e=self.turno("Preferisco risposte per punti")
        self.chiedi("Analisi di mercato")
        memoria.gestisci_comando("Lavora sul progetto Beta fittizio",None)
        self.assertNotIn("salvata", self.turno("Confermo la preferenza",e["direzione_id"])[0])
        self.assertIn("nessuna",self.chiedi("Mostrami le mie preferenze di risposta"))
        self.assertIn("nessuna",self.chiedi("A che punto siamo con l'analisi di mercato?"))
        memoria.gestisci_comando("Riprendi il progetto Alfa fittizio",None)
        self.assertIn("settore",self.chiedi("A che punto siamo con l'analisi di mercato?"))

    def test_stato_mark(self):
        r,e=self.turno("Stato Mark")
        self.assertIn("sei livelli",r)
        self.assertIn("preferenze",e["dati_pannello"]["testo"])
        self.assertNotIn("Mark VI",str(e))

    def test_info_versione(self):
        r,e=self.turno("Stato Mark VI")
        self.assertIn("sei livelli",r)
        self.assertEqual(r.casefold().count("signore"),1)
        self.assertIn("preferenze",e["dati_pannello"]["testo"])

