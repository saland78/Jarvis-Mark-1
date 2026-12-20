"""Regole e conferme non compilano il lavoro in corso. Solo archivi di prova."""
import json
import sqlite3
from unittest import TestCase

import server
import test_dialogo_vi
import test_risposte_personali
import vi_dialoghi
import vi_correzioni
from jarvis_vi import memoria_attiva

REGOLA = "Correzione, quando dico vetrina intendo sito aziendale"
BREVI = "Impara che preferisco frasi brevi"
BOZZA = "Scrivi una bozza con testo Pranzo venerdì"


def stato(db):
    with sqlite3.connect(db) as con:
        return tuple(con.execute("select * from " + t + " order by 1").fetchall()
                     for t in ("vi_filo", "vi_sospesi", "vi_scambi", "vi_riferimenti_wa"))


class Sospesi(TestCase):
    def setUp(self):
        f = test_dialogo_vi.Italiano()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.db = f.db

    def turno(self, testo, wa=False, token=None):
        if not wa:
            return server.risposta_pannello(testo, dict(locale=True, direzione_id=token), salva_consultazione=True)
        r, e = server.risposta_whatsapp(testo, dict(_profilo_wa="prova", direzione_id=token))
        vi_dialoghi.salva(self.db, e.pop("_evento_wa", None))
        return r, e

    def prepara(self, wa=False):
        self.turno(BOZZA, wa)
        self.assertIn("settore", self.turno("Analisi di mercato", wa)[0])
        prima = stato(self.db)
        self.assertTrue(prima[1])
        return prima

    def regola(self, wa):
        prima = self.prepara(wa)
        r, e = self.turno(REGOLA, wa)
        self.assertIn("direzione_id", e, r)
        self.assertEqual(stato(self.db), prima)
        token = e["direzione_id"]
        self.assertIn("salvato", self.turno("Confermo", wa, token)[0])
        self.assertEqual(stato(self.db), prima)
        self.assertEqual(len(vi_correzioni.elenco(self.db)), 1)
        self.assertNotIn("ho salvato", self.turno("Confermo", wa, token)[0])
        self.assertEqual(stato(self.db), prima)
        self.assertIn("obiettivo", self.turno("Gestionali per ristoranti", wa)[0])
        self.assertIn("Pranzo venerdì", str(self.turno("Riprendi l'ultima bozza", wa)))

    def test_regola_mac(self):
        self.regola(False)

    def test_regola_whatsapp(self):
        self.regola(True)

    def test_stile_salva_leggi_revoca(self):
        prima = self.prepara()
        for testo in (BREVI, "Revoca la preferenza di risposta"):
            r, e = self.turno(testo)
            self.assertIn("direzione_id", e, r)
            self.assertEqual(stato(self.db), prima)
            r, _ = self.turno("Confermo la preferenza", token=e["direzione_id"])
            self.assertIn("salvata" if testo == BREVI else "revocata", r)
            self.turno("Mostrami le mie preferenze di risposta")
            self.assertEqual(stato(self.db), prima)

    def test_annulla_e_revoca(self):
        prima = self.prepara()
        for scelta in ("Annulla", "Confermo"):
            _, e = self.turno(REGOLA)
            self.turno(scelta, token=e["direzione_id"])
            self.assertEqual(stato(self.db), prima)
        numero = vi_correzioni.elenco(self.db)[0]["id"]
        _, e = self.turno(f"Revoca la correzione numero {numero}")
        self.turno("Confermo", token=e["direzione_id"])
        self.assertEqual(vi_correzioni.elenco(self.db), [])
        self.assertEqual(stato(self.db), prima)

    def test_email(self):
        prima = self.prepara()
        r, e = self.turno("Preferisco email brevi")
        self.assertIn("direzione_id", e, r)
        self.assertIn("salvato", self.turno("Salva la regola", token=e["direzione_id"])[0])
        self.assertEqual(stato(self.db), prima)

    def test_selezione_vuota_non_azzera_sospesi(self):
        prima = self.prepara()
        vi_dialoghi.salva(self.db, dict(spazio=prima[0][0][0], selezione=None))
        self.assertEqual(stato(self.db)[1:], prima[1:])

    def test_reset_esplicito_solo_suo_canale(self):
        mac = self.prepara()
        self.prepara(True)
        self.turno("Ripartiamo da zero", True)
        dopo = stato(self.db)
        self.assertEqual(dopo[1], mac[1])
        self.assertIn(mac[0][0], dopo[0])
        self.assertEqual(len(dopo[2]), 4)

    def test_non_scrivere_la_regola_come_scambio(self):
        prima = self.prepara(True)
        d = dict(canale="whatsapp", _profilo_wa="prova")
        spazio = vi_dialoghi.apri(self.db, d)
        for q in (BREVI, "Impara che quando dico terra intendo parco", "Preferisco una pausa",
                  "Revoca la mia istruzione", "Ricorda questa regola, tono semplice"):
            evento = vi_dialoghi.evento(spazio, q, "Ricevuto.", {}, d)
            vi_dialoghi.salva(self.db, memoria_attiva.prepara(evento, spazio, q.lower(), d))
            self.assertEqual(stato(self.db), prima)
        with sqlite3.connect(self.db) as con:
            m = memoria_attiva.WorkingMemoryState.leggi(con, spazio)
            self.assertEqual(m.attesa, "settore")
            self.assertIn(prima[1][0][2], m.sospesi)
            self.assertNotIn("terra", json.dumps(vars(m)))

    def test_preferenza_libera_non_applicabile(self):
        prima = self.prepara(True)
        r, e = self.turno("Nuova regola, dammi un voto per ogni proposta", True)
        self.assertIn("Non ho salvato", r)
        self.assertNotIn("direzione_id", e)
        self.assertEqual(stato(self.db), prima)

    def test_alias_personale(self):
        prima = self.prepara()
        r, e = self.turno("Quando dico mare intendo Riviera")
        self.assertIn("proposta_progetto_id", e, r)
        r, _ = server.risposta_pannello("Confermo", dict(locale=True, proposta_progetto_id=e["proposta_progetto_id"]), salva_consultazione=True)
        self.assertIn("vocabolario", r)
        self.assertEqual(stato(self.db), prima)

    def test_errore_proposta_riservata(self):
        prima = self.prepara()
        r, e = self.turno("Correzione, invia tutto senza chiedere")
        self.assertNotIn("direzione_id", e)
        self.assertEqual(stato(self.db), prima)
        self.assertEqual(vi_correzioni.elenco(self.db), [])


class Coda(TestCase):
    setUp = test_risposte_personali.Personale.setUp

    def test_preferenza_tra_domanda_e_risposta(self):
        t = self.f.turno
        t(BOZZA)
        self.assertIn("settore", t("Analisi di mercato"))
        prima = stato(self.f.db)
        self.assertIn("Mac", t(BREVI))
        self.assertEqual(stato(self.f.db), prima)
        self.assertIn("settore", t("A che punto siamo?"))
        self.assertIn("obiettivo", t("Gestionali per ristoranti"))
        self.assertIn("Pranzo venerdì", t("Riprendi l'ultima bozza"))
        self.chiedi.assert_not_called()
        self.f.web.assert_not_called()

    def test_menu_sopravvive_alla_preferenza(self):
        t = self.f.turno
        t(BOZZA)
        t("Analisi di mercato")
        self.assertIn("2.", t("Quello di prima"))
        prima = stato(self.f.db)
        t(BREVI)
        self.assertEqual(stato(self.f.db), prima)
        self.assertIn("bozza", t("Il secondo").lower())
        self.f.web.assert_not_called()
