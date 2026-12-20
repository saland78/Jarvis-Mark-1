"""Prove degli ingressi vocali senza accesso a Meta o al diario personale."""
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

from archivio_locale import connessione
import dettatura_locale as det
import motore_stt as st
import ricezione_whatsapp as wa
import server


def mac():
    h = Mock(rfile=BytesIO(b"audio"))
    h.headers.get_content_type.return_value = "audio/webm"
    h._json.side_effect = lambda risposta, codice=200: (codice, risposta)
    return server.H._trascrivi(h, 5)


def frase(testo):
    with patch.object(det, "trascrivi", return_value=(testo, True)):
        return mac()[1]


class Microfono(unittest.TestCase):
    def test_sola_pausa(self):
        for t in ("MMMM… Ehm.", "Mmh, uhmmm!", "[rumore]", "Ehm... (sospiro)", "Hmm?", "Mh mh", "Eeehm.", "Mm-hmm.", "M m m"):
            with self.subTest(t=t):
                self.assertEqual(frase(t), dict(ignorato=True, testo="", sveglia=False, concorde=False))

    def test_esitazione_nella_domanda(self):
        for a,b in (("Ehm... che tempo farà, mmmm, domani?", "che tempo farà domani?"),
                    ("Prepara ehm una mail per un ristorante", "Prepara una mail per un ristorante"),
                    ("Mmm, non inviare niente", "non inviare niente"),
                    ("Ehm, scrivi una bozza con testo Ehm, ci vediamo", "scrivi una bozza con testo Ehm, ci vediamo")):
            dati = frase(a)
            self.assertEqual(dati["testo"], b)
            self.assertFalse(dati["concorde"])

    def test_non_costruire_assensi(self):
        for t in ("Ehm sì", "mmm confermo", "Conferma codice uno ehm due tre quattro cinque sei",
                  "ehm procedi", "mmm invia", "ehm salva il file"):
            dati = frase(t)
            self.assertIn(dati["testo"], (t, ""))
            self.assertFalse(dati["concorde"])

    def test_parole_utili_e_dettati(self):
        for t in ("No", "Sì", "è", "e", "Stop", "il primo", "2 mm di pioggia", "tre mm", "10mm",
                  "Apri mmm.pdf", "Come si scrive «ehm»?", "Aggiungi alla bozza ehm, no",
                  "Crea il file X.txt con testo Ehm!", "Scrivi una nota: mmm...", "Appunta ehm.",
                  "la mamma è qui", "Jarvis sveglia", "Ehm@example.it", "Cerca il file /tmp/ehm"):
            self.assertEqual(frase(t)["testo"], t)

    def test_segnale_prima_del_riconoscitore(self):
        for x in (np.zeros(16000), 2500*np.sin(np.arange(16000)*2*np.pi*100/16000),
                  np.random.default_rng(42).normal(0, 1000, 16000), np.r_[np.zeros(15999), 30000]):
            pcm = x.astype("<i2").tobytes()
            with self.subTest(picco=x.max()), patch("subprocess.run",return_value=Mock(stdout=pcm)), \
                 patch.object(st,"attivo",return_value=True), patch.object(st,"riconosci",return_value="sì") as rete:
                codice,dati = mac()
                self.assertEqual((codice,dati.get("ignorato")), (200,True))
                rete.assert_not_called()

    def test_due_decodifiche_senza_parole(self):
        pcm = np.tile(np.array([300, 2400, 100, -500, 3000, 0, -900], dtype="<i2"), 2000).tobytes()
        with patch("subprocess.run", return_value=Mock(stdout=pcm)), \
             patch.object(st, "attivo", return_value=True), \
             patch.object(st, "riconosci", side_effect=ValueError("Nessuna parola")), \
             patch.object(det, "_riconosci", return_value="") as riserva:
            codice, dati = mac()
            riserva.assert_called_once()
            self.assertEqual((codice, dati.get("ignorato")), (200, True))

    def test_esitazioni_e_unita(self):
        self.assertEqual(frase("Che tempo mm farà domani?")["testo"], "Che tempo farà domani?")
        self.assertEqual(frase("Quanti mm di pioggia?")["testo"], "Quanti mm di pioggia?")
        self.assertEqual(frase("La misura in mm")["testo"], "La misura in mm")
        self.assertEqual(frase("Prepara, M, una mail")["testo"], "Prepara una mail")
        self.assertEqual(frase("La taglia M, per favore")["testo"], "La taglia M, per favore")
        self.assertEqual(frase("Ehm... sono 3 mm di pioggia")["testo"], "sono 3 mm di pioggia")
        self.assertEqual(frase("Mmm, che tempo fa?")["testo"], "che tempo fa?")
        self.assertEqual(frase("Come si pronuncia 'ehm'?")["testo"], "Come si pronuncia 'ehm'?")
        self.assertEqual(frase("Ehm... aggiungi 2 mm alla bozza")["testo"], "aggiungi 2 mm alla bozza")
        self.assertEqual(frase("Che tempo fa ehm?")["testo"], "Che tempo fa?")
        self.assertEqual(frase("Ehm... non confermo")["testo"], "non confermo")

    def test_assenso_corto_richiede_intesa_e_no_breve_resta_no(self):
        for durata, prima, seconda, atteso in (
            (340, "Okay.", "m", ""), (520, "Okay.", "ok", "Okay."),
            (270, "No.", "no", "No."), (400, "Sì.", "sì", "Sì."),
            (280, "Confermo", "confermo", ""), (530, "Va bene", "va bene", "Va bene"),
        ):
            pcm = np.full(durata*16, 1000, dtype="<i2").tobytes()
            with self.subTest(prima=prima, seconda=seconda), patch("subprocess.run", return_value=Mock(stdout=pcm)), \
                 patch.object(st, "attivo", return_value=True), patch.object(st, "riconosci", return_value=prima), \
                 patch.object(det, "_riconosci", return_value=seconda):
                self.assertEqual(mac()[1].get("testo"), atteso)
                try:
                    risultato = wa.audio_bilingue.trascrivi(b"audio","audio/ogg","auto")
                except Exception as e:
                    self.assertIsInstance(e, wa.pause_vocali.AssensoIncerto)
                    risultato = ""
                self.assertEqual(risultato, atteso)

    def test_fine_frase(self):
        for t, attesa in (("Prepara una mail per", True), ("Dammi il meteo, ehm...", True),
                          ("Il secondo.", False), ("Stop.", False), ("Non inviare niente", False),
                          ("Che tempo fa domani?", False), ("Prepara una mail per un ristorante", False)):
            with self.subTest(t=t), patch.object(server,"MARK_V",True), patch.object(server.mark_v_voce,"trascrivi",return_value=t):
                h = Mock(rfile=BytesIO(b"pcm"), path="/mark-v/trascrivi", SCHEMA="http", client_address=("127.0.0.1",1))
                h.headers.get.side_effect = {"Origin":"http://localhost", "Host":"localhost"}.get
                h.headers.get_content_type.return_value = "application/octet-stream"
                h._json.side_effect = lambda risposta: risposta
                self.assertEqual(server.H._ingresso_mark_v(h, 3).get("attendi"), attesa)

    def test_errore_reale_visibile(self):
        with patch.object(det,"trascrivi",side_effect=det.ErroreDettatura("audio illeggibile")):
            self.assertEqual(mac(), (422, {"errore":"audio illeggibile"}))


