import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import server
import vi_dialoghi
from archivio_locale import connessione


class DialogoDocumenti(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.v = self.base / "Note"
        self.db = str(self.base / "prova.db")
        self.env = dict(
            JARVIS_VAULT_LETTURA=str(self.v),
            JARVIS_AREA_LETTURA=str(self.base),
            JARVIS_MARK_III_CRONOLOGIA=self.db,
            JARVIS_PERSONALE="1",
        )
        self.enterContext(
            patch.multiple(
                server, PERSONALE=True, MARK_V=Mock(rispondi=Mock(return_value=None)), env=self.env
            )
        )
        for nome in ("_ragiona", "_ricerca_locale", "chiedi", "prova_groq"):
            self.enterContext(patch.object(server, nome, side_effect=AssertionError(nome)))
        self.enterContext(patch("canale_whatsapp.invia", side_effect=AssertionError))
        self.p = self.v / "projects/clienti/Rosa Bianchi"
        self.p.mkdir(parents=True)
        for i in [2024, 2025]:
            (self.p / f"Preventivo {i}.md").write_text(f"Testo privato\nTotale: {i} euro\n")
        (self.base / "Contratto Giulia Verdi.txt").write_text("Firmato\nTotale: 780 euro\n")

    def chat(self, t, profilo=None):
        if profilo:
            r, s = server.risposta_whatsapp(t, dict(dettato=True, _profilo_wa=profilo))
            vi_dialoghi.salva(self.db, s.pop("_evento_wa", None))
        else:
            r, s = server.risposta_pannello(t, dict(dettato=True), salva_consultazione=True)
        self.assertNotIn("_consultazione", str(s))
        return r, s

    def test_scelta_numero_e_isolamento(self):
        r, d = self.chat("Mi recuperi lo storico dei preventivi di Rosa Bianchi?")
        self.assertIn("2024", r)
        self.assertIn("2025", r)
        self.assertNotIn("Testo privato", str(d))
        self.assertIn("2024", self.chat("Quello del 2024 per favore")[1]["dati_pannello"]["percorso"])
        self.assertIn("2.024", self.chat("Quanto veniva in totale?")[0])
        self.assertNotIn("2.024", self.chat("Dimmi solo il totale", "altro")[0])
        self.assertIn("2025", self.chat("No, quello del 2025")[1]["dati_pannello"]["percorso"])

    def test_cliente_precedente_nuovo_e_sconosciuto(self):
        self.chat("Apri la cartella di Rosa Bianchi nel Second Brain")
        self.enterContext(patch.object(server.fascicoli, "_MEMORIA", {}))
        self.assertIn(
            "2024", self.chat("Mi ritrovi il suo preventivo del 2024?")[1]["dati_pannello"]["percorso"]
        )
        self.assertNotIn("2.024", self.chat("E invece il totale di Lucia Neri?")[0])
        self.assertIn("780", self.chat("Mi dici il totale del contratto di Giulia Verdi?")[0])

    def test_non_seguire_file_cambiato(self):
        self.chat("Trovami i vecchi preventivi di Rosa Bianchi")
        for p in self.p.iterdir():
            p.write_text("Testo sostituito\nTotale: 933 euro")
        r, d = self.chat("Apri il secondo")
        self.assertNotIn("sostituito", str(d))
        self.assertFalse(d.get("dati_pannello", {}).get("testo", "").startswith("Testo"))

    def test_whatsapp_persistente(self):
        r, _ = self.chat("Dove avevo messo i preventivi di Rosa Bianchi?", "uno")
        self.assertIn("2024", r)
        with connessione(self.db, ()) as db:
            db.execute("UPDATE vi_scambi SET istante=istante-86400*65")
        r, d = self.chat("Il primo", "uno")
        self.assertNotIn("Testo privato", r)
        self.assertIn("Preventivo", r)
        self.assertNotIn("projects/", r)
        r, _ = self.chat("Quanto era il totale?", "uno")
        self.assertIn("euro", r)
        self.assertNotIn("euro", self.chat("Dimmi solo il totale", "due")[0])

    def test_progetto_e_nuovo_argomento(self):
        self.chat("Apri il preventivo di Rosa Bianchi del 2024")
        self.chat("Nuova conversazione")
        self.assertNotIn("2.024", self.chat("Solo il totale")[0])

    def test_cambio_tipo(self):
        self.chat("Cerca il preventivo di Rosa Bianchi del 2025")
        self.assertNotIn("2.025", self.chat("E il totale della fattura?")[0])

    def test_numero_in_domanda_importo(self):
        self.chat("Trovami i preventivi di Rosa Bianchi")
        self.chat("Apri il primo")
        self.assertIn("2.024", self.chat("Dimmi solo il totale del secondo")[0])
        self.assertIn("2025", self.chat("Il numero uno")[1]["dati_pannello"]["percorso"])
        self.assertIn("2024", self.chat("E la seconda?")[1]["dati_pannello"]["percorso"])
        self.assertNotIn("euro", self.chat("L'importo del numero 8")[0])

    def test_cliente_riservato_nella_previsione(self):
        with patch("meteo_pannello._localita", side_effect=AssertionError):
            r, _ = self.chat("Che tempo fa domani a Rosa Bianchi?")
            self.assertIn("città", r)
            self.assertIn("città", self.chat("Come sarà il tempo domani a Rosa Bianchi?")[0])

    def test_errore_di_riferimento_non_deve_costare(self):
        self.chat("Leggi il preventivo di Rosa Bianchi del 2024")
        with patch("meteo_pannello.rispondi", return_value=("Servizio meteo", None)):
            self.assertEqual(self.chat("Quanto pioverà domani?")[0], "Servizio meteo")

    def test_tornare_dopo_meteo(self):
        for canale in (None, "uno"):
            self.chat("Trovami i preventivi di Rosa Bianchi", canale)
            self.chat("Apri il secondo", canale)
            bollettino = (
                "Meteo per domani",
                dict(
                    localita="Modena",
                    quando="domani",
                    fornitore="3B Meteo",
                    fonte="https://www.3bmeteo.com/meteo/modena/1",
                ),
            )
            with patch("meteo_pannello.rispondi", return_value=bollettino):
                self.chat("Che tempo fa domani?", canale)
                self.chat("E invece a Bologna?", canale)
            r, _ = self.chat("Torniamo al preventivo di prima, quanto era il totale?", canale)
            self.assertIn("2.024", r)
            self.assertNotIn("2.025", r)
            self.chat("Nuova conversazione", canale)
            self.assertNotIn("2.024", self.chat("Quanto era il totale del preventivo di prima?", canale)[0])

    def test_numero_documento_non_posizione(self):
        for n in (1, 2, 3):
            (self.p / f"Contratto {n}.md").write_text(f"Totale: {n}90 euro")
        r, d = self.chat("Apri il contratto 2 di Rosa Bianchi")
        self.assertIn("Contratto 2", d["dati_pannello"]["percorso"])
        self.assertIn("Contratto 3", self.chat("E il contratto numero 3?")[1]["dati_pannello"]["percorso"])

    def test_non_decidere_quando_riferimento_ambiguo(self):
        self.chat("Trovami i preventivi di Rosa Bianchi")
        self.chat("Apri il primo")
        self.assertNotIn("euro", self.chat("Dimmi il totale del primo e del secondo")[0])

    def test_formato_precedente_e_contesto(self):
        (self.p / "Preventivo storico.txt").write_text("Totale: 120 euro")
        (self.base / "Preventivo altro.txt").write_text("Totale: 901 euro")
        for profilo in ("uno", None):
            self.chat("Mi trovi i preventivi della Rosa Bianchi?", profilo)
            r, _ = self.chat("Direi quello in txt, per favore", profilo)
            self.assertIn("storico.txt", r)
            self.assertIn("120", self.chat("Quanto le avevo preventivato?", profilo)[0])
            self.assertNotIn("901", self.chat("Dimmi il totale del PDF", profilo)[0])

    def test_pagamento_non_corrisponde_a_preventivo(self):
        self.chat("Cerca il preventivo di Rosa Bianchi del 2024")
        r, _ = self.chat("Quanto mi ha pagato?")
        self.assertNotIn("2.024", r)
        self.assertIn("incasso", r)

    def test_domanda_abbreviata_e_ambiguita(self):
        r, _ = self.chat("Senti, mi tiri fuori quel preventivo di Rosa Bianchi?")
        self.assertIn("2024", r)
        r, _ = self.chat("Quanto le avevo chiesto per quello più vecchio?")
        self.assertIn("2.024", r)
        self.assertIn("incasso", self.chat("Quanto doveva darmi?")[0])
        self.assertIn("2.024", self.chat("Qual è l’importo di quello di prima?")[0])
        self.assertNotIn("2.024", self.chat("Il totale di quello del 2024 o del 2025?")[0])

    def test_successivo_a_ricerca_vuota(self):
        self.chat("Cerca il preventivo di Rosa Bianchi del 2023")
        self.assertIn("2024", self.chat("Ah no, era del 2024")[1]["dati_pannello"]["percorso"])

    def test_recente_e_precedente_per_anno(self):
        (self.p / "Preventivo 2026.md").write_text("Totale: 123 euro")
        self.chat("Mi cerchi i preventivi di Rosa Bianchi?")
        self.assertIn("2026", self.chat("L’ultimo")[1]["dati_pannello"]["percorso"])
        self.assertIn("2025", self.chat("Il precedente")[1]["dati_pannello"]["percorso"])
        self.assertIn("2024", self.chat("E invece il più vecchio?")[1]["dati_pannello"]["percorso"])
        self.assertNotIn("euro", self.chat("Quanto veniva l'altro?")[0])
