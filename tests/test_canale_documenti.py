"""Collaudo dalla coda WhatsApp fino alla busta di risposta, con trasporto simulato."""

import json
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import canale_whatsapp as wa
import ricezione_whatsapp as ricezione
import server
from archivio_locale import connessione


class CanalePersonale(TestCase):
    def setUp(self):
        self.enterContext(patch.object(wa.conferma_whatsapp, "chiedi", return_value=True))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = str(root / "jarvis.sqlite")
        vault = root / "vault"
        cliente = vault / "projects/clienti/Rosa Bianchi"
        cliente.mkdir(parents=True)
        for anno, importo in ((2023, 370), (2025, 710)):
            (cliente / f"Preventivo {anno}.md").write_text(f"Testo privato\nTotale: {importo} euro")
        self.env = dict(
            JARVIS_MARK_III_CRONOLOGIA=self.db,
            JARVIS_PERSONALE="1",
            JARVIS_AREA_LETTURA=str(root),
            JARVIS_VAULT_LETTURA=str(vault),
            JARVIS_OBSIDIAN_VAULT=str(vault),
            JARVIS_SCRITTURA_VAULT="1",
            JARVIS_DIARIO="1",
            JARVIS_CITTA_METEO="Modena",
        )
        self.cfg = dict(abilitato=True, mittente="11223344", numero="123456789", chiave="finta")
        self.enterContext(
            patch.multiple(
                server, PERSONALE=True, MARK_V=Mock(rispondi=Mock(return_value=None)), env=self.env
            )
        )
        for nome in ("_ragiona", "_ricerca_locale", "chiedi", "prova_groq", "invia_telegram"):
            self.enterContext(patch.object(server, nome, side_effect=AssertionError(nome)))
        self.enterContext(
            patch.multiple(
                ricezione, leggi=Mock(return_value=self.cfg), salva=Mock(), modifica_whatsapp=nullcontext
            )
        )
        self.trasporto = self.enterContext(
            patch.object(wa, "_api", return_value={"messages": [{"id": "fittizio"}]})
        )
        self.enterContext(patch.object(wa, "opus", side_effect=RuntimeError("test senza TTS")))
        self.ident = 0

    def turno(self, testo, esterno=False):
        self.ident += 1
        msg = dict(id=str(self.ident), timestamp=int(time.time()), type="text", text=dict(body=testo))
        msg["from"] = "987654321" if esterno else self.cfg["numero"]
        self.trasporto.reset_mock()
        ricezione.accoda(self.db, [msg, msg])
        # Ogni turno parte senza memoria in RAM.
        self.assertTrue(ricezione.elabora(self.db, self.env, server.risposta_whatsapp, {}))
        self.assertFalse(ricezione.elabora(self.db, self.env, server.risposta_whatsapp, {}))
        if esterno:
            self.trasporto.assert_not_called()
            return
        self.trasporto.assert_called_once()
        _, path, b = self.trasporto.call_args.args
        self.assertEqual(path, "/messages")
        payload = json.loads(b)
        self.assertEqual(payload["to"], self.cfg["numero"])
        self.assertFalse(payload["text"]["preview_url"])
        self.assertNotIn("Testo privato", str(payload))
        self.assertNotIn("projects/", str(payload))
        return payload["text"]["body"]

    def test_scelta_rifiutata_non_cambia_documento(self):
        self.assertIn("2025", self.turno("Mi cerchi i preventivi di Rosa Bianchi?"))
        self.assertIn("2023", self.turno("Il secondo"))
        self.trasporto.side_effect = OSError
        self.turno("Il primo")
        self.trasporto.side_effect = None
        self.assertIn("370", self.turno("Il totale?"))
        self.turno("Dammi il totale", esterno=True)
        with connessione(self.db, ()) as con:
            self.assertEqual(con.execute("select count(*) from vi_scambi").fetchone()[0], 3)

    def test_cambio_argomento_e_fonte_cliccabile(self):
        self.assertIn("2023", self.turno("Recupera il preventivo di Rosa Bianchi del 2023"))

        def bollettino(luogo, citta, giorno):
            fonte = "https://www.3bmeteo.com/meteo/" + citta.lower() + "/1"
            return "Bollettino", dict(localita=citta, quando=giorno, fonte=fonte, fornitore="3B Meteo")

        def luogo(citta, _):
            return [dict(name=citta, country_code="IT", timezone="Europe/Rome")]

        with (
            patch("meteo_pannello._localita", luogo),
            patch("meteo_treb.previsione", side_effect=bollettino) as web,
        ):
            self.assertIn("3bmeteo.com/meteo/modena/1", self.turno("Ciao Jarvis E che tempo fa domani a Modena?"))
            self.assertIn("3bmeteo.com/meteo/bologna/1", self.turno("E se invece vado a Bologna?"))
            self.assertEqual(web.call_args.args[-1], "domani")
        self.assertIn("370", self.turno("Riprendiamo quel documento di prima, mi dici l'importo?"))
        self.assertIn("scrivania", self.turno("Invia il preventivo a Rosa Bianchi"))
