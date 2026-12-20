"""Le frasi vere passano dal pannello reale: router, strumenti, memoria, diagnostica."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import diagnostica
import registro_strumenti
import server


class PannelloDaVoce(unittest.TestCase):
    """Le frasi dei sintomi passano dal pannello reale con aree temporanee."""

    def setUp(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        base = Path(cartella.name).resolve()
        self.documenti = base / "Documenti"
        self.vault = self.documenti / "Banca dati"
        (self.vault / "projects" / "clienti").mkdir(parents=True)
        (self.vault / "nota-carta-blu.md").write_text("Carta blu: prossimo passo verificare il report.")
        (self.documenti / "Jarvis-Mark-V").mkdir()
        env = {"JARVIS_AREA_LETTURA": str(self.documenti), "JARVIS_VAULT_LETTURA": str(self.vault),
               "JARVIS_MARK_III_CRONOLOGIA": str(base / "memoria.sqlite3"),
               "JARVIS_ALIAS_LETTURA": f"Jarvis={self.documenti / 'Jarvis-Mark-V'};Progetti={self.vault / 'projects'}"}
        for p in (patch.dict(server.env, env), patch.object(server, "MARK_V", None),
                  patch.object(server, "MARK_IV", None),
                  patch.object(server.ollama_locale, "rispondi", side_effect=AssertionError("modello non atteso")),
                  patch.object(server.ollama_locale, "rispondi_progetto", side_effect=AssertionError("modello")),
                  patch.object(registro_strumenti, "_ollama_attivo", return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def chiedi(self, frase, dati=None):
        return server.risposta_pannello(frase, dati or {}, salva_consultazione=True)

    def test_cosa_puoi_fare_elenca_mark_iv_e_v(self):
        with patch.object(server, "MARK_V", Mock()), patch.object(server, "MARK_IV", Mock()):
            risposta, dati = self.chiedi("cosa puoi fare per me oggi")
        self.assertIn("promozione", risposta.casefold())
        self.assertEqual("capacita", dati["pannello"])

    def test_documenti_e_second_brain_dal_pannello(self):
        risposta, dati = self.chiedi("riesci a vedere i documenti")
        self.assertIn("Banca dati", {e["nome"] for e in dati["dati_pannello"]["elementi"]})
        self.assertNotIn("Non ho identificato", risposta)
        risposta, dati = self.chiedi("puoi guardare del mio sé con brain")
        self.assertIn("Second Brain", risposta)
        self.assertIn("nota-carta-blu.md", {e["nome"] for e in dati["dati_pannello"]["elementi"]})

    def test_cartella_non_autorizzata_spiega_il_motivo(self):
        with patch.dict(os.environ, {"HOME": str(self.documenti.parent)}):
            (self.documenti.parent / "Desktop").mkdir()
            risposta, _ = self.chiedi("apri la cartella scrivania")
        self.assertIn("non è tra le cartelle autorizzate", risposta)

    def test_promozione_arriva_a_mark_v_con_la_frase_canonica(self):
        mark_v = Mock()
        mark_v.rispondi.return_value = ("Anteprima pronta.", {})
        with patch.object(server, "MARK_V", mark_v):
            risposta, _ = self.chiedi("Prepara alla promozione di carta blue")
        self.assertEqual("Anteprima pronta.", risposta)
        self.assertEqual("prepara la promozione di carta blu", mark_v.rispondi.call_args[0][0])

    def test_si_generico_non_conferma_la_promozione(self):
        mark_v = Mock()
        mark_v.promozione.in_attesa.return_value = True
        with patch.object(server, "MARK_V", mark_v):
            risposta, _ = self.chiedi("sì")
        self.assertIn("Conferma codice", risposta)
        mark_v.rispondi.assert_not_called()

    def test_ultimi_documenti_consultati(self):
        import cronologia_fascicoli
        self.assertTrue(cronologia_fascicoli._ELENCO.fullmatch("mostrami gli ultimi documenti consultati"))

    def test_fascicolo_trovato_non_risulta_conversazione(self):
        (self.vault / "projects" / "clienti" / "Monica Verdi").mkdir()
        self.chiedi("Cerca il fascicolo di Monica Verdi")
        traccia = diagnostica.ultima()
        self.assertEqual(("fascicoli", None), (traccia["intento"], traccia["fallback"]))

    def test_nome_non_trovato_dice_dove_ha_cercato(self):
        risposta, _ = self.chiedi("Cerca il fascicolo di Zeta Inesistente")
        self.assertIn("Documenti", risposta)
        self.assertIn("Second Brain", risposta)

    def test_progetto_attivo_dalla_memoria_vera(self):
        mark_iv = Mock()
        mark_iv.rispondi.side_effect = lambda c: ("Prova in corso.", {}) if c == "stato prova carta blu" else None
        with patch.object(server, "MARK_IV", mark_iv):
            self.chiedi("Lavora sul progetto Carta blu")
            risposta, _ = self.chiedi("A che punto sei?")
        self.assertEqual("Prova in corso.", risposta)
        self.assertEqual("stato prova carta blu", mark_iv.rispondi.call_args[0][0])

    def test_si_senza_nulla_in_sospeso_non_va_al_modello(self):
        risposta, _ = self.chiedi("sì")
        self.assertIn("Non ho operazioni in attesa", risposta)

    def test_frase_interrotta_chiede_di_ripetere(self):
        for frase in ("prepara la", "cerca nel", "mostrami il diff di"):
            with self.subTest(frase=frase):
                risposta, _ = self.chiedi(frase)
                self.assertIn("interrotta", risposta)

    def test_diagnostica_dell_ultimo_comando(self):
        self.chiedi("riesci a vedere i documenti")
        risposta, dati = self.chiedi("mostrami la diagnostica dell'ultimo comando")
        self.assertIn("esplora", risposta)
        self.assertEqual("diagnostica", dati["pannello"])


if __name__ == "__main__":
    unittest.main()
