"""Verifica il risultato e i passaggi tra moduli. Rete e trasporto simulati."""
from itertools import permutations
import sqlite3
from unittest import TestCase
from unittest.mock import patch

import direzione
import server
import sviluppo_clienti as sviluppo
import test_risposte_personali
import vi_dialoghi

APRI = "Ciao Jarvis trovami nuovi clienti"
SEGUITO = "Automazioni ai a Modena per pmi"
GENERICO = "che cosa vorrebbe sapere o fare al riguardo"
IMPRESA = dict(nome="Esempio", fonte="https://officina.example.org/",
               evidenza="Siamo una PMI di Modena. Lavorazioni su disegno e preventivi online.")


class Commerciale(TestCase):
    def setUp(self):
        test_risposte_personali.Personale.setUp(self)
        self.t = self.f.turno
        self.siti = self.enterContext(patch.object(sviluppo, "_siti", return_value=[IMPRESA]))
        self.enterContext(patch.object(sviluppo.aziende_locali, "cerca", return_value=[]))
        self.prima = self.enterContext(patch.object(sviluppo.commerciale, "fonti_preventive", return_value=(set(), {})))
        self.addCleanup(self.f.web.assert_not_called)
        self.addCleanup(self.chiedi.assert_not_called)

    def verifica(self, r):
        self.assertNotIn(GENERICO, r)
        self.siti.assert_called_once()
        p = self.siti.call_args.args[0]
        self.assertEqual((p.settore,p.zona,p.automazione), ("pmi","modena",True))
        self.assertIn("officina.example.org", r)
        self.assertNotIn("prenotazioni", r)

    def test_chat_esatta_senza_sessione(self):
        self.assertIn("settore", self.t(APRI))
        self.siti.assert_not_called()
        self.verifica(self.t(SEGUITO))

    def test_unica_frase(self):
        self.verifica(self.t("Cercami cinque PMI a Modena per proporre automazioni AI"))

    def test_preferenza_tra_due_risposte(self):
        self.t(APRI)
        self.t("Automazioni AI")
        self.t("Impara che preferisco frasi brevi")
        self.t("A Modena")
        r = self.t("A che punto siamo?")
        self.assertIn("modena", r.lower())
        self.assertIn("automaz", r.lower())
        self.siti.assert_not_called()
        self.verifica(self.t("Piccole e medie imprese"))

    def test_canale_mac(self):
        def mac(q):
            return server.risposta_pannello(q, {"locale":True}, salva_consultazione=True)[0]
        mac(APRI)
        self.assertNotIn(GENERICO, mac(SEGUITO))
        self.siti.assert_called_once()
        self.assertTrue(self.siti.call_args.args[0].automazione)

    def test_non_contaminare_profili(self):
        self.t(APRI)
        assert self.f.stato()[-1][2].get("tipo") == "ricerca_clienti"
        for d in [dict(canale="whatsapp",_profilo_wa="altro"),dict(locale=True)]:
            vi_dialoghi.apri(self.f.db,d)
            self.assertEqual(d["dialogo"], {})
        self.siti.assert_not_called()

    def test_messaggio_rifiutato(self):
        self.t(APRI,rifiuto=True)
        self.assertEqual(self.f.stato(), [])
        self.t(SEGUITO)
        self.siti.assert_not_called()

    def test_dati_riservati_e_blocchi(self):
        for q in ["PMI a Modena senza internet", "PMI a Modena non cercare",
                  "PMI a Modena per utente@example.org", "invia una mail alle PMI a Modena",
                  "no", "ok", "confermo", "non salvare"]:
            with self.subTest(q=q):
                self.t(APRI)
                self.t(q)
                self.siti.assert_not_called()

    def test_azzera(self):
        self.t(APRI)
        self.t("Ripartiamo da zero")
        self.t(SEGUITO)
        self.siti.assert_not_called()

    def test_cambio_e_ripresa(self):
        self.t(APRI)
        self.t("Scrivi una bozza con testo Pranzo venerdì")
        self.assertIn("Pranzo venerdì",self.t("Rileggi la bozza"))
        self.siti.assert_not_called()
        self.assertIn("settore",self.t("Riprendiamo la ricerca clienti").lower())
        self.verifica(self.t(SEGUITO))

    def test_due_zone(self):
        self.t(APRI)
        r=self.t("PMI a Modena o a Bologna per automazioni")
        self.siti.assert_not_called()
        self.assertIn("?", r)
        self.assertNotIn(GENERICO, r)
        self.verifica(self.t("A Modena"))

    def test_rettifica_e_quantita(self):
        self.t("Trovami tre nuovi clienti a Bologna per automazioni")
        self.t("Anzi a Modena")
        self.verifica(self.t("PMI"))
        self.assertEqual(self.siti.call_args.args[0].quanti,3)

    def test_storico(self):
        self.prima.return_value=({"officina.example.org"},{})
        self.t(APRI)
        r=self.t(SEGUITO)
        self.siti.assert_called_once()
        self.assertNotIn("officina.example.org",r)
        self.assertNotIn("trovato 1",r)

    def test_no_deduzioni_pmi(self):
        self.siti.return_value=[dict(IMPRESA,evidenza=t) for t in
            ("Servizi per PMI a Modena, preventivi online", "Siamo una PMI di Roma. Preventivi online",
             "Officina a Modena, servizi per aziende")]
        self.t(APRI)
        r=self.t(SEGUITO)
        self.siti.assert_called_once()
        self.assertNotIn("officina.example.org",r)
        self.assertIn("PMI",r)

    def test_nessuna_ricerca_automatica_dopo_successo(self):
        self.t(APRI)
        self.verifica(self.t(SEGUITO))
        self.t("Grazie")
        self.siti.assert_called_once()

    def test_ripresa_mercato(self):
        self.t("Analisi di mercato")
        self.t(APRI)
        self.verifica(self.t(SEGUITO))
        self.assertIn("settore",self.t("Riprendiamo l'analisi di mercato").lower())

    def test_retrocompatibile(self):
        self.t(APRI)
        with sqlite3.connect(self.f.db) as db:
            db.execute("update vi_scambi set tema='{}',risposta=?",
                ("Non ho cercato né contattato nessuno. A quale settore vuole proporre il servizio? In quale città o regione? Quale servizio intende proporre?",))
        self.verifica(self.t(SEGUITO))


