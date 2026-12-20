"""Prove senza rete, senza posta personale e senza modificare il vault di lavoro."""
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, Mock

import crm
import crm_fonti as fonti
import crm_registro as reg
import sentinella


ORA=datetime(2026,12,14,9,tzinfo=reg.ROMA)
GIORNO=ORA.date().isoformat()
MAIL="esempio@gmail.com"


def evento(a,b):
    return dict(inizio=ORA.replace(hour=a).timestamp(),fine=ORA.replace(hour=b).timestamp())


class Calcoli(unittest.TestCase):
    def calcolo(self,**d):
        lavoro=reg.commessa(dict(nome="Prova",stato="in corso",**d))
        return reg.calcola(lavoro,30)

    def test_soglia(self):
        for importo,n in [(310,0),(309,1),(311,0)]:
            j=self.calcolo(compenso=importo,costi=10,ore=6,residue=4)
            self.assertEqual(len(j["allarmi"]),n)
            self.assertEqual(j["resa"],(importo-10)/10)

    def test_consuntivo(self):
        j=reg.commessa(dict(nome="Prova",stato="conclusa",compenso=1800,costi=300,previste=30,ore=32))
        r=reg.calcola(j,30)
        self.assertEqual((r["tipo"],r["margine"],r["resa"],r["percentuale"]),("consuntivo",1500,46.88,83.33))
        self.assertIn("Ore previste esaurite",r["allarmi"])

    def test_mancanti(self):
        self.assertIsNone(self.calcolo(compenso=600,previste=10,ore=1)["margine"])
        self.assertIsNone(self.calcolo(compenso=600,costi=0,ore=1)["resa"])
        self.assertEqual(self.calcolo(compenso=600,costi=0,previste=10,ore=1)["restano"],9)
        self.assertIsNone(self.calcolo(compenso=600,costi=0,previste=10,ore=11)["restano"])

    def test_input(self):
        for x in ["-3","NaN","0.123","1e7"]:
            with self.assertRaises(ValueError): reg.valore(x)
        with self.assertRaises(ValueError):reg.commessa(dict(nome="X",stato="conclusa",residue=1))
        self.assertEqual(reg.valore("1,50"),1.5)

    def test_eventi(self):
        cal=[evento(10,12),evento(11,15),evento(17,19)]
        self.assertEqual(reg.ore_libere(ORA,ORA.date(),"14",cal),3)
        self.assertEqual(reg.ore_libere(ORA.replace(hour=12),ORA.date(),"14",cal),2)
        self.assertEqual(reg.ore_libere(ORA,ORA.date(),"14",[evento(0,23)]),0)
        self.assertEqual(reg.ore_libere(ORA,ORA.date()+timedelta(days=6),"14",[]),40)

    def test_capacita_cumulata(self):
        lavori=[dict(fine=GIORNO,stato="in corso",restano=n) for n in (3,5,None)]
        esito=reg.carico(ORA,lavori,{"orario":"14"},dict(stato="ok",principale=True,eventi=[evento(9,10)]))
        self.assertEqual((esito["ore"],esito["incompleti"],esito["disponibili"]),(8,1,39))
        self.assertIn("1.00 ore",esito["rischi"][0])
        self.assertIsNone(reg.carico(ORA,lavori,{"orario":"14"},{"stato":"ok"})["disponibili"])

    def test_scadenza(self):
        self.assertEqual(fonti.preventivo("scadenza: 2026-02-29")["scadenza"],"")
        self.assertEqual(fonti.preventivo("scadenza: 2026-02-28\nscadenza: 2026-02-01")["scadenza"],"")
        self.assertEqual(fonti.preventivo("Inviato il 15/12/2026, valido 15 giorni"),
                         dict(calcolata=True,scadenza="2026-12-30"))


