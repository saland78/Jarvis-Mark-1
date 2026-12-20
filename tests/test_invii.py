"""Solo dati sintetici. Nessuna chiamata a Mail o all’Agenzia."""
from unittest import TestCase
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import time
import xml.etree.ElementTree as ET

MITTENTE="info@andreadesign.it"
MAIL=dict(a="prova@example.org",oggetto="Prova locale",corpo="Gentile cliente,\nnessun invio reale.")
FATTURA=dict(nome="Ada",cognome="Demo",iva="12345678903",indirizzo="Via Finta 1",cap="00100",comune="Roma",provincia="RM",
    cliente="Esempio & Prova",piva="11111111115",sede="Via Test 3",capCliente="20100",comuneCliente="Milano",provinciaCliente="MI",
    codice="ABC1234",pec="",numero="1/TEST",data="2026-02-01",progressivo="T0001",causale="Sito <demo>",importo="1200,00",
    regime="RF19",natura="N2.2",riferimento="Norma da verificare",bollo="no",pagamento="30 giorni",bozza="")

class Collegamento(TestCase):
    def test_richiesta_senza_invio(self):
        import server
        from jarvis_vi import regole
        from unittest.mock import Mock
        with TemporaryDirectory() as t, patch.multiple(server,PERSONALE=True,MARK_V=Mock(),env={
            "JARVIS_CRM_IMAP":MITTENTE,"JARVIS_MARK_III_CRONOLOGIA":str(Path(t)/"stato.db")}), \
                patch.object(regole,"FILE",Path(t)/"REGOLE-JARVIS.md"):
            Path(regole.FILE).write_text("")
            for q in ("Invia la mail al cliente","Invia la fattura allo SDI"):
                r,e=server.risposta_pannello(q,{"locale":True})
                self.assertIn("invii",e["dati_pannello"])
                self.assertNotIn("inviata",r)
                self.assertNotIn("invii",str(server.risposta_whatsapp(q,{"_profilo_wa":"demo"})[1]))

