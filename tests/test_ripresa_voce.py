"""Prove di riavvio senza accesso a servizi esterni o invii reali."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import canale_whatsapp as wa
import direzione
import normalizzazione_voce as voce
import ricezione_whatsapp as ricezione
import server
import vi_correzioni
import vi_ripresa as ripresa
import voce_scelta
from archivio_locale import connessione


class Ripresa(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = str(root / "db")
        self.env = dict(
            JARVIS_MARK_III_CRONOLOGIA=self.db,
            JARVIS_SCRITTURA_VAULT="1",
            JARVIS_DIARIO="1",
            JARVIS_OBSIDIAN_VAULT=str(root),
            JARVIS_VAULT_LETTURA=str(root),
        )
        self.enterContext(patch.multiple(server, PERSONALE=True, MARK_V=True, env=self.env))
        for f in ("_ragiona", "_ricerca_locale", "chiedi"):
            self.enterContext(patch.object(server, f, side_effect=AssertionError))
        self.cfg = dict(abilitato=True, mittente="11223344", numero="123456789", chiave="finta")
        self.enterContext(patch.object(ricezione, "leggi", return_value=self.cfg))
        self.enterContext(patch.object(ricezione, "salva"))
        self.invia = self.enterContext(patch.object(wa, "invia", return_value="accettato testo"))
        self.enterContext(patch.object(direzione, "_SESSIONI", {}))
        self.enterContext(patch.object(vi_correzioni, "_attesa", {}))

    def audio(self, testo):
        # Coda e router reali, senza Internet. Si simula solo il confine audio/Meta.
        m = dict(
            id=str(self.invia.call_count),
            timestamp=int(time.time()),
            type="audio",
            audio={"id": "prova"},
            **{"from": self.cfg["numero"]},
        )
        ricezione.accoda(self.db, [m])
        direzione._SESSIONI.clear()
        with patch.object(ricezione, "trascrivi", return_value=testo):
            self.assertTrue(ricezione.elabora(self.db, self.env, server.risposta_whatsapp, {}))
        return self.invia.call_args.args[0]

    def test_vocale_reale_e_varianti(self):
        for frase in (
            "preparo una mella per uno tella",
            "prepara un amel perunotele.",
            "prepara una meril per un hotel.",
            "Preparami un'e-mail per un albergo",
        ):
            self.assertIn("soggiorno", self.audio(frase))
            self.assertEqual(voce.normalizza(frase).normalizzato, frase)
        self.assertIn("più breve", self.audio("Jarvis, rendi la più breve per favore."))

    def test_ristorante_con_errore_di_trascrizione(self):
        originale = "Almeno prepara una male per un ristorante."
        self.assertIn("tavoli", self.audio(originale))
        self.assertIn("giovedì", self.audio("Aggiungi alla bozza Ci sentiamo giovedì"))
        ripresa = self.audio("Riprendi l’ultima bozza")
        self.assertIn("tavoli", ripresa)
        self.assertIn("giovedì", ripresa)
        self.assertEqual(voce.normalizza(originale).normalizzato, originale)
        self.assertFalse(voce.bozza_dettata("Almeno prepara una male per un ristorante e inviala"))
        self.assertFalse(voce.bozza_dettata("Mi fa male il piede"))
        self.assertFalse(voce.bozza_dettata("Non preparare una male per un ristorante"))

    def test_non_interpretare_altre_azioni(self):
        for frase in (
            "Non preparare una mail per un hotel",
            "Invia una mail per un hotel",
            "Confermo",
            "Appunta prepara una mail per un hotel",
            "Prepara una mail per un hotel e inviala",
            "Scrivi una mail per un hotel di Roma",
            "Scrivi una mail per un hotel con testo Ciao",
        ):
            self.assertFalse(voce.bozza_dettata(frase))

    def test_seconda_lettura_solo_per_bozze(self):
        m = {"type": "audio", "audio": {}}
        for tentativo in ("confermo", "invia", "prepara una mail per un hotel"):
            with (
                patch.object(wa, "scarica_vocale", return_value=b"test"),
                patch("audio_bilingue.trascrivi", side_effect=["Prepara una melina", tentativo]),
            ):
                self.assertEqual(
                    ricezione.trascrivi(m, {}), tentativo if "hotel" in tentativo else "Prepara una melina"
                )

    def test_il_nome_del_mac_resta_nella_voce(self):
        self.assertEqual(
            voce_scelta.prepara_testo("Signore, ho salvato la correzione sul mac."),
            "Signore, ho salvato la correzione sul Mac.",
        )
        self.assertEqual(voce_scelta.filtra("Hello, your Mac is ready."), voce_scelta.avviso())

    def test_due_canali_con_ripresa(self):
        r = server.risposta_pannello(
            "correzione nelle bozze usa salve invece di buongiorno", dict(dettato=True)
        )
        self.assertFalse(vi_correzioni.elenco(self.db))
        server.risposta_pannello("confermo", dict(dettato=True, direzione_id=r[1]["direzione_id"]))
        prima = self.audio("Prepara una mail per un hotel")
        dopo = self.audio("Rendila più breve")
        self.assertIn("Salve, sono Andrea", dopo)
        self.assertIn("soggiorno", dopo)
        self.assertLess(len(dopo), len(prima))
        self.assertNotIn("Progetto siti", dopo)
        self.assertEqual(self.invia.call_count, 2)

    def test_trasporto_fallito(self):
        self.invia.return_value = "rifiutato 400"
        self.audio("Prepara una mail per un hotel")
        self.assertNotIn("soggiorno", self.audio("Accorciala"))

    def test_altro_utente(self):
        self.audio("Prepara una mail per un hotel")
        self.cfg["numero"] = "123456780"
        self.assertNotIn("soggiorno", self.audio("Accorciala"))

    def test_cambio_argomento(self):
        self.audio("Prepara una mail per un hotel")
        self.audio("Chi sono?")
        self.assertNotIn("soggiorno", self.audio("Rendila più breve"))

    def test_conferme_non_ripristinate(self):
        self.audio("Correzione nelle bozze usa Salve invece di Buongiorno")
        self.audio("Confermo")
        self.assertFalse(vi_correzioni.elenco(self.db))

    def test_ripresa_sulla_stessa_scheda(self):
        r = server.risposta_pannello("Scrivi una mail per un ristorante di Provanome con automazione", {})
        token = r[1]["direzione_id"]
        direzione._SESSIONI.clear()
        with connessione(self.db, ()) as con:
            righe = str([tuple(x) for x in con.execute("SELECT * FROM vi_ripresa")])
            self.assertNotIn("provanome", righe.lower())
            self.assertNotIn(token, righe)
        d = server.risposta_pannello("Rendila più breve", dict(direzione_id=token))[1]
        self.assertIn("tavoli", d["dati_pannello"]["testo"])
        self.assertIn("automatizzare", d["dati_pannello"]["testo"])

    def test_riferimento_legacy_senza_scadenza_monouso(self):
        tema = ripresa.bozza("mail hotel", "Blu")
        self.assertEqual(ripresa.comando(tema, "Alfa"), "")
        ripresa.salva(self.db, "whatsapp", "abc", tema)
        self.assertFalse(ripresa.consuma(self.db, "scrivania", "abc"))
        self.assertTrue(ripresa.consuma(self.db, "whatsapp", "abc"))
        self.assertFalse(ripresa.consuma(self.db, "whatsapp", "abc"))
        ripresa.salva(self.db, "whatsapp", "abc", tema)
        with patch.object(ripresa.time, "time", return_value=time.time() + 601):
            self.assertTrue(ripresa.consuma(self.db, "whatsapp", "abc"))
            self.assertFalse(ripresa.consuma(self.db, "whatsapp", "abc"))

    def test_solo_temi_ammessi(self):
        for t in (dict(tipo="agenda"), dict(tipo="meteo", citta="Roma", giorno="domani")):
            ripresa.salva(self.db, "whatsapp", "a", dict(t, promozione_id="test", testo="segreto"))
            r = ripresa.consuma(self.db, "whatsapp", "a")
            r.pop("ora")
            self.assertEqual(r, t)
        ripresa.salva(self.db, "whatsapp", "a", dict(tipo="ricerca", domanda="test"))
        self.assertFalse(ripresa.consuma(self.db, "whatsapp", "a"))

    def test_settimane_dopo_sul_numero_autorizzato(self):
        originale = self.audio("Prepara una mail per un ristorante")
        aggiunta = self.audio("Aggiungi alla bozza Ci sentiamo venerdì.")
        self.assertIn("Ci sentiamo venerdì.", aggiunta)
        with connessione(self.db, ()) as c:
            c.execute("UPDATE vi_scambi SET istante=istante-?", (21 * 86400,))
        breve = self.audio("rende la più breve.")
        self.assertIn("venerdì", breve)
        self.assertIn("tavoli", breve)
        self.assertNotIn("Progetto siti", breve)
        self.audio("Chi sono?")
        self.assertIn("Ci sentiamo venerdì.", self.audio("Riprendi la bozza di 21 giorni fa"))
        self.assertIn("#1", self.audio("Cronologia delle bozze"))
        self.assertIn(originale.split("\n\n", 1)[1], self.audio("Riprendi la bozza numero 1"))
        self.assertNotIn("tavoli", server.risposta_pannello("Riprendi l'ultima bozza", {})[0])

    def test_rifiuto_conserva_ultima_versione_accettata(self):
        self.audio("Scrivi una bozza con testo Confermiamo giovedì")
        self.invia.return_value = "rifiutato 400"
        self.audio("Nella bozza sostituisci giovedì con venerdì")
        self.invia.return_value = "accettato vocale"
        r = self.audio("Riprendi l’ultima bozza")
        self.assertIn("giovedì", r)
        self.assertNotIn("venerdì", r)
        self.cfg["mittente"] = "99887766"
        self.assertNotIn("giovedì", self.audio("Riprendi l'ultima bozza"))

    def test_agenda_whatsapp_nuova_richiesta_dopo_trenta_giorni(self):
        with patch("calendario_jarvis.rispondi", side_effect=["Vecchio impegno", "Nuovo impegno"]) as agenda:
            self.audio("Ho appuntamenti oggi?")
            with connessione(self.db, ()) as c:
                c.execute("UPDATE vi_scambi SET istante=istante-?", (30 * 86400,))
            self.assertIn("Nuovo impegno", self.audio("E domani?"))
            agenda.assert_called_with("ho appuntamenti domani")
            self.assertIn("Vecchio impegno", self.audio("Di cosa parlavamo?"))
            self.assertEqual(agenda.call_count, 2)
