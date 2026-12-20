"""Casi vocali e testuali su finti messaggi, schede e accordi. Nessun servizio esterno."""
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import tempfile
import sqlite3
import time
import test_azienda
import server, resoconto, posta_mac, crm, lettura_documenti as lettore

class Direzione(TestCase):
    nota = test_azienda.Azienda.nota
    chiedi = test_azienda.Azienda.chiedi

    def setUp(self):
        test_azienda.Azienda.setUp(self)
        self.env["JARVIS_BANCA_PRIORITARIA"]="1"
        self.db=self.env["JARVIS_MARK_III_CRONOLOGIA"]
        self.indice=self.v.parent/"MailIndex"
        with sqlite3.connect(self.indice) as c:
            c.executescript("""
            CREATE TABLE mailboxes(url);
            CREATE TABLE messages(mailbox,sender,subject,summary,date_received,deleted,read);
            CREATE TABLE labels(message_id,mailbox_id);
            CREATE TABLE addresses(address);
            CREATE TABLE subjects(subject);
            CREATE TABLE summaries(summary);
            INSERT INTO mailboxes VALUES ('imap://sim/INBOX');
            """)
        self.enterContext(patch.object(posta_mac,"_archivi",return_value=(None,self.indice)))
        self.agenda=self.enterContext(patch.object(resoconto,"appuntamenti",return_value=("Prossima riunione alle 14.",[])))
        self.crm=self.enterContext(patch.object(crm,"quadro",return_value={
            "contatti":[{"nome":"Alfa","avvisi":[{"testo":"Verificare offerta","data":"2026-01-01","oggi":True}],"lavori":[]}],
            "posta":{"stato":"ok"},"carico":{"rischi":[]},"problemi":[]}))
        self.env["JARVIS_CRM_GMAIL"]="demo@example.org"

    def mail(self,da,oggetto,corpo,letta=0):
        with sqlite3.connect(self.indice) as c:
            for tab,v in (("addresses",da),("subjects",oggetto),("summaries",corpo)):
                n=c.execute("INSERT INTO "+tab+" VALUES (?)",(v,)).lastrowid
            c.execute("INSERT INTO messages VALUES (1,?,?,?,?,0,?)",(n,n,n,time.time()-100,letta))
        return n

    def turno(self,q,**extra):
        return server.risposta_pannello(q,{"locale":True,"dettato":True,**extra})

    def test_bollettino(self):
        self.mail("noreply@example.org","Pagamento fallito","Errore durante l'addebito")
        self.mail("news@example.org","Offerta speciale","newsletter")
        for q in ("Aggiornami","Briefing","Jarvis, briefing di oggi"):
            r,e=self.turno(q)
            self.assertLessEqual(len(e["dati_pannello"]["voci"]),4)
            self.assertIn("Pagamento fallito",r)
            self.assertIn("14",r)
            self.assertIn("Alfa",r)
            self.assertNotIn("newsletter",str(e))
            self.assertNotIn("servizi disponibili",r)
        self.web.assert_not_called()

    def test_posta(self):
        self.mail("news@example.org","Newsletter","disiscriviti")
        self.mail("a@example.org","Preventivo sito","Potreste inviarmi un preventivo? TESTO DA NON LEGGERE")
        self.mail("noreply@example.org","Account bloccato","Controlli subito l'accesso.")
        self.mail("altra@example.org","Scadenza oggi","Letta",1)
        r,e=self.turno("Leggimi le mail")
        self.assertIn("Account bloccato",r)
        self.assertLess(r.index("Account bloccato"),r.index("Preventivo sito"))
        for nascosta in ("Newsletter","TESTO DA NON LEGGERE","Scadenza oggi"):
            self.assertNotIn(nascosta,str((r,e)))
        self.assertIn("risposta",r)
        r,e=self.turno("La seconda",direzione_id=e["direzione_id"])
        self.assertIn("a@example.org",r)
        self.assertIn("Azione",r)
        self.assertIn("Richiesta",r)
        r,e=self.turno("Prepara una risposta",direzione_id=e["direzione_id"])
        self.assertIn("bozza",r.lower())
        self.assertIn("preventivo",str(e).lower())
        self.assertNotIn("TESTO DA NON LEGGERE",str(e))
        self.web.assert_not_called()

    def test_posta_offline(self):
        with patch.object(posta_mac,"_archivi",side_effect=OSError):
            r,_=self.turno("Aggiornami")
            self.assertIn("non verificata",r)
            self.assertIn("14",r)
        self.web.assert_not_called()

    def cliente(self, nome="alfa", extra=""):
        self.nota(f"projects/clienti/{nome}/00-anagrafica/cliente.md",
            "ragione_sociale: Alfa Demo\npartita_iva: 01234567890\ncodice_destinatario: ABC1234\nsede_legale: Via Prova 1\n"+extra)
        self.nota(f"projects/clienti/{nome}/02-preventivi-e-accordi/accordo-demo.md",
            "stato: accettato\ncausale: Consulenza SEO\nimporto: 700 euro\npagamento: 30 giorni")

    def test_fattura(self):
        self.cliente()
        r,e=self.turno("Fattura a Alfa")
        self.assertIn("bozza",r.lower())
        self.assertIn("700",str(e))
        self.assertIn("Consulenza SEO",str(e))
        self.assertIn("Alfa Demo",str(e))
        self.assertIn("30 giorni",str(e))
        self.assertNotIn("01234567890",r)
        self.assertIn("SDI",r)
        self.assertNotIn("confermi l’invio",r.lower())
        self.assertIn("bozza",self.chiedi("Mostrami l'ultima bozza di fattura").lower())
        self.web.assert_not_called()

    def test_scarto_economico(self):
        self.cliente()
        r,e=self.turno("Fattura a Alfa per 500 euro causale Consulenza SEO")
        self.assertIn("700",r)
        self.assertIn("500",r)
        self.assertIn("discord",r.lower())
        self.assertNotIn("bozza_id",e)
        self.web.assert_not_called()

    def test_mancanti(self):
        self.nota("projects/clienti/beta/00-anagrafica/cliente.md","ragione_sociale: Beta Demo")
        r,e=self.turno("Fattura a Beta")
        for k in ("IVA","destinatario","causale","importo"):
            self.assertIn(k,r)
        self.assertNotIn("bozza_id",e)
        self.web.assert_not_called()

    def test_solo_mac(self):
        self.cliente()
        self.mail("riservato@example.org","Preventivo sito","Vorrei un preventivo")
        for q in ("Fattura a Alfa","Leggimi le mail","Aggiornami"):
            r,e=server.risposta_whatsapp(q,{"_profilo_wa":"finto"})
            self.assertNotIn("riservato@example.org",str((r,e)))
            self.assertNotIn("01234567890",str((r,e)))
            self.assertNotIn("bozza_id",e)
        self.web.assert_not_called()

    def test_documento(self):
        with patch.object(lettore,"_carica",return_value=(self.v,Path("offerta.md"),
                "Da: Società Demo\nRichiesta di preventivo per sito.\nRiga finale nascosta")):
            r,e=lettore.leggi(self.env,{"area":"vault"},"Leggimi il documento")
            self.assertNotIn("Riga finale nascosta",str((r,e)))
            self.assertIn("Azione",r)
            r,e=lettore.leggi(self.env,{"area":"vault"},"Leggimelo parola per parola")
            self.assertIn("Riga finale nascosta",str((r,e)))

    def test_analizza(self):
        import analisi_mercato as a
        import router_intenti
        self.assertEqual(router_intenti.mercato("Analizza il mercato dei gestionali").argomento,"gestionali")
        self.assertEqual(router_intenti.mercato("Analizza i competitor").argomento,"")
        self.nota("data/listino.md","Gestionali a partire da 740 euro")
        self.web.return_value=[test_azienda.fonte("Nel settore dei gestionali competono molte aziende.")]
        with patch.object(a,"agente",return_value={"fonti":[0]}) as modello:
            _,e=self.turno("Analizza il mercato dei gestionali")
        testo=e["dati_pannello"]["testo"]
        for x in ("## Minacce","## Opportunità","## Tre mosse pratiche","1. ","2. ","3. ","740"):
            self.assertIn(x,testo)
        self.assertNotIn("740",str(modello.call_args_list)+str(self.web.call_args_list))

    def test_compiti(self):
        self.chiedi("Crea un compito nel vault Verificare le immagini")
        self.assertIn("Verificare le immagini",self.chiedi("Briefing"))

    def test_nota(self):
        self.chiedi("Crea una nota Demo nel vault con testo Richiesta di preventivo sito. Parte finale privata.")
        r=self.chiedi("Leggimi la nota Demo nel vault")
        self.assertIn("Azione",r)
        self.assertNotIn("Parte finale privata",r)
        self.assertIn("Parte finale privata",self.chiedi("Leggimi la nota Demo nel vault parola per parola"))

    def test_fatture_distinte(self):
        self.cliente()
        _,e=self.turno("Fattura a Alfa per 700 euro")
        self.assertIn("bozza_id",e)
        self.assertEqual(self.turno("Fattura a Alfa")[1]["bozza_id"],e["bozza_id"])
        self.nota("projects/clienti/alfa/02-preventivi-e-accordi/altro.md",
            "stato: firmato\ncausale: Consulenza CRM\nimporto: 200 euro\npagamento: 15 giorni")
        self.assertNotIn("bozza_id",self.turno("Fattura a Alfa")[1])
        self.assertIn("bozza_id",self.turno("Fattura a Alfa causale Consulenza CRM")[1])
        self.assertNotIn("bozza_id",self.turno("Fattura a Alfa per -200 euro")[1])
        self.assertNotIn("bozza_id",self.turno("Fattura a Alfa per 0 euro")[1])
        self.assertNotIn("bozza_id",self.turno("Fattura a Alf")[1])
        self.assertNotIn("bozza_id",self.turno("Fattura a Alfa e inviala")[1])

    def test_mail_originale_locale_e_consumo(self):
        from email.message import EmailMessage
        from email.utils import formatdate
        from jarvis_vi import posta_esecutiva
        i=self.mail("studio@example.org","Preventivo","Può inviare un preventivo?")
        radice=self.v.parent/"V10"
        indice=radice/"MailData"/"Envelope Index"
        indice.parent.mkdir(parents=True)
        self.indice.rename(indice)
        msg=EmailMessage()
        msg["From"]="studio@example.org"
        msg["Subject"]="Preventivo"
        msg["Date"]=formatdate(time.time()-100)
        msg.set_content("Testo integrale riservato")
        percorso=radice/"Account"/"Messages"/f"{i}.emlx"
        percorso.parent.mkdir(parents=True)
        def salva():
            contenuto=msg.as_bytes()
            percorso.write_bytes(str(len(contenuto)).encode()+bytes([10])+contenuto)
        salva()
        with patch.object(posta_mac,"_archivi",return_value=(None,indice)):
            _,e=self.turno("Leggimi le mail")
            t=e["direzione_id"]
            r,e=self.turno("La prima",direzione_id=t)
            self.assertNotIn("Testo integrale",str((r,e)))
            self.assertNotIn(t,posta_esecutiva._SESSIONI)
            r,e=self.turno("Leggimela parola per parola",direzione_id=e["direzione_id"])
            self.assertIn("Testo integrale riservato",r)
            msg.replace_header("From","altra@example.org")
            salva()
            r,e=self.turno("Leggimela parola per parola",direzione_id=e["direzione_id"])
            self.assertNotIn("Testo integrale riservato",str((r,e)))
            self.assertNotIn(b"Testo integrale riservato",Path(self.db).read_bytes())
        self.web.assert_not_called()

    def test_cambio_destinatario(self):
        self.mail("studio@example.org","Preventivo","Vorrei un preventivo")
        _,e=self.turno("Leggimi le mail")
        r,e=self.turno("Prepara una risposta a un altro cliente",direzione_id=e["direzione_id"])
        self.assertNotIn("studio@example.org",str((r,e)))

    def test_accordo_scaduto(self):
        self.cliente()
        p=self.v/"projects/clienti/alfa/02-preventivi-e-accordi/accordo-demo.md"
        p.write_text(p.read_text()+"\nscadenza: 2020-01-01")
        self.assertNotIn("bozza_id",self.turno("Fattura a Alfa")[1])

    def test_fascicolo_locale(self):
        for anno in (2024,2025):
            self.nota(f"projects/clienti/Rosa Bianchi/Preventivo {anno}.md",
                       "Da: Studio Demo\nPreventivo per sito web.\nParte finale privata")
        self.turno("Mi recuperi lo storico dei preventivi di Rosa Bianchi?")
        self.turno("Quello del 2024 per favore")
        r,e=self.turno("Leggimelo")
        self.assertIn("Azione",r)
        self.assertNotIn("Parte finale privata",str((r,e)))
        r,e=self.turno("Leggimelo parola per parola")
        self.assertIn("Parte finale privata",r)

    def test_anteprima_invalidata(self):
        token=self.turno("Preferisco risposte brevi")[1]["direzione_id"]
        self.turno("Briefing",direzione_id=token)
        r,_=self.turno("Confermo la preferenza",direzione_id=token)
        self.assertNotIn("salvata",r)
        self.web.assert_not_called()

    def test_filtri_marketing(self):
        from jarvis_vi.sintesi import priorita
        for da,oggetto in (("newsletter","La tua offerta è scaduta"),("info","Conferma la tua iscrizione"),
            ("promo","Il tuo ordine è in arrivo"),("newsletter","Dominio scaduto, acquista ora")):
            with self.subTest(oggetto=oggetto):
                self.assertIsNone(priorita(da+"@shop.example",oggetto,""))
        for oggetto in ("Dominio scaduto","Pagamento non riuscito","Accesso sospetto"):
            self.assertEqual(priorita("noreply@example.org",oggetto,""),0)

    def test_validita_accordi(self):
        from datetime import date
        anno=date.today().year
        for nome,inizio,fine in (("omega",anno-2,anno-1),("sigma",anno+1,anno+2),("theta",anno,"non nota"),("alfa",anno-1,anno-1)):
            self.cliente(nome)
            base=self.v/"projects/clienti"/nome/"02-preventivi-e-accordi"
            p=base/"accordo-demo.md"
            originale=p.read_text()
            p.write_text(originale+f"\nValido dal: {inizio}-01-01\nValido fino al: {fine}-12-31")
            with self.subTest(nome=nome):
                self.assertNotIn("bozza_id",self.turno("Fattura a "+nome)[1])
        (base/"vigente.md").write_text(originale.replace("700","1200")+f"\nValido dal: {anno}-01-01\nValido fino al: {anno}-12-31")
        self.assertIn("1.200,00 euro",self.turno("Fattura a Alfa")[0])

    def test_listino_e_bozza(self):
        self.assertNotIn("accordo vigente",self.chiedi("Aggiorna il listino nel vault"))
        self.chiedi("Prepara un preventivo per Bottega per consulenza a 250 euro al mese per 3 mesi")
        self.assertNotIn("accordo vigente",self.chiedi("Cambia il prezzo a 800 euro"))
        self.assertIn("Nessuna modifica",self.chiedi("Cambia il prezzo dell'accordo di Alfa a 600 euro"))

    def test_identita(self):
        self.assertIn("AndreaDesign",self.chiedi("Chi sei?"))

    def test_documento_cartella(self):
        area=self.v.parent/"lavoro"
        area.mkdir()
        (area/"promemoria-demo.md").write_text("Da: Studio Demo\nRichiesta preventivo sito.\nRiga privata finale.")
        self.env["JARVIS_AREA_LETTURA"]=str(area)
        r,e=self.turno("Leggi il documento promemoria-demo.md")
        self.assertIn("Azione",r)
        self.assertNotIn("Riga privata finale",str(e))
        r,e=self.turno("Leggi il documento promemoria-demo.md parola per parola")
        self.assertIn("Riga privata finale",r)

    def test_voce_italiana(self):
        import voce_scelta
        self.cliente()
        self.mail("noreply@example.org","Account bloccato","Controlli subito l'accesso.")
        self.mail("studio@example.org","Preventivo sito","Potreste inviarmi un preventivo?")
        for q,parola in (("Chi sei?","direttore"),("Fattura a Alfa","700"),("Briefing","14"),
                         ("Leggimi le mail","risposta"),("Invia la fattura allo SDI","invio")):
            with self.subTest(q=q):
                r,e=self.turno(q)
                letta=voce_scelta.lettura_mac(e.get("voce") or r)
                self.assertIn(parola,letta.lower())
                self.assertNotIn("Non posso leggerla",letta)
        with patch.object(posta_mac,"_archivi",side_effect=OSError):
            r,e=self.turno("Aggiornami")
            self.assertIn("non verificata",voce_scelta.lettura_mac(e.get("voce") or r))

    def test_no_invio(self):
        for frase in ("Invia la fattura allo SDI","Invia la mail al cliente"):
            r,_=self.turno(frase)
            self.assertIn("invio",r.lower())
            self.assertNotIn("inviata",r.lower())
        self.web.assert_not_called()
