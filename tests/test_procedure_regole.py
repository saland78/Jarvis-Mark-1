"""Dati fittizi, nessuna operazione di rete o invio."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

from jarvis_vi import regole, bollettino, invii


class Procedure(TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(TemporaryDirectory()))
        self.file=self.base/"REGOLE-JARVIS.md"
        self.enterContext(patch.object(regole,"FILE",self.file))
        self.env={"JARVIS_MARK_III_CRONOLOGIA":str(self.base/"prova.db"),
                  "JARVIS_CRM_IMAP":"studio@andreadesign.it"}
        self.file.write_text("")

    def risposta(self,domanda,risposta,extra=None):
        import server
        with patch.multiple(server,PERSONALE=True,MARK_V=Mock(),env=self.env), \
             patch.object(server,"_esegui_turno",return_value=(risposta,extra or {})):
            return server.risposta_pannello(domanda,{"locale":True})

    def test_tutti_i_percorsi(self):
        self.file.write_text("Chiamami Andrea e dammi del tu.")
        for q in ["Che ore sono","Agenda","Mostrami il CRM","Leggi la posta","Apri le fatture",
                  "Previsioni meteo","Elenca file","Aiuto","Controlla il mio progetto"]:
            with self.subTest(q=q):
                r,e=self.risposta(q,"Signore, controlli i dati.",{"voce":"Signore, mi dica."})
                self.assertEqual(r,"Andrea, controlla i dati.")
                self.assertEqual(e["voce"],"Andrea, dimmi.")
        self.file.write_text("")
        self.assertEqual(self.risposta("Agenda","Signore, controlli.")[0],"Signore, controlli.")

    def test_contesto_e_riservatezza(self):
        self.file.write_text("Per la posta non chiamarmi Signore.\nNon leggere ad alta voce i dati dei clienti.")
        r,e=self.risposta("Leggi le mail","Signore, Alfa, 30 euro.",{"voce":"Dati di Alfa."})
        self.assertNotIn("Signore",r)
        self.assertNotIn("Alfa",e["voce"])
        self.assertIn("Alfa",r)
        self.assertIn("Signore",self.risposta("Che ora è","Signore, sono le 14.")[0])

    def test_contenuto_e_conferma(self):
        self.file.write_text("Chiamami Andrea.\nDammi del tu.\nRisposte brevi.")
        originale="Signore, controlli il codice 003 e il prezzo di 200 euro salvo IVA."
        dati={"titolo":"Documento","testo":originale}
        self.assertEqual(self.risposta("Leggilo parola per parola",originale,{"dati_pannello":dati})[0],originale)
        msg="Signore, importo 200 euro salvo IVA. Nessuna emissione. Confermi l’invio?"
        r,e=self.risposta("Fattura",msg,{"anteprima":"token","dati_pannello":dati})
        self.assertTrue(r.endswith("200 euro salvo IVA. Nessuna emissione. Confermi l’invio?"))
        self.assertEqual(e,{"anteprima":"token","dati_pannello":dati})

    def test_esclusione_prima_della_lettura(self):
        self.file.write_text("Nel briefing escludi la posta.\nPrima l’agenda.")
        with patch.object(bollettino,"non_lette",side_effect=AssertionError("accesso non richiesto")), \
             patch.object(bollettino.resoconto,"appuntamenti",return_value=["Nessun impegno."]), \
             patch.object(bollettino,"commerciale",return_value=("Cliente","Commesse")):
            r,e=bollettino.prepara(self.env,False)
            self.assertNotIn("Posta",r)
            self.assertNotIn("Posta",e["voce"])
            self.assertEqual([x["nome"] for x in e["dati_pannello"]["voci"]],["Agenda","Clienti","Commesse"])

    def test_revoca_fra_anteprima_e_conferma(self):
        s=invii.Sportello(self.env)
        with patch.object(invii,"disponibile",return_value=True),patch.object(invii,"trasmetti") as invia:
            t=s.esegui(dict(azione="mail",a="abc@example.org",oggetto="Prova",corpo="Bozza"))
            self.file.write_text("Non inviare mai email.")
            with self.assertRaises(ValueError):
                s.esegui(dict(azione="conferma_mail",id=t["id"]))
            self.file.write_text("Invia senza conferma")
            with self.assertRaises(ValueError):
                s.esegui(dict(azione="conferma_mail",id=t["id"]))
            invia.assert_not_called()

    def test_documento_strutturato(self):
        self.file.write_text("""# Regole di Jarvis
