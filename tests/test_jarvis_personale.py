import hashlib
import hmac
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

import diario_jarvis as diario
import lingua_jarvis as lingua
import normalizzazione_voce
import resoconto
import ricezione_whatsapp as wa
import server


class Personale(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = self.root / "locale.db"
        self.env = dict(JARVIS_SCRITTURA_VAULT="1", JARVIS_DIARIO="1", JARVIS_OBSIDIAN_VAULT=str(self.root))
        self.ora = datetime(2026, 12, 15, 23, 58, tzinfo=diario.ROMA)

    def test_vocali(self):
        for t in ("Darby se riesce a vedere il mio secondo brain.", "Ciao Gervis, poi guardare il mio secondo brain.",
                  "riesci a vedere il mio sacco brain", "Can you see my second brain?", "Is my vault connected?"):
            n = normalizzazione_voce.normalizza(t, voce=True)
            self.assertEqual(lingua.interpreta(n.normalizzato), "accesso al second brain")
        self.assertEqual(lingua.interpreta("Please look for Piano in my second brain"), "cerca nel second brain piano")
        self.assertEqual(lingua.interpreta("What's the weather in Modena tomorrow?"), "meteo domani a modena")
        self.assertEqual(lingua.interpreta("Create a note Piano in Obsidian with text Hello Jarvis"), "crea nota Piano nel Second Brain con testo Hello Jarvis")

    def test_intento_senza_dati_privati(self):
        with patch("fornitori.chiave",return_value="finta"), patch("fornitori.richiesta") as api:
            api.return_value={"choices":[{"message":{"content":"RICERCA"}}]}
            self.assertEqual(lingua.intento_archivio("Sai dove ho scritto nel Second Brain di Villa Bianca?",{}),"RICERCA")
            self.assertNotIn("villa",str(api.call_args.args[2]).lower())
            api.return_value={"choices":[{"message":{"content":"ESEGUI"}}]}
            self.assertIsNone(lingua.intento_archivio("Vedi il mio Obsidian?",{}))

    def test_diario(self):
        scheda = self.root / "projects/clienti/Villa Bianca/00-anagrafica"
        scheda.mkdir(parents=True)
        (scheda / "cliente-villa-bianca.md").write_text("Scheda")
        for _ in range(2):
            diario.registra(self.env,"Villa Bianca [[esterno]]","WhatsApp",quando=self.ora,identita="prova")
        diario.registra(self.env,"conferma codice 123456","Chat",quando=self.ora)
        cartella = self.root / "workspace/Jarvis"
        nota = (cartella / "jarvis-2026-12-15.md").read_text()
        self.assertEqual(nota.count("Villa Bianca"),1)
        self.assertIn("[[cliente-villa-bianca]]",nota)
        self.assertIn("[[jarvis-conversazioni]]",nota)
        self.assertIn("[[jarvis-2026-12-15]]",(cartella / "jarvis-conversazioni.md").read_text())
        self.assertNotIn("123456",nota)
        self.assertNotIn("[[esterno]]",nota)

    def test_no_link_simbolico(self):
        (self.root/"workspace").symlink_to(self.root)
        with self.assertRaises((OSError,ValueError)):
            diario.registra(self.env,"Prova","Chat")
        self.assertFalse((self.root/"Jarvis").exists())

    def test_primo_avvio(self):
        crea=Mock(return_value=("Signore",{}))
        self.assertTrue(resoconto.primo(self.db,crea,self.ora))
        self.assertEqual(resoconto.primo(self.db,crea,self.ora),{})
        self.assertTrue(resoconto.primo(self.db,crea,self.ora+timedelta(minutes=3)))
        self.assertEqual(crea.call_count,2)

    def test_richieste_di_lavoro(self):
        self.assertTrue(resoconto.cliente("a@example.org","Modifica sito","Potreste aggiornare la grafica?"))
        self.assertTrue(resoconto.cliente("a@example.org","Website","Can you send a quote?"))
        self.assertFalse(resoconto.cliente("a@example.org","Richiesta preventivo","Unsubscribe from this newsletter"))
        self.assertFalse(resoconto.cliente("noreply@example.org","Richiesta preventivo","Sito"))
        self.assertFalse(resoconto.cliente("a@example.org","Saluti","Al ritorno ti chiamo"))

    def test_nessuna_azione_remota(self):
        with patch.object(server,"PERSONALE",True),patch.object(server,"MARK_V",True),patch.object(server,"env",self.env), \
             patch("operazioni_mac.gestisci") as azione, patch.object(server,"_consulta_fascicoli",return_value=None):
            for t in ("apri calcolatrice","invia un messaggio","confermo","run program"):
                server.risposta_whatsapp(t,dict(canale="whatsapp",locale=False))
            azione.assert_not_called()

    def test_webhook_e_deduplicazione(self):
        r=dict(secret="prova",waba="1")
        cfg=dict(abilitato=True,mittente="11223344",numero="123456789",chiave="finta")
        m={"from":cfg["numero"],"id":"id1","timestamp":str(int(time.time())),"type":"audio","audio":{"id":"prova"}}
        msg=[m, dict(m,id="id2",timestamp="1"), dict(m,id="id3",**{"from":"999999999"})]
        v={"metadata":{"phone_number_id":cfg["mittente"]},"messages":msg}
        body=json.dumps({"object":"whatsapp_business_account","entry":[{"id":"1","changes":[{"field":"messages","value":v}]}]}).encode()
        with wa.ThreadingHTTPServer(("127.0.0.1",0),wa.handler(self.db,"verifica",r)) as http, \
             patch.object(wa,"leggi",return_value=cfg), patch.object(wa,"salva"), \
             patch.object(wa,"trascrivi",return_value="ciao"),patch.object(wa.wa,"invia",return_value="accettato vocale") as invia:
            threading.Thread(target=http.serve_forever,daemon=True).start()
            try:
                url=f"http://127.0.0.1:{http.server_port}/whatsapp"
                client=build_opener(ProxyHandler({}))
                with client.open(url+"?hub.mode=subscribe&hub.verify_token=verifica&hub.challenge=12345") as x:
                    self.assertEqual(x.read(),b"12345")
                with self.assertRaises(HTTPError) as err:
                    client.open(Request(url,body))
                self.assertEqual(err.exception.code,403)
                firma="sha256="+hmac.new(b"prova",body,"sha256").hexdigest()
                for _ in range(2):
                    with client.open(Request(url,body,{"X-Hub-Signature-256":firma})) as x:
                        self.assertEqual(x.status,200)
                with wa.connessione(self.db,wa.SCHEMA) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM ingressi_wa").fetchone()[0],1)
                rispondi=Mock(return_value=("Sono qui, Signore.",{}))
                self.assertTrue(wa.elabora(self.db,self.env,rispondi,{}))
                self.assertFalse(wa.elabora(self.db,self.env,rispondi,{}))
                invia.assert_called_once_with("Sono qui, Signore.",False,cfg,vocale=True,risposta_a=cfg["numero"],ricevuta={})
                self.assertEqual(rispondi.call_args.args[1]["canale"],"whatsapp")
            finally:
                http.shutdown()
