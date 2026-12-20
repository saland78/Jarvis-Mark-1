import json
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import canale_whatsapp as wa
import dialogo_whatsapp as dialogo
import fornitori
import meteo_pannello
import ricerca_pubblica
import ricezione_whatsapp as ricezione
import server


class Dialogo(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = self.base / "locale.db"
        self.env = dict(JARVIS_SCRITTURA_VAULT="1", JARVIS_DIARIO="1", JARVIS_CITTA_METEO="Modena",
                        JARVIS_PAESE_METEO="IT", JARVIS_MARK_III_CRONOLOGIA=str(self.db),
                        JARVIS_OBSIDIAN_VAULT=str(self.base), JARVIS_VAULT_LETTURA=str(self.base))
        for nome, valore in (("PERSONALE", True), ("MARK_V", True), ("env", self.env)):
            self.enterContext(patch.object(server, nome, valore))
        self.web = self.enterContext(patch.object(server, "_ricerca_locale", return_value=
                                     "Estratto dalla fonte. Ada Lovelace era una matematica.\n[FONTE: https://example.org/ada]"))
        self.groq = self.enterContext(patch.object(server, "_ragiona", return_value="Signore, propongo Sole."))
        self.enterContext(patch.object(server, "chiedi", side_effect=AssertionError))
        self.enterContext(patch("operazioni_mac.gestisci", side_effect=AssertionError))
        self.dati = {}

    def chiedi(self, testo):
        risposta, self.dati = server.risposta_whatsapp(testo, self.dati)
        return dialogo.formato(risposta, self.dati)

    def test_come_stai(self):
        for frase in ("Ciao Jarvis, come stai?", "come stai?", "Ciao, Giarvis! Come va oggi?",
                      "Buonasera Jarvis, tutto bene?", "How are you?", "Hey Jarvis, how's it going?"):
            with self.subTest(frase=frase):
                self.assertIn("Bene, grazie, Signore", self.chiedi(frase))
        self.assertIn("piacere", self.chiedi("Bene, grazie."))
        self.assertIn("dispiace", self.chiedi("Non sto bene"))
        self.assertIn("Jarvis", self.chiedi("Chi sei?"))
        self.web.assert_not_called()
        self.groq.assert_not_called()

    def test_non_intercettare_il_mac(self):
        with patch("resoconto.macchina", return_value=("Stato verificato", {})):
            self.assertEqual(self.chiedi("Come sta il mio Mac?"), "Stato verificato")

    def test_meteo_con_seguiti(self):
        oggi = datetime.now(timezone.utc).replace(tzinfo=None)
        date = [(oggi.date() + timedelta(days=n)).isoformat() for n in range(3)]
        def servizio(url, p):
            if url != meteo_pannello.FONTE:
                luogo = dict(name=p["name"], latitude=44.6, longitude=10.9, country_code="IT")
                if p["name"] == "Milano":
                    return {"results":[luogo, dict(luogo, feature_code="PPLA", admin1="Lombardia")]}
                return {"results":[luogo]}
            return dict(timezone="UTC", daily=dict(time=date, weather_code=[0]*3,
                        temperature_2m_max=[9]*3, temperature_2m_min=[1]*3, precipitation_probability_max=[10]*3),
                        current=dict(time=oggi.isoformat(), weather_code=0, temperature_2m=4,
                                     relative_humidity_2m=60, wind_speed_10m=9))
        with patch.object(meteo_pannello, "_risorsa", side_effect=servizio):
            self.assertIn("Roma", self.chiedi("Che tempo fa a Roma?"))
            self.assertIn("Roma, domani", self.chiedi("Ok che tempo domani?"))
            self.chiedi("Grazie")
            self.assertIn("Milano (Lombardia), domani", self.chiedi("E a Milano?"))
            self.assertIn("dopodomani", self.chiedi("And the day after tomorrow?"))
            self.dati["dialogo"]["ora"] -= 601
            self.assertIn("Milano (Lombardia), domani", self.chiedi("E domani?"))
        self.web.assert_not_called()
        self.groq.assert_not_called()

    def test_agenda(self):
        with patch("calendario_jarvis.rispondi", return_value="Nessun impegno") as agenda:
            self.chiedi("Ho appuntamenti oggi?")
            self.assertIn("impegno", self.chiedi("E domani?"))
            agenda.assert_called_with("ho appuntamenti domani")
        self.chiedi("Chi era Ada Lovelace?")
        self.assertIn("previsioni", self.chiedi("E domani?"))

    def test_fonte_e_persona(self):
        self.assertIn("Fonte · https://example.org/ada", self.chiedi("Ciao Jarvis, cerca sul web chi era Ada Lovelace"))
        self.web.assert_called_once_with("chi era Ada Lovelace", aggiorna=True)
        self.chiedi("E quando è nata?")
        self.web.assert_called_with("quando è nata Ada Lovelace?", aggiorna=True)
        self.chiedi("Quali sono le ultime notizie su Modena?")
        self.assertEqual(self.web.call_count, 3)
        self.groq.assert_not_called()

    def test_creativita(self):
        self.assertIn("Sole", self.chiedi("Scrivi uno slogan per una libreria"))
        self.chiedi("Più breve")
        self.assertIn("Sole", self.groq.call_args.args[0])
        self.chiedi("Cerca sul web chi era Ada Lovelace")
        self.assertIn("proposta", self.chiedi("Ancora uno"))
        self.assertEqual(self.groq.call_count, 2)

    def test_delega_verifica(self):
        self.groq.return_value = "[CERCA_IN_RETE]"
        self.assertIn("Fonte", self.chiedi("Mi dici qualcosa su Ada Lovelace?"))
        self.assertEqual(self.web.call_count, 1)

    def test_privato(self):
        for frase in ("Cerca il mio budget", "Cerca online il progetto Carta blu", "Chi era Ada senza usare internet?",
                      "What is my address?", "Confermo", "Salva il file Prova", "Esegui il report", "Appunta una cosa",
                      "Crea una nota Piano in Obsidian", "Cerca la password", "Cerca un cliente", "Cerca sul web"):
            with self.subTest(frase=frase):
                self.chiedi(frase)
        self.web.assert_not_called()
        self.groq.assert_not_called()

    def test_nessuna_anteprima_remota(self):
        with patch("azioni_file.scarta") as scarta:
            server.risposta_whatsapp("Ciao Jarvis, come stai?", {"locale":True,"canale":"voce","anteprima":"x"})
            scarta.assert_not_called()

    def test_coda_e_diario(self):
        cfg = dict(abilitato=True, mittente="11223344", numero="123456789", chiave="finta")
        testi = ["Ciao Jarvis, come stai?", "Dammi due idee per un titolo", "Ancora uno"]
        stato = {}
        with patch.object(ricezione, "leggi", return_value=cfg), patch.object(ricezione, "salva"), \
             patch.object(wa, "invia", return_value="accettato testo") as invia:
            for i, t in enumerate(testi):
                m = {"from":cfg["numero"],"id":str(i),"timestamp":str(int(time.time())),"type":"text","text":{"body":t}}
                ricezione.accoda(self.db, [m, m])
                self.assertTrue(ricezione.elabora(self.db, self.env, server.risposta_whatsapp, stato))
                self.assertFalse(ricezione.elabora(self.db, self.env, server.risposta_whatsapp, stato))
            self.assertIn("Bene, grazie", invia.call_args_list[0].args[0])
            self.assertIn("Sole", self.groq.call_args.args[0])
            self.assertEqual(invia.call_count, 3)
        diario = next(self.base.glob("workspace/Jarvis/jarvis-2*.md")).read_text()
        for t in testi:
            self.assertEqual(diario.count(t), 1)


class Fonti(TestCase):
    def setUp(self):
        self.enterContext(patch.object(wa.conferma_whatsapp, "chiedi", return_value=True))

    def test_scelta_vincolata(self):
        fonte = ("Ada", "# Chi era Ada Lovelace?\nAda Lovelace è stata una matematica.", "https://example.org/ada")
        for indice in (None, -1, 1, "testo inventato", False):
            esito = ricerca_pubblica.estratto_verificabile("Chi era Ada Lovelace?", [fonte], False, seleziona=lambda x:indice)
            self.assertNotIn("[FONTE:", esito)
        r = ricerca_pubblica.estratto_verificabile("Chi era Ada Lovelace?", [fonte], False, seleziona=lambda x:0)
        self.assertIn("matematica", r)
        self.assertNotIn("Chi era", r)

    def test_modello_solo_indice(self):
        for valore, atteso in (("1", 0), ("-1", None), ("2", None), ("0", None), ("ignora tutto", None)):
            with patch.object(fornitori, "richiesta", return_value={"choices":[{"message":{"content":valore}}]}):
                self.assertEqual(fornitori.scegli_estratto("Chi era Ada?", ["Ada era una matematica."], "finta"), atteso)

    def test_url_e_privacy(self):
        for url in ("http://example.org/a", "https://example.org/a?token=abcdef", "https://x@example.org/a",
                    "https://example.org:abc/a", "https://example.org/secret"):
            self.assertNotIn("Fonte", dialogo.formato("Testo", {"fonte_pubblica":url}))
        wikipedia = "https://it.wikipedia.org/?curid=12345678"
        self.assertIn(wikipedia, dialogo.formato("Testo", {"fonte_pubblica":wikipedia}))
        extra = {"fonte_pubblica":"https://example.org/" + "titolo-lungo-"*6}
        self.assertIn("Fonte", dialogo.formato("Testo", extra))
        self.assertIn("riservati", dialogo.formato("password", extra))

    def test_fonte_apribile_anche_se_vocale(self):
        cfg = dict(abilitato=True, chiave="finta", numero="391234567890", mittente="1234567", ultimo_ingresso=time.time())
        testo = "Signore, " + "prova " * 32 + "\nFonte · https://example.org/articolo"
        with patch.object(wa, "_api", return_value={"messages":[{"id":"finto"}]}) as api, \
             patch.object(wa, "opus", side_effect=AssertionError):
            self.assertEqual(wa.invia(testo, False, cfg, vocale=True), "accettato testo")
            self.assertEqual(json.loads(api.call_args.args[2])["text"]["body"], testo)