class WhatsApp(unittest.TestCase):
    def setUp(self):
        self.db = str(Path(self.enterContext(tempfile.TemporaryDirectory())) / "db")
        self.cfg = dict(abilitato=True, mittente="11223344", numero="123456789", chiave="finta")
        self.enterContext(patch.multiple(wa, leggi=Mock(return_value=self.cfg), salva=Mock(), modifica_whatsapp=nullcontext))
        self.invia = self.enterContext(patch.object(wa.wa, "invia", return_value="accettato testo"))
        self.enterContext(patch.object(wa.wa, "scarica_vocale", return_value=b"ogg"))
        self.diario = self.enterContext(patch.object(wa.diario, "registra"))
        self.ripresa = self.enterContext(patch.object(wa.vi_ripresa, "consuma",return_value={}))
        self.rispondi = Mock(return_value=("Risposta", {}))
        self.contesto = {"lettura_id":"ancora attiva"}

    def vocale(self, n, testo):
        m = {"id":str(n),"timestamp":int(time.time()),"from":self.cfg["numero"],"type":"audio","audio":{"id":"prova"}}
        wa.accoda(self.db, [m,m])
        with patch.object(wa.audio_bilingue, "trascrivi", return_value=testo):
            self.assertTrue(wa.elabora(self.db, {}, self.rispondi, self.contesto))
            self.assertFalse(wa.elabora(self.db, {}, self.rispondi, self.contesto))

    def test_pausa_non_consuma_il_turno(self):
        self.vocale(1,"Mmm... ehm.")
        self.rispondi.assert_not_called()
        self.ripresa.assert_not_called()
        self.invia.assert_not_called()
        self.diario.assert_not_called()
        self.assertEqual(self.contesto, {"lettura_id":"ancora attiva"})
        with connessione(self.db, ()) as c:
            self.assertEqual(tuple(c.execute("SELECT esito,dati FROM ingressi_wa").fetchone()), ("ignorato",None))
        self.vocale(2, "Ehm... il secondo")
        self.assertEqual(self.rispondi.call_args.args[0], "il secondo")
        self.ripresa.assert_called_once()

    def test_telefono_e_tastiera(self):
        t = "Ehm... cerca mmm nel Vault"
        self.assertEqual(wa.trascrivi({"type":"text","text":{"body":t}}, {}),t)
        self.vocale(3, t)
        self.assertEqual(self.rispondi.call_args.args[0], "cerca nel Vault")

    def test_assenso_incerto_chiede_testo_una_volta_e_conserva_il_filo(self):
        m = {"id":"incerto","timestamp":int(time.time()),"from":self.cfg["numero"],
             "type":"audio","audio":{"id":"prova"}}
        wa.accoda(self.db, [m,m])
        with patch.object(wa.audio_bilingue, "trascrivi", side_effect=lambda *a:
                st.assensi_voce.verifica("Confermo.", bytes(14000), lambda _:"con fermo", doppia=True)):
            self.assertTrue(wa.elabora(self.db, {}, self.rispondi, self.contesto))
            self.assertFalse(wa.elabora(self.db, {}, self.rispondi, self.contesto))
        self.invia.assert_called_once_with(AVVISO_INCERTO, True, self.cfg, vocale=False, risposta_a=self.cfg["numero"])
        self.rispondi.assert_not_called()
        self.ripresa.assert_not_called()
        self.diario.assert_not_called()
        self.assertEqual(self.contesto, {"lettura_id":"ancora attiva"})
        with connessione(self.db, ()) as c:
            self.assertEqual(tuple(c.execute("SELECT esito,dati FROM ingressi_wa").fetchone()), ("accettato testo",None))
        self.vocale(2, "Il secondo")
        self.rispondi.assert_called_once()
        self.ripresa.assert_called_once()

