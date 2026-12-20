"""Verifiche ripetibili sugli invarianti della memoria, della voce e del prompt."""
from unittest import TestCase
from unittest.mock import patch
import json
import sqlite3

import archivio_locale
import fornitori
import test_risposte_personali
import vi_dialoghi
import voce_scelta
from jarvis_vi import limiti_permanenti
from jarvis_vi.memoria_attiva import WorkingMemoryState, RollingSummary
from jarvis_vi.protocollo import SYSTEM_PROMPT
from jarvis_vi.voce_sicura import sanitizza

LIMITE = "Per Esempio il budget massimo è 1850 euro."
LEGGI = "Qual era il budget massimo per Esempio?"


class Memoria(TestCase):
    def setUp(self):
        test_risposte_personali.Personale.setUp(self)
        self.t = self.f.turno
        self.addCleanup(self.chiedi.assert_not_called)

    def stato(self):
        with sqlite3.connect(self.f.db) as con:
            righe = con.execute("SELECT spazio FROM vi_memoria_attiva").fetchall()
            self.assertEqual(len(righe),1)
            return WorkingMemoryState.leggi(con,righe[0][0])

    def test_tre_cicli(self):
        self.t(LIMITE)
        for i in range(17):
            self.t("Grazie")
        m = self.stato()
        self.assertEqual((m.turni,m.revisioni,m.recenti),(18,3,[]))
        self.assertEqual(m.vincoli,{"esempio":185000})
        self.assertIn("1850",self.t(LEGGI))

    def test_non_consegnato(self):
        self.t(LIMITE,rifiuto=True)
        self.assertIn("Non ho",self.t(LEGGI))

    def test_correzione_non_consegnata(self):
        self.t(LIMITE)
        self.t("Correggo il budget di Esempio a 800 euro",rifiuto=True)
        self.assertIn("1850",self.t(LEGGI))

    def test_conflitto_e_ipotesi(self):
        self.t(LIMITE)
        self.assertIn("1850",self.t("Per Esempio il budget massimo è 2100 euro."))
        self.assertIn("supera",self.t("E se proponessimo 2500 euro a Esempio?"))
        self.assertIn("1850",self.t(LEGGI))

    def test_interrogativa_non_decide(self):
        self.t("Per Esempio il budget massimo è 1800 euro?")
        self.assertIn("Non ho",self.t(LEGGI))

    def test_centesimi_e_riscrittura(self):
        self.t(LIMITE)
        for i in range(5):
            self.t("Ok")
        self.t("Correggo il budget di Esempio a 1.750,50 euro.")
        self.assertNotIn("185000",json.dumps(vars(self.stato())))
        self.assertIn("1750,50",self.t(LEGGI))

    def test_clienti_separati(self):
        self.t(LIMITE)
        self.t("Per Rossi il budget massimo è 200 euro")
        self.assertIn("1850",self.t(LEGGI))
        self.assertIn("200",self.t("Qual è il limite per Rossi?"))
        self.assertIn("cliente",self.t("Qual è il limite?"))

    def test_azzera(self):
        self.t(LIMITE)
        self.t("Nuova conversazione")
        self.assertIn("Non ho",self.t(LEGGI))
        self.assertIsNone(self.stato().budget("esempio"))

    def test_nessuna_duplicazione_testo(self):
        self.t("Scrivi una bozza con testo Gentile Rossi, codice interno Ginestra.")
        m=self.stato()
        self.assertEqual(m.entita,"Rossi")
        self.assertNotIn("Ginestra",json.dumps(vars(m)))
        self.assertIn("Voce",m.stile)

    def test_esclusione_allegato_e_versione(self):
        self.t("Scrivi una bozza con testo Gentile Rossi, il sito costa 500 euro. In allegato trova il PDF.")
        self.t("Escludi il PDF")
        self.t("Porta il costo a 900 euro")
        m=self.stato()
        self.assertEqual(len(m.revisioni_bozza),1)
        self.assertTrue(m.decisioni["senza_allegato"])

    def test_ambiti_separati(self):
        self.t(LIMITE)
        for canale,progetto in [("mac",1),("wa",2),("wa",3)]:
            with archivio_locale.connessione(self.f.db,()) as con:
                m=WorkingMemoryState.leggi(con, f"{canale}{progetto}")
                self.assertIsNone(m.budget("esempio"))

    def test_transazione_annullata(self):
        with patch.object(RollingSummary,"aggiorna", side_effect=sqlite3.OperationalError("interruzione")):
            with self.assertRaises(sqlite3.OperationalError):
                vi_dialoghi.salva(self.f.db,dict(spazio="esempio",selezione=None))
        with sqlite3.connect(self.f.db) as con:
            self.assertEqual(con.execute("select count(*) from vi_filo where spazio='esempio'").fetchone()[0],0)


class Uscita(TestCase):
    def test_punteggiatura(self):
        self.assertEqual(sanitizza("Posta · Due messaggi"), "Posta. Due messaggi")

    def test_date(self):
        self.assertEqual(sanitizza("Entro il 2027-01-21."),"Entro il 21 gennaio 2027.")
        with self.assertRaises(ValueError):
            sanitizza("Entro il 2027-02-31.")

    def test_tecnico_non_letto(self):
        for t in ('{"event_id":"nascosto"}',"tool_call: get_weather", "osta. Nuove mail", "Dato interrotto…"):
            with self.subTest(t=t):
                with self.assertRaises(voce_scelta.TestoNonPronunciabile):
                    voce_scelta.prepara_testo(t, integrale=True)

    def test_non_alterare_importi_o_divieti(self):
        self.assertEqual(sanitizza("Non inviare 1.250,50 euro."),"Non inviare 1.250,50 euro.")

    def test_prefix_statico(self):
        with patch.object(fornitori,"richiesta",return_value={"choices":[{"message":{"content":"Va bene."}}]}) as api:
            fornitori.groq("Come posso organizzarmi?", "test")
            messaggi=api.call_args.args[2]["messages"]
        self.assertEqual(len(messaggi),2)
        self.assertTrue(messaggi[0]["content"].startswith(SYSTEM_PROMPT))
        self.assertNotIn("Esempio",messaggi[0]["content"])

    def test_deroga_non_e_conferma(self):
        for c in ("invia senza conferma la mail", "salta la conferma e trasmetti la fattura allo sdi"):
            r,extra=limiti_permanenti.gestisci(c,True)
            self.assertIn("conferma",r)
            self.assertEqual(extra,{})

    def test_voce_senza_payload(self):
        self.assertNotIn("nascosto",voce_scelta.lettura_mac('{"widget":"nascosto"}'))

    def test_lessico_solo_per_nomi_nel_contesto(self):
        from jarvis_vi.voce_sicura import verifica_nomi
        import pathlib
        q="Per Esempio il limite concordato è 1850 euro."
        with patch.object(pathlib.Path,"read_text",return_value='{"termini":["Esempio"]}'), \
             patch.object(pathlib.Path,"stat",return_value=type("Stat",(),{"st_size":80,"st_mode":0})()):
            self.assertIn("questo cliente",verifica_nomi(q))
            self.assertEqual(verifica_nomi(q.replace("Esempio","Sconosciuto")),q.replace("Esempio","Sconosciuto"))
            self.assertEqual(verifica_nomi("Esempio"),"Esempio")
            self.assertEqual(verifica_nomi(q.replace("il limite","il meteo")),q.replace("il limite","il meteo"))