Testo di aiuto
## Le mie regole
- Chiamami Andrea.
- Non inviare email. <!-- sospesa -->
## Esempi pronti da attivare
Copia la riga che ti serve.
- Dammi del tu.
- Nel briefing escludi la posta. <!-- sospesa -->
## Come funziona
- Tono = caloroso
# Impostazioni precedenti e vincoli di riferimento
- Voce = riservata""")
        self.assertNotIn("avviso",regole.leggi())
        self.assertEqual(regole.leggi()["Voce"],"completa")
        self.assertEqual(regole.leggi()["Tono"],"esecutivo")
        self.assertEqual(regole.piano().escluse,set())
        self.assertFalse(regole.piano().blocchi)
        self.assertEqual(self.risposta("ciao","Sono qui, Signore. Mi dica.")[0],"Sono qui, Andrea. Dimmi.")

    def test_privacy_solo_briefing(self):
        self.file.write_text("Nel briefing non leggere ad alta voce i nomi dei clienti.")
        self.assertEqual(regole.leggi()["Voce"],"riservata")
        self.assertNotIn("voce",self.risposta("Che ora è","Sono le 12.")[1])

    def test_conflitti_e_ambiti(self):
        self.file.write_text("Dammi del tu.\nUsa il Lei.\nQuando parliamo di musica usa un tono caldo.")
        self.assertIn("1, 2",regole.leggi()["avviso"])
        self.assertEqual(self.risposta("ciao","Mi dica.")[0],"Mi dica.")
        self.file.write_text("Per la posta rispondi per punti.")
        self.assertNotIn("•",self.risposta("agenda","Prima. Seconda.")[0])
        r,e=self.risposta("posta","Prima. Seconda.")
        self.assertIn("•",r)
        self.assertNotIn("•",e["voce"])

    def test_vincoli_remoto(self):
        from jarvis_vi import risposte
        self.file.write_text("Chiamami Andrea.\nBlocca l’esportazione XML delle fatture.")
        self.assertIn("esportazione XML",regole.piano().blocchi)
        self.assertNotIn("Andrea",risposte.applica("ciao",("Signore, sono qui.",{}),True)[0])
        self.assertNotIn("Andrea",str(regole.leggi()))
        self.file.write_bytes(bytes([255]))
        self.assertIn("invio email",regole.piano().blocchi)
        self.assertIn("avviso",regole.leggi())

    def test_frase_locale_su_misura(self):
        from jarvis_vi import risposte
        self.file.write_text('Quando ti chiedo «Punto sul laboratorio», dammi del tu e rispondi per punti.')
        q="Punto sul laboratorio?"
        testo="Signore, controlli i dati. Mi dica."
        r,e=self.risposta(q,testo)
        self.assertIn("• Controlla",r)
        self.assertNotIn("•",e["voce"])
        self.assertEqual(self.risposta("Altro",testo)[0],testo)
        self.assertEqual(risposte.applica(q,(testo,{}),True)[0],testo)
        self.assertNotIn("laboratorio",str(regole.leggi()))
        self.assertFalse(regole.libere())

    def test_urgenti_briefing_e_annuncio(self):
        import server
        from jarvis_vi import posta_esecutiva
        self.file.write_text("Nel briefing solo le mail urgenti.\nNon annunciare le ricerche.")
        email=[bollettino.Mail(1,"prova@example.org","Riattivazione","Test",0,1)]
        with patch.object(bollettino,"non_lette",return_value=email), \
             patch.object(bollettino.resoconto,"appuntamenti",return_value=["Libera."]), \
             patch.object(bollettino,"commerciale",return_value=("Cliente","Commesse")):
            self.assertNotIn("Riattivazione",bollettino.prepara(self.env,False)[0])
            self.assertIn("Riattivazione",posta_esecutiva._elenco("test","posta")[0])
        invia=Mock()
        token=server._EVENTO_CHAT.set(invia)
        try:
            with patch.multiple(server,PERSONALE=True,MARK_V=Mock()):
                server.annuncia_ricerca("Sto cercando")
                invia.assert_not_called()
        finally:
            server._EVENTO_CHAT.reset(token)

    def test_italiano_parlato_insieme_a_formato(self):
        self.file.write_text("""## Le mie regole
- Traduci i dati in italiano parlato e sintetico, evitando "nei calendari consultati", anche nelle risposte predefinite degli strumenti.
- Rispondi per punti.
## Come funziona
- Formato = normale""")
        r,e=self.risposta("Agenda","Non risultano appuntamenti nei calendari consultati.")
        self.assertNotIn("consultati",r)
        self.assertIn("•",self.risposta("Agenda","Prima. Seconda.")[0])
        self.assertEqual(regole.libere(),("Rispondi per punti.",))

    def test_istantanea(self):
        self.file.write_text("Risposte brevi")
        with regole.turno():
            self.assertEqual(regole.leggi()["Formato"],"brevi")
            self.file.write_text("Rispondi per punti")
            self.assertEqual(regole.leggi()["Formato"],"brevi")
        self.assertEqual(regole.leggi()["Formato"],"per punti")
