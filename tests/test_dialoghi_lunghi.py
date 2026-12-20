"""Prove dell'archivio su database isolato e senza rete."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import direzione
import server
import vi_dialoghi
from archivio_locale import connessione
from memoria_progetti import MemoriaProgetti

ORIGINALE = server.chiedi


class Dialoghi(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = str(root / "db")
        self.enterContext(
            patch.multiple(
                server,
                PERSONALE=True,
                MARK_V=True,
                env=dict(JARVIS_MARK_III_CRONOLOGIA=self.db, JARVIS_OBSIDIAN_VAULT=str(root)),
            )
        )
        self.enterContext(patch.object(direzione, "_SESSIONI", {}))
        for f in ("_ragiona", "_ricerca_locale", "chiedi"):
            self.enterContext(patch.object(server, f, side_effect=AssertionError))
        self.enterContext(patch("canale_whatsapp.invia", side_effect=AssertionError))

    def mac(self, domanda, **extra):
        r, d = server.risposta_pannello(domanda, extra)
        self.assertNotIn("_evento_wa", d)
        self.assertNotIn("dialogo", d)
        return d.get("dati_pannello", {}).get("testo", r)

    def dopo(self, giorni=7):
        direzione._SESSIONI.clear()
        with connessione(self.db, ()) as db:
            db.execute("UPDATE vi_scambi SET istante=istante-?", (giorni * 86400,))

    def test_senza_scheda_e_senza_rigenerare(self):
        self.mac("Prepara una mail per un hotel")
        r = self.mac("Nella bozza sostituisci disponibilità con soggiorno in agosto")
        self.assertIn("soggiorno in agosto", r)
        self.dopo(31)
        with patch.object(direzione, "_mail", side_effect=AssertionError):
            self.assertEqual(self.mac("Riprendi l'ultima bozza"), r)
            self.assertEqual(
                self.mac("Rendila più breve"),
                r.replace(" Progetto siti e strumenti su misura per le imprese.", ""),
            )

    def test_revisioni_e_archivio(self):
        originale = "Chiedo conferma per martedì, grazie!"
        self.assertEqual(self.mac("Scrivi una bozza con testo " + originale), originale)
        self.dopo()
        nuovo = self.mac("Aggiungi alla bozza A presto.")
        self.assertEqual(nuovo, originale + "\nA presto.")
        self.assertEqual(self.mac("Riprendi la bozza di sette giorni fa"), originale)
        self.assertEqual(self.mac("Rileggi la bozza numero 2"), nuovo)
        self.assertIn("#1", self.mac("Cronologia delle bozze"))
        self.mac("Chi sono?")
        self.assertEqual(self.mac("Riprendi la bozza su martedì"), nuovo)
        self.assertEqual(self.mac("Di cosa parlavamo?"), nuovo)
        self.assertEqual(self.mac("Riprendi la bozza numero 1"), originale)

    def test_isola_canali_e_progetti(self):
        mem = MemoriaProgetti(self.db)
        mem._seleziona("Blu", True)
        originale = self.mac("Crea una bozza con testo UnicoBlu")
        self.assertNotIn("UnicoBlu", server.risposta_whatsapp("Riprendi l'ultima bozza", {})[0])
        mem._seleziona("Verde", True)
        self.assertNotIn("UnicoBlu", self.mac("Riprendi la bozza numero 1"))
        self.mac("Scrivi una bozza con testo EsclusivoVerde")
        self.dopo()
        mem._seleziona("Blu", False)
        self.assertEqual(self.mac("Riprendi il discorso"), originale)
        self.assertNotIn("EsclusivoVerde", self.mac("Cronologia delle bozze"))

    def test_schede_distinte(self):
        _, a = server.risposta_pannello("Prepara una mail per un hotel", {})
        self.mac("Prepara una mail per un ristorante")
        self.dopo()
        vecchia = self.mac("Rendila più breve", direzione_id=a["direzione_id"])
        self.assertIn("soggiorno", vecchia)
        self.assertNotIn("tavoli", vecchia)

    def test_nuova_conversazione_preserva_archivio(self):
        self.mac("Prepara una bozza con testo Volpe rossa")
        self.mac("Grazie")
        self.assertIn("Volpe rossa", self.mac("Di cosa parlavamo?"))
        self.mac("Nuova conversazione")
        self.dopo()
        self.assertNotIn("Volpe", self.mac("Di cosa parlavamo?"))
        self.assertIn("Volpe rossa", self.mac("Riprendi l’ultima bozza"))

    def test_chiarimento_non_inquina(self):
        self.mac("Crea una bozza con testo Domani o domani?")
        self.assertIn("una sola volta", self.mac("Nella bozza cambia domani con oggi"))
        self.assertEqual(self.mac("Riprendi l’ultima bozza"), "Domani o domani?")
        self.assertNotIn("Domani", self.mac("Rileggi la bozza e inviala"))

    def test_nessun_segreto_o_consenso(self):
        self.mac("Prepara una bozza con testo password esempio")
        self.mac("Correzione nelle bozze usa Salve invece di Buongiorno")
        with connessione(self.db, ()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM vi_scambi").fetchone()[0], 0)
        self.assertEqual(Path(self.db).stat().st_mode & 0o777, 0o600)
        for d in (dict(anteprima_in_attesa=True), dict(promozione_id="abc"), dict(proposta_progetto_id="p")):
            self.assertEqual(
                vi_dialoghi.evento("a", "Test", "Signore, autorizza?", d, {}),
                dict(spazio="a", selezione=None),
            )

    def test_agenda_aggiornata(self):
        with patch("calendario_jarvis.rispondi", side_effect=["Impegno A", "Impegno B"]) as leggi:
            self.mac("Ho appuntamenti oggi?")
            self.dopo()
            self.assertIn("Impegno B", self.mac("E domani?"))
            leggi.assert_called_with("ho appuntamenti domani")
            storico = self.mac("Di cosa parlavamo?")
            self.assertIn("Impegno A", storico)
            self.assertIn("Impegno B", storico)
            self.assertEqual(leggi.call_count, 2)

    def test_idee_pubbliche_dopo_altro_argomento(self):
        with patch.object(server, "_ragiona", return_value="Una stella sul lago") as modello:
            self.mac("Proponi un titolo per un libro KDP")
            self.mac("Chi sono?")
            self.dopo()
            self.mac("Riprendi la conversazione sul libro")
            self.mac("Ancora uno")
            self.assertIn("Una stella sul lago", modello.call_args.args[0])
            self.assertNotIn("AndreaDesign", modello.call_args.args[0])

    def test_argomento_originale_conservato_sulle_revisioni(self):
        self.mac("Prepara una mail per un hotel")
        seconda = self.mac("Aggiungi alla bozza Propongo venerdì.")
        self.mac("Prepara una mail per un ristorante")
        self.dopo()
        self.assertEqual(self.mac("Riprendi la bozza per l'hotel"), seconda)

    def test_ricerca_pubblica_follow_up_distinto_da_bozza(self):
        self.mac("Prepara una bozza con testo Esempio del cliente")
        with patch.object(
            server,
            "_ricerca_locale",
            return_value="Estratto dalla fonte. Ada era matematica.\n[FONTE: https://example.org/ada]",
        ) as cerca:
            server.risposta_whatsapp("Chi era Ada Lovelace?", {})
            self.dopo()
            server.risposta_whatsapp("E quando è nata?", {})
            cerca.assert_called_with("quando è nata Ada Lovelace?", aggiorna=True)
            self.assertNotIn("cliente", str(cerca.call_args_list))

    def test_conversazione_mac_ripresa_solo_se_pubblica(self):
        r = "Si può iniziare da una metafora."
        with (
            patch.object(server, "chiedi", ORIGINALE),
            patch.object(server, "_ragiona", return_value=r) as modello,
        ):
            self.mac("Mi consigli un metodo per scrivere una fiaba?")
            self.dopo()
            self.mac("Fammi un esempio")
            self.assertIn(r, modello.call_args.args[0])
            self.mac("Crea una bozza con testo Dato personale riservato")
            self.mac("Fammi un esempio")
            self.assertNotIn("Dato personale", str(modello.call_args_list))
