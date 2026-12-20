"""Trasporto simulato, nessun invio, nessuna finestra reale."""
import json
import subprocess
import time
import unittest
from unittest.mock import patch
import canale_whatsapp as wa
from jarvis_vi import conferma_whatsapp as consenso


class Trasporto(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(numero="391234567890", mittente="123456789", chiave="simulata",
                        abilitato=True, ultimo_ingresso=time.time()-5)
        self.api = self.enterContext(patch.object(wa, "_api", return_value={"messages":[{"id":"finto"}]}))
        self.audio = self.enterContext(patch.object(wa, "opus"))
        self.conferma = self.enterContext(patch.object(consenso, "chiedi", return_value=False))

    def test_nessun_vocale_senza_ok(self):
        self.assertEqual(wa.invia("Sì, confermo", False, self.cfg, vocale=True), "annullato")
        self.conferma.assert_called_once_with(self.cfg["numero"], "vocale", "Sì, confermo")
        self.audio.assert_called_once()
        self.api.assert_not_called()

    def test_un_ok_un_solo_invio(self):
        self.conferma.side_effect = [True, False]
        self.assertEqual(wa.invia("Test", True, self.cfg), "accettato testo")
        self.assertEqual(wa.invia("Test", True, self.cfg), "annullato")
        self.assertEqual(self.conferma.call_count, 2)
        self.api.assert_called_once()
        dati = json.loads(self.api.call_args.args[2])
        self.assertEqual((dati["to"], dati["text"]["body"]), (self.cfg["numero"], "Test"))

    def test_nessun_cambio_di_formato(self):
        self.conferma.return_value = True
        self.audio.return_value = b"audio non valido"
        self.assertEqual(wa.invia("Test", True, self.cfg, vocale=True), "vocale non disponibile")
        self.api.assert_not_called()

    def test_ripiego_testo_esplicito(self):
        self.audio.side_effect = ValueError
        self.assertEqual(wa.invia("Test", True, self.cfg, vocale=True), "annullato")
        self.conferma.assert_called_once_with(self.cfg["numero"], "testo", "Test")
        self.api.assert_not_called()

    def test_finestra_scaduta_durante_anteprima(self):
        self.conferma.return_value = True
        ora = time.time()
        with patch.object(wa.time, "time", side_effect=[ora, ora+86400]):
            self.assertEqual(wa.invia("Test", True, self.cfg), "attesa")
        self.api.assert_not_called()


class Finestra(unittest.TestCase):
    def test_errore_timeout_annullamento(self):
        for risultato in (OSError(), subprocess.TimeoutExpired("app", 120),
                          subprocess.CompletedProcess([], 0, stdout=b"")):
            with patch.object(consenso.subprocess, "run", side_effect=[risultato]):
                self.assertFalse(consenso.chiedi("391234567890", "testo", "confermo"))


class Ingresso(unittest.TestCase):
    def test_firma_mittente_e_duplicati(self):
        import hmac
        import http.client
        import sqlite3
        import tempfile
        import threading
        import ricezione_whatsapp as ingresso
        from http.server import ThreadingHTTPServer
        with tempfile.TemporaryDirectory() as tmp:
            db = tmp + "/prova.db"
            cfg = dict(numero="391234567890", mittente="123456789", chiave="simulata", abilitato=True)
            r = dict(secret="simulato", waba="123")
            def prova(numero, firmato=True):
                m = {"id":"id-" + numero, "type":"text", "from":numero,
                     "timestamp":int(time.time()), "text":{"body":"Ciao Mark"}}
                valore = dict(metadata=dict(phone_number_id=cfg["mittente"]), messages=[m])
                payload = dict(object="whatsapp_business_account",
                               entry=[dict(id=r["waba"], changes=[dict(field="messages", value=valore)])])
                corpo = json.dumps(payload).encode()
                firma = "sha256=" + hmac.new(r["secret"].encode(), corpo, "sha256").hexdigest()
                c = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=4)
                try:
                    c.request("POST","/whatsapp",corpo,{"X-Hub-Signature-256":firma if firmato else ""})
                    return c.getresponse().status
                finally:
                    c.close()
            with patch.object(ingresso, "leggi", return_value=cfg), patch.object(wa, "_api") as api, \
                    ThreadingHTTPServer(("127.0.0.1",0), ingresso.handler(db, "prova", r)) as httpd:
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    self.assertEqual(prova(cfg["numero"],False),403)
                    self.assertEqual(prova("39000000000"),200)
                    with sqlite3.connect(db) as con:
                        self.assertEqual(con.execute("select count(*) from ingressi_wa").fetchone()[0],0)
                        for _ in range(2):
                            self.assertEqual(prova(cfg["numero"]),200)
                        self.assertEqual(con.execute("select count(*) from ingressi_wa").fetchone()[0],1)
                    api.assert_not_called()
                finally:
                    httpd.shutdown()
                    t.join()