class Invii(TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(TemporaryDirectory()))
        self.db=self.base/"stato.db"
        self.env={"JARVIS_CRM_IMAP":MITTENTE,"JARVIS_CRM_GMAIL":"altro@gmail.com",
                  "JARVIS_MARK_III_CRONOLOGIA":str(self.db),"JARVIS_VAULT_LETTURA":str(self.base)}
        from jarvis_vi import invii, regole
        self.i=invii
        self.invia=self.enterContext(patch.object(invii,"trasmetti",return_value="accettata"))
        self.enterContext(patch.object(invii,"disponibile",return_value=True))
        (self.base/"REGOLE-JARVIS.md").write_text("")
        self.enterContext(patch.object(regole,"FILE",self.base/"REGOLE-JARVIS.md"))
        (self.base/"sources").mkdir()
        (self.base/"sources/06 - Dati fiscali e amministrativi.md").write_text("Partita IVA: "+FATTURA["iva"])
        self.ufficio=invii.Sportello(self.env)

    def operazione(self,azione,**d):
        return self.ufficio.esegui(dict(azione=azione,**d))

    def test_solo_mittente_configurato(self):
        self.assertEqual(self.operazione("stato")["da"],MITTENTE)
        for campo in ("da","cc","bcc","allegato"):
            with self.assertRaises(ValueError):
                self.operazione("mail",**MAIL,**{campo:"altro@gmail.com"})
        self.env["JARVIS_CRM_IMAP"]="altro@gmail.com"
        with self.assertRaises(ValueError):
            self.operazione("mail",**MAIL)
        self.invia.assert_not_called()

    def test_conferma_monouso(self):
        p=self.operazione("mail",**MAIL)
        self.assertIn("Confermi",p["domanda"])
        self.assertEqual(p["dati"],dict(da=MITTENTE,**MAIL))
        self.invia.assert_not_called()
        def conferma(_):
            try:
                return self.operazione("conferma_mail",id=p["id"])["stato"]
            except ValueError:
                return "bloccato"
        with ThreadPoolExecutor(max_workers=5) as pool:
            esiti=list(pool.map(conferma,range(5)))
        self.assertEqual(esiti.count("accettata"),1)
        self.invia.assert_called_once_with(dict(da=MITTENTE,**MAIL))

    def test_sostituzione_e_annullamento(self):
        p=self.operazione("mail",**MAIL)
        with self.assertRaises(ValueError):
            self.operazione("conferma_mail",id=p["id"],corpo="Testo diverso")
        self.operazione("annulla",id=p["id"])
        with self.assertRaises(ValueError):
            self.operazione("conferma_mail",id=p["id"])
        p=self.operazione("mail",**MAIL)
        with patch.object(time,"monotonic",return_value=time.monotonic()+999):
            with self.assertRaises(ValueError):
                self.operazione("conferma_mail",id=p["id"])
        self.invia.assert_not_called()

    def test_destinatario_e_intestazioni(self):
        for k,v in (("a","uno@example.org,due@example.org"),("a","<a@example.org>"),("a","a@b"),
                    ("oggetto","preventivo\r\nBcc: altro@example.org"),("corpo","\u202ediverso"),("corpo"," ")):
            with self.subTest(v=v), self.assertRaises(ValueError):
                self.operazione("mail",**(MAIL|{k:v}))
        self.invia.assert_not_called()

    def test_nessun_reinvio_automatico(self):
        self.invia.side_effect=TimeoutError()
        p=self.operazione("mail",**MAIL)
        self.assertEqual(self.operazione("conferma_mail",id=p["id"])["stato"],"incerto")
        self.ufficio=self.i.Sportello(self.env)
        with self.assertRaises(ValueError):
            self.operazione("mail",**MAIL)
        self.invia.assert_called_once()
        with sqlite3.connect(self.db) as c:
            self.assertNotIn(MAIL["a"],str(list(c.iterdump())))

    def test_annulla_da_mac(self):
        self.invia.return_value="annullata"
        p=self.operazione("mail",**MAIL)
        self.assertEqual(self.operazione("conferma_mail",id=p["id"])["stato"],"annullata")
        self.assertNotEqual(p["id"],self.operazione("mail",**MAIL)["id"])

    def test_http_locale(self):
        h={"Host":"127.0.0.1:8773","Origin":"http://127.0.0.1:8773","Content-Type":"application/json",
           "Sec-Fetch-Site":"same-origin","X-Jarvis-Invii":"1"}
        def ok(header,ip="127.0.0.1",personale=True,mark=True):
            return self.i.autorizzato(header,ip,8773,personale,mark)
        self.assertTrue(ok(h))
        for k in h:
            self.assertFalse(ok(h|{k:"altro"}))
        self.assertFalse(ok(h,ip="192.0.2.1"))
        self.assertFalse(ok(h,personale=False))
        self.assertFalse(ok(h,mark=None))

    def test_mittente_cambiato(self):
        p=self.operazione("mail",**MAIL)
        self.env["JARVIS_CRM_IMAP"]="altro@andreadesign.it"
        with self.assertRaises(ValueError):
            self.operazione("conferma_mail",id=p["id"])
        self.invia.assert_not_called()

    def test_modifica_invalida(self):
        p=self.operazione("mail",**MAIL)
        for extra in ({"a":"altro@example.org"},{}):
            with self.assertRaises(ValueError):
                self.operazione("conferma_mail",id=p["id"],**extra)
        self.invia.assert_not_called()

    def test_fonte_emittente(self):
        p=self.operazione("fattura",**FATTURA)
        for titolare in ({"iva":"22222222220"},{}):
            with patch.object(self.i.fattura_xml,"venditore",return_value=titolare):
                with self.assertRaises(ValueError):
                    self.operazione("fattura",**FATTURA)
                with self.assertRaises(ValueError):
                    self.operazione("esporta",id=p["id"])

    def test_sede_bozza(self):
        import hashlib
        import archivio_locale
        testo="Bozza\nRagione sociale · Esempio & Prova\nPartita IVA · 11111111115\nCodice destinatario · ABC1234\nSede legale · Via Test 3, 20100 Milano (MI)\nCausale · Sito <demo>\nImporto · 1.200,00 euro\nPagamento · 30 giorni"
        ident=hashlib.sha256(("demo\n"+testo).encode()).hexdigest()
        with archivio_locale.connessione(self.db,self.i.fatturazione._SCHEMA) as c:
            c.execute("INSERT INTO vi_bozze_fattura VALUES (?,?,?,1)",(ident,"demo",testo))
        dati=FATTURA|dict(bozza=ident)
        p=self.operazione("fattura",**dati)
        for k,v in (("sede","Via Diversa 9"),("comuneCliente","Roma"),("capCliente","00100"),("provinciaCliente","RM")):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.operazione("fattura",**(dati|{k:v}))
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE vi_bozze_fattura SET testo='Modificata'")
        with self.assertRaises(ValueError):
            self.operazione("esporta",id=p["id"])

    def test_sede_incompleta(self):
        dati=FATTURA|dict(bozza="f"*64)
        sede_parziale={k:v for k,v in dati.items() if not k.endswith("Cliente")}
        with patch.object(self.i,"leggi_bozza",return_value=sede_parziale):
            with self.assertRaisesRegex(ValueError,"Sede incompleta"):
                self.operazione("fattura",**dati)

    def test_nessun_collegamento_whatsapp_anche_con_flag_locale(self):
        extra={"dati_pannello":{"invii":"mail"}}
        self.i.collega(self.env,{"locale":True,"canale":"whatsapp"},extra)
        self.assertNotIn("apertura",extra["dati_pannello"])

    def test_validazione_obbligatoria(self):
        from datetime import date
        x=self.i.fattura_xml
        for giorno,versione in ((10,"1.2.3"),(11,"1.2.4")):
            with patch.object(x,"oggi",return_value=date(2027,1,giorno)):
                p=self.operazione("fattura",**FATTURA)
                self.assertEqual(p["schema"],versione)
                with patch.object(x.subprocess,"run",side_effect=OSError):
                    with self.assertRaises(ValueError):
                        self.operazione("esporta",id=p["id"])
        with self.assertRaises(ValueError):
            x.controlla(b"<Errato/>")

    def test_anteprima_senza_validatore_ma_esportazione_bloccata(self):
        with patch.object(self.i.fattura_xml.subprocess,"run",side_effect=OSError):
            p=self.operazione("fattura",**FATTURA)
            self.assertIn(p["schema"],("1.2.3","1.2.4"))
            with self.assertRaisesRegex(ValueError,"Validatore XML non disponibile"):
                self.operazione("esporta",id=p["id"])

    def test_scambio_canali(self):
        p=self.operazione("fattura",**FATTURA)
        self.assertNotIn("xml",p)
        with self.assertRaises(ValueError):
            self.operazione("conferma_mail",id=p["id"])
        self.invia.assert_not_called()

    def test_xml_agenzia(self):
        p=self.operazione("fattura",**FATTURA)
        r=self.operazione("esporta",id=p["id"])
        self.assertEqual(r["nome"],"IT12345678903_T0001.xml")
        self.assertIn("non trasmessa",r["messaggio"])
        root=ET.fromstring(r["xml"])
        self.assertEqual(root.attrib["versione"],"FPR12")
        self.assertEqual(root.findtext(".//ImportoTotaleDocumento"),"1200.00")
        self.assertEqual(root.findtext(".//Descrizione"),FATTURA["causale"])
        self.assertEqual(root.findtext(".//Denominazione"),FATTURA["cliente"])
        self.invia.assert_not_called()
        with self.assertRaises(ValueError):
            self.operazione("esporta",id=p["id"])

    def test_xml_incompleto(self):
        for k,v in (("iva",""),("piva","12345678901"),("cap",""),("importo","0"),("natura",""),
                    ("regime",""),("numero",""),("codice","ERR"),("bollo",""),("bozza","f"*64),("data","2026-02-31")):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.operazione("fattura",**(FATTURA|{k:v}))
        self.invia.assert_not_called()
