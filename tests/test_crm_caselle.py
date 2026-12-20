"""Prove isolate per la casella professionale e la chiusura delle trattative."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import crm
import crm_fonti as fonti

GMAIL = "prova@gmail.com"
INFO = "info@studio.example"
EMAIL = "persona@cliente.example"


def righe(fonte):
    return [(1,100,False,EMAIL,True,"riservato",None),
            (2,200,True,EMAIL,True,"riservato",None)] if fonte == GMAIL else [
            (3,300,True,EMAIL,True,"riservato",None),
            (1,100,False,EMAIL,True,"riservato",None)]


class Caselle(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(crm._CACHE.clear)
        self.root = Path(temp.name).resolve()
        self.env = dict(JARVIS_SCRITTURA_VAULT="1",JARVIS_OBSIDIAN_VAULT=str(self.root),
                        JARVIS_MARK_III_CRONOLOGIA=str(self.root/"archivio.sqlite"),
                        JARVIS_CRM_GMAIL=GMAIL,JARVIS_CRM_IMAP=INFO)
        self.nota = self.root/"projects/prospect/test/00-anagrafica/lead-esempio.md"
        self.nota.parent.mkdir(parents=True)
        self.nota.write_text(f"title: Prova\nemail: {EMAIL}\nstatus: in-attesa")
        self.schede = [{"id":"abc","email":[EMAIL],"dominio":""}]

    def test_cartelle_imap(self):
        a,i=self.root/"account",self.root/"indice"
        with sqlite3.connect(a) as db:
            db.executescript("""
              CREATE TABLE ZACCOUNTTYPE(Z_PK,ZIDENTIFIER);
              INSERT INTO ZACCOUNTTYPE VALUES(1,'com.apple.account.IMAP');
              CREATE TABLE ZACCOUNT(Z_PK,ZIDENTIFIER,ZACCOUNTTYPE,ZPARENTACCOUNT,ZACTIVE,ZUSERNAME);
              INSERT INTO ZACCOUNT VALUES(1,'studio',1,NULL,1,'info@studio.example'),(2,'terzi',1,NULL,1,'terzi@studio.example');
            """)
        with sqlite3.connect(i) as db:
            db.executescript("""
              CREATE TABLE mailboxes(url);
              INSERT INTO mailboxes VALUES ('imap://studio/INBOX'),('imap://studio/Sent'),
                ('imap://studio/Archive'),('imap://studio/Trash'),('imap://studio/Drafts'),
                ('imap://studio/Junk'),('imap://terzi/INBOX'),('imap://studio/Spam');
              CREATE TABLE messages(mailbox,sender,date_received,read,subject,summary,deleted,message_id);
              INSERT INTO messages VALUES (1,1,100,1,1,1,0,10),(2,2,200,1,1,1,0,20),
                (3,1,300,0,1,1,0,30),(4,1,400,0,1,1,0,40),(5,2,500,0,1,1,0,50),
                (6,1,600,0,1,1,0,60),(7,1,700,0,1,1,0,70),(8,1,800,0,1,1,0,80),
                (2,2,900,0,1,1,1,90),(3,2,1000,1,1,1,0,-100);
              CREATE TABLE addresses(address);
              INSERT INTO addresses VALUES('persona@cliente.example'),('info@studio.example');
              CREATE TABLE recipients(message,address);
              INSERT INTO recipients VALUES(2,1),(5,1),(9,1),(10,1);
              CREATE TABLE subjects(subject);
              CREATE TABLE summaries(summary);
            """)
        rows=list(fonti.corrispondenza(INFO,(a,i)))
        self.assertEqual([(r[0],r[2],r[3]) for r in rows],[
            (-100,1,EMAIL),(30,0,EMAIL),(20,1,EMAIL),(10,0,EMAIL)])
        with self.assertRaises(OSError):
            list(fonti.corrispondenza("terzi@studio.example",(a,i)))

    def test_copie_e_ordine(self):
        q=fonti.unisci(self.schede,(GMAIL,INFO),righe)
        self.assertEqual((q["associati"],q["diretti"]),(3,3))
        self.assertEqual([x["associati"] for x in q["caselle"].values()],[2,2])
        self.assertEqual([x["casella"] for x in self.schede[0]["scambi"]],[INFO,GMAIL,GMAIL])
        self.assertNotIn("riservato",str((q,self.schede)))

    def test_guasto_parziale(self):
        def parziale(fonte):
            if fonte==GMAIL:
                yield from righe(fonte)
            else:
                yield from righe(fonte)
                raise OSError()
        q=fonti.unisci(self.schede,(GMAIL,INFO),parziale)
        self.assertEqual(q["stato"],"parziale")
        self.assertEqual(q["associati"],2)
        self.assertIsNone(q["caselle"][INFO]["associati"])
        self.assertEqual(self.schede[0]["scambi"][0]["casella"],GMAIL)
        with patch.object(fonti,"corrispondenza",side_effect=parziale):
            with self.assertRaises(OSError):crm.esclusioni(self.env)

    def test_identita_e_configurazione(self):
        with patch.object(fonti,"corrispondenza",side_effect=righe),patch.object(crm,"agenda",return_value={}):
            q=crm.quadro(self.env,reale=True)
            self.assertEqual((q["gmail"]["associati"],q["posta"]["associati"]),(2,3))
            self.assertEqual(crm.quadro(dict(self.env,JARVIS_CRM_IMAP=""),reale=True)["posta"]["associati"],2)
        with self.assertRaises(ValueError):
            crm.quadro(self.env,reale=False,modifica=dict(nome="X",fase="cliente",email=INFO,rev=0))

    def test_perdita_prevale_su_azioni_precedenti(self):
        c=crm.quadro(self.env,reale=False)["contatti"][0]
        d=dict(id=c["id"],rev=0,origine=c["origine"],fase="in trattativa",email=EMAIL,
               azione="Richiamare",data="2026-01-01")
        crm.quadro(self.env,reale=False,modifica=d)
        self.nota.write_text(self.nota.read_text().replace("in-attesa","persa"))
        preventivi=self.nota.parents[1]/"02-preventivi-e-accordi"
        preventivi.mkdir()
        (preventivi/"preventivo-prova.md").write_text("scadenza: 2026-01-01\nscadenza_aggiornata: 2026-02-01")
        crm._CACHE.clear()
        with patch.object(fonti,"corrispondenza",return_value=[(1,100,False,EMAIL,False,"","")]),patch.object(crm,"agenda",return_value={}):
            q=crm.quadro(self.env,reale=True,esporta=True)
            c=q["contatti"][0]
            self.assertEqual((c["fase"],c["azione"],c["data"],c["avvisi"]),("persa","","",[]))
            self.assertEqual(c["preventivi"][0]["scadenza"],"2026-02-01")
            self.assertEqual(crm.sintesi(q)[1],[])
            self.assertEqual(q["kpi"]["non indicato"]["rifiuto"],0)
            for msg in ("Mostrami i clienti persi","Trattative perse"):
                frase,extra=crm.comando(msg,self.env,True)
                self.assertIn("Trattative perse, 1",frase)
                self.assertIn("Prova",str(extra))
                self.assertNotIn("Prova",str(crm.comando(msg,self.env,True,True)))
            self.assertNotIn("Richiamare",str(crm.comando("Chi devo ricontattare",self.env,True)))
            with self.assertRaisesRegex(ValueError,"Scheda chiusa"):
                crm.quadro(self.env,reale=True,modifica=dict(d,rev=1,origine=c["origine"]))

    def test_nessuna_omissione_casella(self):
        def posta(utente):
            return [(1,1,True,"a@precedente.example",True,"","")] if utente==INFO else []
        with patch.object(fonti,"corrispondenza",side_effect=posta):
            self.assertIn("precedente.example",crm.esclusioni(self.env))