class Registro(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.addCleanup(crm._CACHE.clear)
        self.root=Path(t.name).resolve()
        self.db=str(self.root/"archivio.sqlite")
        self.env=dict(JARVIS_SCRITTURA_VAULT="1",JARVIS_OBSIDIAN_VAULT=str(self.root),
                      JARVIS_VAULT_LETTURA=str(self.root),JARVIS_MARK_III_CRONOLOGIA=self.db,JARVIS_CRM_GMAIL=MAIL)
        self.f=self.root/"projects/prospect/test/00-anagrafica/lead-esempio.md"
        self.f.parent.mkdir(parents=True)
        self.f.write_text("title: Prova\nemail: a@example.com\nsito: www.example.com\ncanale: email diretta\nstatus: in-attesa")
        self.rapporto=self.root/"workspace/Jarvis/jarvis-crm.md"

    def q(self,mod=None,**kw):
        return crm.quadro(self.env,reale=False,modifica=mod,**kw)

    def nuovo(self,**kw):
        return dict(dict(nome="Altra",fase="in trattativa",rev=0,email="b@altro.it"),**kw)

    def test_aggiornamento_fonte(self):
        c=self.q()["contatti"][0]
        self.q(dict(id=c["id"],rev=0,origine=c["origine"],fase=c["fase"],email="a@example.com",dominio="example.com",
                    canale="email",azione="Verificare il budget"))
        self.f.write_text(self.f.read_text().replace("a@","nuovo@"))
        c=self.q(forza=True)["contatti"][0]
        self.assertEqual(c["email"],["nuovo@example.com"])
        self.assertEqual(c["azione"],"Verificare il budget")

    def test_persistenza_e_concorrenza(self):
        q=self.q(self.nuovo())
        ident=q["salvato"]
        d=self.nuovo(id=ident,rev=1,canale="telefono",fase="esclusa",data=GIORNO,azione="Verifica")
        self.q(d)
        with self.assertRaises(ValueError):self.q(d)
        crm._CACHE.clear()
        c=next(x for x in self.q()["contatti"] if x["id"]==ident)
        self.assertEqual((c["rev"],c["fase"],c["avvisi"]),(2,"esclusa",[]))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM crm_modifiche").fetchone()[0],2)

    def test_rifiuta_duplicati_ed_errori(self):
        for d in [dict(nome="prova"),dict(email="a@example.com"),dict(email=MAIL),dict(dominio="gmail.com"),
                  dict(email="ciao"),dict(nome="[[link]]"),dict(evento={"nota":"password di prova"}),
                  dict(evento=dict(nota="visita",canale="incontro",data="2099-01-01"))]:
            with self.assertRaises(ValueError):self.q(self.nuovo(**d))
        self.assertEqual(len(self.q()["contatti"]),1)

    def test_opzioni(self):
        self.q(dict(id="opzioni",rev=0,soglia=30,orario="14"))
        crm._CACHE.clear()
        self.assertEqual(self.q()["opzioni"],dict(rev=1,soglia=30,orario="14"))

    def test_canale(self):
        for i,k in enumerate(("risposta utile","appuntamento","preventivo inviato","preventivo accettato")):
            q=self.q(self.nuovo(nome="Test"+str(i),email="",canale="email",
                evento=dict(nota="Verificato",canale="LinkedIn",data=GIORNO,esito=k,ore="0,25")))
            self.assertEqual(q["kpi"]["LinkedIn"][k],1)
            self.assertTrue(bool(q["kpi"]["LinkedIn"]["proposta"])==(i in (0,2)))
        self.assertEqual(q["kpi"]["LinkedIn"]["ore"],1)
        self.assertEqual(q["kpi"]["email"]["appuntamento"],0)

    def test_aggancio_e_conflitto(self):
        self.q()
        self.q(esporta=True)
        indice=self.rapporto.with_name("jarvis-conversazioni.md")
        self.assertIn("[[jarvis-crm]]",indice.read_text())
        self.assertIn("[[lead-esempio|Prova]]",self.rapporto.read_text())
        with self.rapporto.open("a") as f:f.write("\nAppunti miei\n")
        self.q(self.nuovo())
        self.assertIn("Appunti miei",self.rapporto.read_text())
        testo=self.rapporto.read_text().replace("## Commesse","## Manuale")
        self.rapporto.write_text(testo)
        self.assertIn("sospeso",self.q(esporta=True,forza=True)["vault"])
        self.assertEqual(testo,self.rapporto.read_text())
        self.assertNotIn("a@example.com",testo)

    def test_vault_diverso(self):
        self.env["JARVIS_OBSIDIAN_VAULT"]=str(self.root.parent)
        with self.assertRaises(OSError):self.q(self.nuovo())

    def test_link_simbolico(self):
        self.f.with_name("lead-doppio.md").symlink_to(self.f)
        q=self.q()
        self.assertEqual(len(q["contatti"]),1)
        self.assertGreater(q["problemi"],0)

    def test_posta(self):
        elenco=self.q()["contatti"]
        def r(i,mail,inv=False,titolo="Richiesta",anteprima="Preventivo sito riservato"):
            return (i,ORA.timestamp(),inv,mail,False,titolo,anteprima)
        dati=fonti.collega(elenco,MAIL,[r(1,"a@example.com"),r(2,"ufficio@example.com",True),
              r(2,"bis@example.com",True),r(3,"a@example.com",titolo="Newsletter"),r(4,"noreply@example.com"),
              r(5,"nuovo@example.net"),r(6,MAIL)])
        self.assertEqual((dati["associati"],dati["diretti"],len(dati["richieste"])),(2,1,1))
        self.assertNotIn("riservato",str((elenco,dati)))
        crm.valuta(elenco[0],ORA.date(),30)
        self.assertEqual(elenco[0]["avvisi"][0]["tipo"],"risposta")
        self.assertEqual(crm.risultati(elenco)["email"]["risposta utile"],0)

    def test_ambiguita(self):
        e=self.q()["contatti"]
        e.append(dict(e[0],id="due"))
        dati=fonti.collega(e,MAIL,[(1,ORA.timestamp(),False,"a@example.com",True,"","")])
        self.assertEqual(dati["associati"],0)
        self.assertIsNone(e[0]["messaggi"])

    def test_assenza_gmail(self):
        with patch.object(fonti,"corrispondenza",side_effect=OSError),patch.object(crm,"agenda",return_value={}):
            q=crm.quadro(self.env,reale=True)
            self.assertIsNone(q["gmail"]["associati"])
            self.assertIsNone(q["carico"]["disponibili"])
            with self.assertRaises(OSError):crm.esclusioni(self.env)

    def test_esclusione(self):
        self.q(self.nuovo(fase="esclusa",canale="Instagram"))
        with patch.object(fonti,"corrispondenza",return_value=[(1,1,1,"x@terzo.it"),(2,1,1,"z@gmail.com")]):
            self.assertEqual(crm.esclusioni(self.env),{"example.com","altro.it","terzo.it"})

    def test_canale_remoto(self):
        frase,extra=crm.comando("Mostrami il CRM",self.env,False,True)
        self.assertNotIn("Prova",frase)
        self.assertEqual(extra,{})
        self.assertIn("nessun invio",crm.comando("Invia ai clienti del CRM",self.env,False)[0])
        self.assertIsNone(crm.comando("Come stai?",self.env,False))

    def test_avviso_solo_locale(self):
        s=sentinella.Sentinella(self.env,self.db,Mock(),reale=True)
        with patch.object(sentinella,"desktop") as mac,patch.object(sentinella,"leggi",return_value={"numero":"x"}),\
             patch.object(sentinella.wa,"pronto",return_value=True),patch.object(sentinella.wa,"invia") as invia:
            for i in range(2):s.segnala("crm-test","Verificare sul Mac",solo_locale=True)
            mac.assert_called_once()
            invia.assert_not_called()

    def test_scheda_cambiata_nel_vault(self):
        c=self.q()["contatti"][0]
        self.f.write_text(self.f.read_text().replace("a@","b@"))
        with self.assertRaisesRegex(ValueError,"Obsidian"):
            self.q(dict(id=c["id"],rev=0,origine=c["origine"],fase="cliente"))
        self.assertEqual(self.q(forza=True)["contatti"][0]["email"],["b@example.com"])

    def test_gmail_selezione_casella_e_direzione(self):
        a,i=self.root/"account",self.root/"indice"
        with sqlite3.connect(a) as db:
            db.executescript("""
              CREATE TABLE ZACCOUNTTYPE(Z_PK,ZIDENTIFIER);
              INSERT INTO ZACCOUNTTYPE VALUES(1,'com.apple.account.IMAP');
              CREATE TABLE ZACCOUNT(Z_PK,ZIDENTIFIER,ZACCOUNTTYPE,ZPARENTACCOUNT,ZACTIVE,ZUSERNAME);
              INSERT INTO ZACCOUNT VALUES(1,'prima',1,NULL,1,'esempio@gmail.com'),(2,'altra',1,NULL,1,'altra@gmail.com');
            """)
        with sqlite3.connect(i) as db:
            db.executescript("""
              CREATE TABLE mailboxes(url);
              INSERT INTO mailboxes VALUES ('imap://prima/[Gmail]/Tutti%20i%20messaggi'),
                ('imap://prima/[Gmail]/Posta%20inviata'),('imap://prima/INBOX'),('imap://altra/INBOX');
              CREATE TABLE messages(mailbox,sender,date_received,read,subject,summary,deleted);
              INSERT INTO messages VALUES (1,1,100,1,1,1,0),(1,2,200,1,1,1,0),(4,1,300,0,1,1,0),(1,1,400,0,1,1,1);
              CREATE TABLE labels(message_id,mailbox_id);
              INSERT INTO labels VALUES(2,2),(1,3);
              CREATE TABLE addresses(address);
              INSERT INTO addresses VALUES('a@example.com'),('esempio@gmail.com');
              CREATE TABLE recipients(message,address);
              INSERT INTO recipients VALUES(2,1);
              CREATE TABLE subjects(subject);
              CREATE TABLE summaries(summary);
            """)
        rows=list(fonti.corrispondenza(MAIL,(a,i)))
        self.assertEqual([(r[0],r[2],r[3]) for r in rows],[(2,1,"a@example.com"),(1,0,"a@example.com")])
        with self.assertRaises(OSError):list(fonti.corrispondenza("altra@gmail.com",(a,i)))