AVVISO_INCERTO = "Signore, non ho capito con certezza. Me lo scriva per confermare."


class ConfermaMac(unittest.TestCase):
    def test_dettatura_e_interruzione_non_confermano(self):
        def dubbio(*a, **kw):
            return st.assensi_voce.verifica("Sì.",bytes(14000),lambda _:"sì",doppia=False)
        with patch.object(det, "trascrivi",side_effect=dubbio), patch.object(server,"MARK_V",True), \
             patch.object(server.mark_v_voce,"trascrivi",side_effect=dubbio):
            h = Mock(rfile=BytesIO(b"pcm"), path="/mark-v/trascrivi", SCHEMA="http", client_address=("127.0.0.1",1))
            h.headers.get.side_effect = {"Origin":"http://localhost", "Host":"localhost"}.get
            h.headers.get_content_type.return_value = "application/octet-stream"
            h._json.side_effect = lambda risposta: risposta
            for risposta in (mac()[1],server.H._ingresso_mark_v(h, 3)):
                self.assertTrue(risposta["ignorato"])
                self.assertEqual(risposta["testo"], "")
                self.assertTrue(risposta.get("incerto"))
                self.assertEqual(risposta.get("avviso"),AVVISO_INCERTO)

    def test_decodifica_singola_non_puo_confermare(self):
        pcm = np.full(8000, 1000, dtype="<i2").tobytes()
        for lingua in ("auto","it","en"):
            with self.subTest(lingua=lingua), patch.object(st, "attivo",return_value=False), \
                 patch.object(det, "_riconosci",return_value="Confermo."), \
                 patch("subprocess.run", side_effect=[Mock(stdout=pcm),Mock(stdout=b"Confermo.")]):
                with self.assertRaises(wa.pause_vocali.Pausa) as r:
                    wa.audio_bilingue.trascrivi(b"audio","audio/ogg",lingua)
                self.assertEqual(type(r.exception).__name__, "AssensoIncerto")

    def test_microfono_assenso_brevissimo_non_autorizza(self):
        pcm = np.full(4200, 1000, dtype="<i2").tobytes()
        with patch.object(st,"attivo",return_value=True), patch.object(st,"riconosci",return_value="Sì"):
            with self.assertRaises(wa.pause_vocali.Pausa) as r:
                st.trascrivi(pcm, lambda _:"si")
            self.assertEqual(type(r.exception).__name__, "AssensoIncerto")