def caso(parti):
    def prova(self):
        self.t(APRI)
        self.verifica(self.t(" ".join(parti)))
    return prova


for indice, parti in enumerate(permutations(("per PMI", "a Modena", "automazioni AI"))):
    setattr(Commerciale, f"test_ordine_{indice}", caso(parti))


class Trasversali(TestCase):
    def setUp(self):
        test_risposte_personali.Personale.setUp(self)
        self.enterContext(patch.object(sviluppo.aziende_locali, "cerca", return_value=[]))

    def test_pagine_e_bozza_senza_rete(self):
        def pagina(url, limite=250_000):
            if url.startswith(sviluppo.fonti._RICERCA):
                return url, '<a class="result-link" href="https://officina.example.org/">Officina</a>'
            self.assertEqual(url,"https://officina.example.org/")
            return url, '<html><title>Officina</title><p>Siamo una PMI di 36123 Modena. Preventivi online. P.IVA IT00000000000.</p></html>'

        with patch.object(sviluppo.commerciale,"fonti_preventive",return_value=(set(),{})), \
                patch.object(sviluppo.fonti,"_pagina_pubblica",side_effect=pagina) as web:
            t=self.f.turno
            t(APRI)
            web.assert_not_called()
            self.assertIn("officina.example.org", t(SEGUITO))
            self.assertEqual(web.call_count,5)
            testo=t("Mostrami la bozza 1")
            self.assertIn("automatizzare",testo)
            self.assertIn("andreadesign.it",testo)
            self.assertNotIn("prenotazioni",testo)
            self.assertEqual(web.call_count,5)
            self.chiedi.assert_not_called()

    def test_cambio_intento_non_cerca(self):
        from jarvis_vi import ricerca_clienti as rc
        attesa=sviluppo.interpreta("Trovami PMI per automazioni")
        for testo in ("Sono a Modena per un appuntamento", "Domani a Modena", "A Mario Rossi",
                      "Ho un cliente a Modena", "A Modena non cercare", "Riunione a Modena",
                      "Come vai a Modena?", "Il meteo di Modena", "Parlami di Modena"):
            with self.subTest(testo=testo):
                self.assertIsNone(rc.integra(testo,attesa))

    def test_risposta_cliente_non_significa_documenti(self):
        t=self.f.turno
        t("Analisi di mercato")
        r=t("La Esempio ha risposto al mio preventivo?")
        self.assertNotIn("elenco",r)
        self.assertIn("Mac",r)
        self.assertIn("mail",r.lower())
        self.assertIn("settore", t("Riprendiamo l'analisi di mercato").lower())
        self.f.web.assert_not_called()

    def test_non_interpretare_informazioni_come_prospect(self):
        for t in ("Cerca cosa sono le PMI a Modena", "Cerca notizie sulle PMI a Modena",
                  "Trova la definizione di PMI", "Cerca contributi per PMI a Modena"):
            self.assertIsNone(sviluppo.interpreta(t))

    def test_chiarimento_utile_senza_perdere_attesa(self):
        import dialogo_whatsapp
        for tema, parola in [
            (dict(tipo="analisi_mercato",attesa="settore"), "settore"),
            (dict(tipo="preventivo",attesa="durata"), "durata"),
            (dict(tipo="offerta",attesa="cliente"), "cliente"),
            (dict(tipo="editoria",attesa="eta"), "età"),
        ]:
            with self.subTest(tema=tema):
                r,_=dialogo_whatsapp.rispondi("Mah vediamo",dict(dialogo=tema),None,None)
                self.assertIn(parola,r.lower())

    def test_citta_iniziale_ambigua(self):
        with patch.object(sviluppo,"_siti",return_value=[]) as siti, \
                patch.object(sviluppo.commerciale,"fonti_preventive",return_value=(set(),{})):
            r=self.f.turno("Trovami PMI a Modena o a Bologna per automazioni")
            siti.assert_not_called()
            self.assertIn("?",r)

    def test_venti_limite_poi_correzione(self):
        with patch.object(sviluppo,"_siti",return_value=[]) as siti, \
                patch.object(sviluppo.commerciale,"fonti_preventive",return_value=(set(),{})):
            t=self.f.turno
            self.assertIn("venti",t("Cerca 30 PMI a Modena per automazioni"))
            siti.assert_not_called()
            t("Facciamo cinque")
            siti.assert_called_once()
            self.assertEqual(siti.call_args.args[0].quanti,5)
