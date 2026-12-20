import io
import tempfile
import unittest
import wave
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import archivio_note as note
import canale_whatsapp as wa
import commerciale
import configura_servizi as config
import fish_audio as fish
import formazione
import ricerca_pubblica
import sentinella
import server


class Servizi(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(wa.conferma_whatsapp, "chiedi", return_value=True))
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.enterContext(patch.object(config, "RADICE", self.root / "cfg"))
        self.env = {"JARVIS_VAULT_LETTURA": str(self.root / "vault"),
                    "JARVIS_MARK_III_CRONOLOGIA": str(self.root/"memoria.sqlite")}
        self.db = self.env["JARVIS_MARK_III_CRONOLOGIA"]
        self.vault = self.root / "vault"
        self.vault.mkdir()
        self.nota = self.vault / "Piano.md"
        self.nota.write_text("# Titolo\nConsegna di Carta blu lunedì\n")
        self.kernel = Mock()
        self.kernel.eventi.return_value = []
        self.ora = datetime.now(sentinella._ROMA).replace(hour=12)
        self.cfg = dict(numero="391234567890",mittente="123456789",chiave="finta",abilitato=True,
                        ultimo_ingresso=__import__("time").time()-10)

    def test_pannello_locale_con_progetto_e_nessun_modello(self):
        with patch.dict(server.env, self.env), patch.object(server,"MARK_V",Mock()), \
                patch.object(server.ollama_locale,"rispondi_progetto",side_effect=AssertionError), \
                patch.object(server,"prova_ricerca",side_effect=AssertionError):
            server.MARK_V.rispondi.return_value = None
            def chat(m, **d):
                return server.risposta_pannello(m,d,salva_consultazione=True)
            chat("Lavora sul progetto Carta blu")
            risposta, extra = chat("Leggi il mio Second Brain in Obsidian")
            self.assertEqual(extra["dati_pannello"]["consultate"],1)
            risposta, extra = chat("Cerca nel mio sé con brain Carta blu")
            self.assertIn("Piano.md · riga 2",extra["dati_pannello"]["testo"])
            self.assertNotIn("Consegna",risposta)
            self.assertIn("fonte",chat("Chi è il mio cliente?")[0])

    def test_nota_aggiornata_cancellata_link_esclusi(self):
        (self.vault/".segreta.md").write_text("Piano")
        fuori = self.root/"fuori.md"
        fuori.write_text("Piano")
        (self.vault/"link.md").symlink_to(fuori)
        self.assertEqual(len(note.note(self.env)),1)
        self.nota.write_text("Riunione martedì")
        self.assertIn("martedì",str(note.cerca(self.env,"riunione")))
        self.nota.unlink()
        self.assertEqual(len(note.note(self.env)),0)

    def test_formazione_scopo_revoca(self):
        def parla(m, t=None, progetto="Blu"):
            return formazione.gestisci(self.db,progetto,m,m,{"proposta_progetto_id":t})
        def prepara(m):
            return parla(m)[1]["proposta_progetto_id"]
        token = prepara("quando dico mare intendo carta blu")
        self.assertEqual(formazione.espandi(self.db,"Blu","mare"),"mare")
        parla("sì",token,"Altro")
        self.assertEqual(formazione.espandi(self.db,"Blu","mare"),"mare")
        parla("sì",prepara("quando dico mare intendo carta blu"))
        self.assertEqual(formazione.espandi(self.db,"Blu","mare"),"carta blu")
        self.assertEqual(formazione.espandi(self.db,"Verde","mare"),"mare")
        parla("ok",prepara("dimentica alias mare"))
        self.assertEqual(formazione.espandi(self.db,"Blu","mare"),"mare")

    def test_solo_messaggi_abilitati_per_la_sintesi(self):
        config.salva("fish",dict(chiave="test"))
        self.assertEqual((config.RADICE/"fish.json").stat().st_mode & 0o777,0o600)
        for t in ("Password segreta","codice 123456","/Users/mac/privato","mail@example.org"):
            fish.abilita(t,{"voce_pubblica":True},"ciao")
            self.assertFalse(fish.autorizzata(t))
        fish.abilita("Informazioni personali",{"pannello":"lettura"},"leggi il documento")
        self.assertFalse(fish.autorizzata("Informazioni personali"))

    def test_sintesi_valida_e_cache(self):
        config.salva("fish",dict(chiave="test"))
        dati=io.BytesIO()
        with wave.open(dati,"wb") as w:
            w.setparams((1,2,24000,0,"NONE","NONE"))
            w.writeframes(b"\x00\x01"*8000)
        with patch.object(fish,"build_opener") as client, patch.object(fish.voce_scelta,"prepara_testo",return_value="Prova"), \
                patch.object(fish.voce_scelta,"_prepara",return_value="Prova"):
            client.return_value.open.return_value.__enter__.return_value.read.return_value=dati.getvalue()
            for _ in range(2):
                self.assertEqual(fish.genera("Prova"),dati.getvalue())
            self.assertEqual(client.return_value.open.call_count,1)

    def test_stato_whatsapp_sola_lettura(self):
        config.salva("destinatario", {"numero": self.cfg["numero"]})
        config.salva("whatsapp", dict(self.cfg, prova=True))
        s = sentinella.Sentinella(self.env, self.db, self.kernel, reale=True)
        with patch.object(wa, "_api", return_value={"id":self.cfg["mittente"],
                                                   "display_phone_number":"+1 555 123 0000"}) as api:
            s.gestisci("stato sentinella", "")
            api.assert_not_called()
            testo, dati = s.gestisci("stato whatsapp", "")
            self.assertIn("Mittente di prova verificato", testo)
            self.assertIn("finestra dichiarata fino", dati["dati_pannello"]["testo"])
            api.assert_called_once_with(config.leggi("whatsapp"), "?fields=id,display_phone_number")

    def test_verifica_whatsapp_errore_e_destinatario(self):
        with patch.object(wa, "_api", side_effect=wa.HTTPError("",401,"",{},None)) as api:
            self.assertIn("bloccati",wa.verifica_mittente(self.cfg))
            api.assert_not_called()
            config.salva("destinatario", {"numero": self.cfg["numero"]})
            self.assertIn("scadenza",wa.verifica_mittente(self.cfg))
            api.assert_called_once()

    def test_formato_e_finestra(self):
        ora = self.cfg["ultimo_ingresso"]+5
        self.assertEqual(wa.formato("a"*200,False,self.cfg,ora),"vocale")
        self.assertEqual(wa.formato("a"*200,True,self.cfg,ora),"testo")
        self.assertEqual(wa.formato("Ciao",False,self.cfg,ora+86400),"attesa")
        self.assertEqual(wa.formato("Ciao",False,dict(self.cfg,modello="avviso"),ora+86400),"attesa")
        self.assertEqual(wa.formato("Ciao",False,{},ora),"locale")

    def test_voce_solo_al_destinatario(self):
        with patch.object(wa,"opus",return_value=b"OggSOpusHead"), patch.object(wa,"_api") as api:
            api.side_effect = [{"id":"media"},{"messages":[{"id":"id"}]}]
            self.assertEqual(wa.invia("a"*200,False,self.cfg),"accettato vocale")
            msg=__import__("json").loads(api.call_args.args[2])
            self.assertEqual(msg["to"],self.cfg["numero"])
            self.assertEqual(msg["audio"],dict(id="media",voice=True))

    def test_invio_incerto_non_ripetuto(self):
        with patch.object(wa,"_api",side_effect=TimeoutError) as api:
            self.assertEqual(wa.invia("testo",True,self.cfg),"esito incerto")
            api.assert_called_once()

    def test_nessun_invio_senza_mittente(self):
        with patch.object(wa,"_api",side_effect=AssertionError):
            self.assertEqual(wa.invia("testo",False,{}),"locale")

    def test_scadenza_deduplicata_dopo_riavvio(self):
        data = self.ora.date().isoformat()
        self.nota.write_text(f"- [ ] Riservato 📅 {data}\n- [x] Fatto 📅 {data}\n```\n- [ ] Codice 📅 {data}\n```")
        with patch.object(wa,"invia",side_effect=AssertionError):
            for _ in range(2):
                s=sentinella.Sentinella(self.env,self.db,self.kernel)
                s.controlla(self.ora)
                self.assertEqual(len(s.righe),1)
            self.kernel.pubblica.assert_called_once()
            self.assertNotIn("Riservato",str(self.kernel.pubblica.call_args))

    def test_promemoria_e_pausa_persistente(self):
        s=sentinella.Sentinella(self.env,self.db,self.kernel)
        m="ricordami tra un minuto di preparare un preventivo"
        s.gestisci(m,m)
        s.gestisci("metti in pausa la sentinella","")
        s=sentinella.Sentinella(self.env,self.db,self.kernel)
        self.assertTrue(s.pausa)
        s.gestisci("riattiva la sentinella","")
        s.controlla(datetime.now(sentinella._ROMA)+timedelta(seconds=80))
        self.kernel.pubblica.assert_called_once()
        self.assertNotIn("preventivo",str(self.kernel.pubblica.call_args))

    def test_ricerca_commerciale_esclusioni_e_limite(self):
        self.nota.write_text("secondo.it")
        siti=[dict(nome="Ristorante Modena",fonte=f"https://{nome}.it",evidenza="Prenota a Modena")
              for nome in ("primo","secondo","terzo","quarto")]
        with patch.object(commerciale.fonti,"cerca",return_value=(siti,[])) as ricerca, \
                patch.object(commerciale,"storico",return_value={"primo.it"}):
            _,d=commerciale.cerca("trovami uno dei nuovi clienti tra i ristoranti a modena",self.env,Mock(),True)
            ricerca.assert_called_once_with("ristorante","modena")
            self.assertEqual(d["dati_pannello"]["candidati"],1)
            self.assertIn("terzo.it",str(d))
            self.assertNotIn("secondo.it",str(d))
            self.assertNotIn("primo.it",str(d))

    def test_estratto_inerente_e_rifiuto_dati_volatili(self):
        fonti=[("Cielo", "Il cielo è sereno in città.", "https://example.org/a")]
        self.assertNotIn("[FONTE:",ricerca_pubblica.estratto_verificabile("Chi è Marco?",fonti,True))
        self.assertNotIn("[FONTE:",ricerca_pubblica.estratto_verificabile("Cerca cielo oggi",fonti,True))
        self.assertIn("Il cielo è sereno",ricerca_pubblica.estratto_verificabile("Cerca cielo",fonti,True))
