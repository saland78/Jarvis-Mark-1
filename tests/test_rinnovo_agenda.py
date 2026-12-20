import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import calendario_jarvis as agenda
import configura_servizi as profili
import rinnovo_whatsapp as wa
import ricezione_whatsapp as ricezione
import resoconto


class Rinnovo(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.enterContext(patch.object(profili,"RADICE",self.root/"profili"))
        self.ora = int(time.time())
        self.cfg = dict(chiave="precedente", numero="3999999999", mittente="1234567", abilitato=True,
                        scadenza=self.ora+wa.ANTICIPO, verificato=self.ora,
                        utente_sistema="sistema", waba_verificato="111", mittente_verificato="1234567")
        self.r = dict(waba="111",app=wa.APP,secret="prova")
        profili.salva("destinatario",dict(numero=self.cfg["numero"]))
        profili.salva("whatsapp",self.cfg)
        profili.salva("ricezione",self.r)
        self.nuovo = dict(chiave="nuovo",utente_sistema="sistema",scadenza=self.ora+60*wa.GIORNO,verificato=self.ora)
        self.scambia = self.enterContext(patch.object(wa,"_scambia",return_value="nuovo"))

    def test_fuori_periodo_e_scaduto(self):
        self.assertEqual(wa.esegui(ora=self.ora-1),"in attesa")
        self.assertEqual(wa.esegui(ora=self.cfg["scadenza"]),"scaduto")
        self.scambia.assert_not_called()

    def test_rotazione_automatica_unica_con_messaggio_durante_rinnovo(self):
        def controlla(*args):
            profili.salva("whatsapp",dict(self.cfg,ultimo_ingresso=self.ora))
            return self.nuovo
        with patch.object(wa,"verifica",side_effect=controlla):
            self.assertEqual(wa.esegui(ora=self.ora),"rinnovato")
            self.assertEqual(wa.esegui(ora=self.ora+1),"in attesa")
        self.scambia.assert_called_once()
        p=profili.leggi("whatsapp")
        self.assertEqual((p["ultimo_ingresso"],p["chiave"]),(self.ora,"nuovo"))
        self.assertEqual((profili.RADICE/"whatsapp.json").stat().st_mode & 0o077,0)

    def test_rifiuta_scadenza_invariata_e_mantiene_profilo(self):
        with patch.object(wa,"verifica",return_value=self.cfg), self.assertRaises(ValueError):
            wa.esegui(ora=self.ora)
        self.assertEqual(profili.leggi("whatsapp"),self.cfg)

    def test_errore_di_rete_e_recupero(self):
        self.scambia.side_effect=[OSError("interruzione"),"nuovo"]
        stop=Mock()
        stop.is_set.side_effect=[False,False,True]
        with patch.object(wa,"verifica",return_value=self.nuovo),patch.object(wa,"stato",""):
            wa.ciclo(stop)
            self.assertEqual(wa.stato,"rinnovato")
        self.assertEqual([x.args[0] for x in stop.wait.call_args_list],[60,3600])
        self.assertEqual(profili.leggi("whatsapp")["chiave"],"nuovo")

    def test_rifiuta_identita_sbagliata_o_permessi_diversi(self):
        base=dict(is_valid=True,type="SYSTEM_USER",app_id=wa.APP,user_id="sistema",scopes=list(wa.PERMESSI),
                  expires_at=self.nuovo["scadenza"],data_access_expires_at=0)
        for campo,valore in (("app_id","errata"),("user_id","altro"),("scopes",["altro"]),("type","USER"),
                             ("expires_at",0),("is_valid",False)):
            with self.subTest(campo=campo),patch.object(wa,"richiesta",return_value={"data":dict(base,**{campo:valore})}):
                with self.assertRaises(ValueError):
                    wa.esegui(ora=self.ora)
                self.assertEqual(profili.leggi("whatsapp"),self.cfg)

    def test_account_numero_e_app_devono_corrispondere(self):
        for telefono,app in (("7654321",wa.APP),("1234567","altra")):
            dati = [{"data":[{"id":telefono}]},{"data":[{"whatsapp_business_api_data":{"id":app}}]}]
            with patch.object(wa,"richiesta",side_effect=dati),self.assertRaises(ValueError):
                wa.verifica_associazione("nuovo",self.cfg,self.r)

    def test_profilo_cambiato_durante_il_rinnovo(self):
        def controlla(*args):
            profili.salva("whatsapp",dict(self.cfg,chiave="modificato"))
            return self.nuovo
        with patch.object(wa,"verifica",side_effect=controlla),self.assertRaises(ValueError):
            wa.esegui(ora=self.ora)
        self.assertEqual(profili.leggi("whatsapp")["chiave"],"modificato")

    def test_ricevute_filtrate_e_senza_riapertura_finestra(self):
        x=dict(id="id-finto",recipient_id=self.cfg["numero"],timestamp=self.ora,status="delivered")
        v=dict(metadata=dict(phone_number_id="1234567"),statuses=[x,x,dict(x,id="estraneo",recipient_id="1")])
        p=dict(object="whatsapp_business_account",entry=[dict(id="111",changes=[dict(value=v,field="messages")])])
        db=self.root/"ricevute.db"
        ricezione.ricevute(db,p,self.cfg,self.r)
        with ricezione.connessione(db,ricezione.SCHEMA) as c:
            righe=c.execute("SELECT id, esito FROM ricevute_wa").fetchall()
            self.assertEqual(len(righe),1)
            self.assertNotEqual(righe[0][0],x["id"])
            self.assertEqual(righe[0][1],"delivered")
        self.assertEqual(profili.leggi("whatsapp"),self.cfg)


class Agenda(unittest.TestCase):
    def test_solo_principale(self):
        evento=dict(titolo="Primo",inizio=1798448400,fine=1798452000,tuttoIlGiorno=False,principale=True)
        esito=dict(stato="ok",principale=True,calendari=2,eventi=[evento,dict(evento,titolo="Altro",principale=False)])
        with patch.object(agenda,"APP",Path.cwd()),patch.object(agenda,"consulta",return_value=esito):
            risposta=agenda.rispondi("calendario google principale 28 dicembre")
            self.assertIn("Primo",risposta)
            self.assertNotIn("Altro",risposta)
            self.assertIn("Altro",agenda.rispondi("impegni oggi"))
            esito["principale"]=False
            self.assertIn("non è verificato",agenda.rispondi("calendario Google oggi"))
            self.assertIn("Non ho potuto verificare",resoconto.appuntamenti(agenda.datetime.now(agenda.ROMA))[0])
