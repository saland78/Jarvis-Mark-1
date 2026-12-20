import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ollama_locale
import server


class MemoriaProgetti(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        base = Path(area.name)
        progetti = base / "progetti"
        progetti.mkdir()
        self.archivio = base / "privato.sqlite3"
        impostazioni = patch.dict(server.env, {
            "JARVIS_AREA_LETTURA": str(progetti), "JARVIS_VAULT_LETTURA": str(progetti),
            "JARVIS_MARK_III_CRONOLOGIA": str(self.archivio),
        })
        impostazioni.start()
        self.addCleanup(impostazioni.stop)

    def chat(self, testo, token=None):
        return server.risposta_pannello(testo, {"proposta_progetto_id": token}, salva_consultazione=True)

    def conferma(self, testo):
        _, esito = self.chat(testo)
        return self.chat("sì", esito["proposta_progetto_id"])

    def anteprima_carta_blu(self):
        self.chat("Lavora sul progetto Carta blu")
        decisione = "Teniamo la struttura a una pagina."
        passo = "Come prima cosa preparo tre domande."
        analisi = {"risposta": "", "decisione": decisione, "passo": passo}
        with patch.object(ollama_locale, "rispondi_progetto", return_value=analisi):
            _, esito = self.chat(f"{decisione} {passo}")
        return esito["proposta_progetto_id"]

    def test_il_contesto_inserisce_conversazione_decisione_e_passo(self):
        analisi = {"risposta": "Un riepilogo da rivedere.", "decisione": "", "passo": ""}
        with patch.object(ollama_locale, "rispondi_progetto", return_value=analisi) as ollama:
            self.chat("Lavora sul progetto Carta blu")
            self.chat("Il gruppo disponibile è quello di sabato.")
            self.conferma("Abbiamo deciso di intervistare tre volontari.")
            self.conferma("Il prossimo passo è scrivere le domande.")
            self.chat("Quale gruppo avevamo a disposizione?")
        _, contesto, domanda = ollama.call_args.args
        self.assertEqual(contesto["progetto"], "Carta blu")
        self.assertEqual(contesto["prossimo_passo"], "scrivere le domande.")
        self.assertEqual(contesto["decisioni_recenti"], ["intervistare tre volontari."])
        self.assertIn("sabato", contesto["scambi_recenti"][0]["domanda"])
        self.assertEqual(contesto["scambi_recenti"][0]["risposta"], "Un riepilogo da rivedere.")
        self.assertEqual(domanda, "Quale gruppo avevamo a disposizione?")
        risposta, esito = self.chat("Riprendi il lavoro")
        self.assertIn("scrivere le domande", risposta)
        self.assertIn("tre volontari", esito["dati_pannello"]["testo"])

    def test_progetti_isolati_e_ripresa_per_nome(self):
        analisi = {"risposta": "Risposta locale.", "decisione": "", "passo": ""}
        with patch.object(ollama_locale, "rispondi_progetto", return_value=analisi) as ollama, \
                patch.object(server, "strumento_haiku", side_effect=AssertionError("Uso inatteso di Haiku")):
            self.chat("Lavora sul progetto Alfa")
            self.conferma("Decisione: codice di prova arancio")
            self.chat("La sigla di Alfa è TULIPANO.")
            self.chat("Lavora sul progetto Beta")
            self.conferma("Decisione: codice di prova viola")
            self.chat("Ricordami la decisione registrata.")
            contesto_beta = ollama.call_args.args[1]
            self.assertEqual(contesto_beta["decisioni_recenti"], ["codice di prova viola"])
            self.assertEqual(contesto_beta["scambi_recenti"], [])
            risposta, esito = self.chat("Riprendi il progetto ALFA")
            self.assertIn("Alfa", risposta)
            self.assertIn("TULIPANO", esito["dati_pannello"]["testo"])
            self.assertNotIn("viola", esito["dati_pannello"]["testo"])

    def test_domanda_salvata_se_il_modello_locale_non_risponde(self):
        with patch.object(ollama_locale, "rispondi_progetto", return_value=None), \
                patch.object(server, "chiedi", side_effect=AssertionError("Uso inatteso della chat normale")):
            self.chat("Inizia il progetto Carta blu")
            risposta, _ = self.chat("Rivediamo il calendario delle interviste.")
        self.assertIn("Ho salvato la domanda", risposta)
        risposta, esito = self.chat("Riprendi il lavoro")
        self.assertIn("attende ancora una risposta", risposta)
        self.assertIn("calendario delle interviste", esito["dati_pannello"]["testo"])
        self.chat("Chiudi il progetto")
        risposta, _ = self.chat("Decisione: questa voce resta fuori")
        self.assertIn("Lavora sul progetto", risposta)
        _, esito = self.chat("Riprendi il progetto Carta blu")
        self.assertNotIn("questa voce", esito["dati_pannello"]["testo"])

    def test_modello_remoto_rifiutato_prima_di_passare_il_contesto(self):
        modello = "modello-di-prova"
        scheda = {"name": modello, "size": 1, "remote_host": "https://example.test"}
        with patch.object(ollama_locale, "_richiedi", return_value={"models": [scheda]}) as api:
            self.assertIsNone(ollama_locale.rispondi_progetto(modello, {"decisioni": ["privato"]}, "Domanda"))
        api.assert_called_once_with("/api/tags", timeout=2)

    def test_decisione_e_passo_in_conversazione_salvati_insieme_solo_dopo_si(self):
        decisione = "Per Carta blu teniamo la struttura a una pagina"
        passo = "come prima cosa preparo tre domande per i volontari."
        analisi = {"risposta": "Va bene.", "decisione": "", "passo": passo}
        self.chat("Lavora sul progetto Carta blu")
        with patch.object(ollama_locale, "rispondi_progetto", return_value=analisi):
            risposta, esito = self.chat(f"{decisione} {passo}")
            self.assertIn("Dica sì oppure no", risposta)
            self.assertIn(decisione, esito["dati_pannello"]["testo"])
            self.assertIn(passo, esito["dati_pannello"]["testo"])
            token = esito["proposta_progetto_id"]
            self.chat("sì")
        prima, _ = self.chat("Mostrami le decisioni")
        self.assertIn("Non ci sono", prima)
        risposta, _ = self.chat("sì", token)
        self.assertIn("registrato la decisione e il prossimo passo", risposta)
        _, esito = self.chat("Mostrami le decisioni")
        self.assertEqual(esito["dati_pannello"]["testo"].count(decisione), 1)
        risposta, esito = self.chat("Riepilogo del progetto")
        self.assertIn(passo.rstrip("."), risposta)
        self.assertIn(passo, esito["dati_pannello"]["testo"])
        risposta, _ = self.chat("sì", token)
        self.assertIn("Non c'è una proposta", risposta)

    def test_no_e_cambio_progetto_impediscono_la_registrazione(self):
        self.chat("Lavora sul progetto Carta blu")
        _, esito = self.chat("Prossimo passo: inviare il riepilogo")
        risposta, _ = self.chat("no", esito["proposta_progetto_id"])
        self.assertIn("scartato", risposta)
        _, esito = self.chat("Decisione: preparare una pagina")
        token = esito["proposta_progetto_id"]
        self.chat("Lavora sul progetto Beta")
        risposta, _ = self.chat("sì", token)
        self.assertIn("Non c'è una proposta", risposta)
        risposta, esito = self.chat("Riprendi il progetto Carta blu")
        self.assertNotIn("inviare il riepilogo", risposta)
        self.assertNotIn("preparare una pagina", esito["dati_pannello"]["testo"])

    def test_ignora_citazioni_inventate_negate_o_ipotetiche(self):
        self.chat("Lavora sul progetto Carta blu")
        analisi = {"risposta": "Consideriamola un'ipotesi.", "decisione": "compriamo i materiali",
                   "passo": "forse potremmo intervistare due persone"}
        with patch.object(ollama_locale, "rispondi_progetto", return_value=analisi):
            _, esito = self.chat("Per ora non compriamo i materiali. Forse potremmo intervistare due persone.")
        self.assertNotIn("proposta_progetto_id", esito)

    def test_correzione_e_conferma_separata_della_decisione(self):
        token = self.anteprima_carta_blu()
        risposta, esito = self.chat("Correggi la decisione: teniamo una scheda e un allegato.", token)
        self.assertIn("Ho aggiornato l'anteprima", risposta)
        self.assertIn("una scheda e un allegato", esito["dati_pannello"]["testo"])
        self.assertIn("tre domande", esito["dati_pannello"]["testo"])
        self.assertNotIn("struttura a una pagina", esito["dati_pannello"]["testo"])
        corretto = esito["proposta_progetto_id"]
        self.assertNotEqual(corretto, token)
        risposta, _ = self.chat("sì", token)
        self.assertIn("Non c'è una proposta", risposta)
        risposta, _ = self.chat("Mostrami le decisioni")
        self.assertIn("Non ci sono", risposta)
        risposta, resto = self.chat("Sì, solo la decisione", corretto)
        self.assertIn("Ho registrato la decisione", risposta)
        self.assertIn("tre domande", resto["dati_pannello"]["testo"])
        self.assertNotIn("una scheda e un allegato", resto["dati_pannello"]["testo"])
        _, ripresa = self.chat("Riprendi il lavoro")
        self.assertNotIn("Prossimo passo", ripresa["dati_pannello"]["testo"])

        risposta, esito = self.chat("Correggi il prossimo passo in preparare cinque domande.", resto["proposta_progetto_id"])
        self.assertIn("Ho aggiornato l'anteprima", risposta)
        self.assertIn("preparare cinque domande", esito["dati_pannello"]["testo"])
        risposta, _ = self.chat("Conferma solo il prossimo passo", esito["proposta_progetto_id"])
        self.assertIn("Ho registrato il prossimo passo", risposta)
        _, ripresa = self.chat("Riprendi il lavoro")
        riepilogo = ripresa["dati_pannello"]["testo"]
        self.assertIn("una scheda e un allegato", riepilogo)
        self.assertIn("preparare cinque domande", riepilogo)

    def test_conferma_solo_il_prossimo_passo_e_scarto_della_decisione(self):
        token = self.anteprima_carta_blu()
        risposta, esito = self.chat("Conferma solo il prossimo passo", token)
        self.assertIn("Ho registrato il prossimo passo", risposta)
        self.assertIn("struttura a una pagina", esito["dati_pannello"]["testo"])
        self.assertNotIn("tre domande", esito["dati_pannello"]["testo"])
        risposta, _ = self.chat("no", esito["proposta_progetto_id"])
        self.assertIn("scartato", risposta)
        risposta, _ = self.chat("Mostrami le decisioni")
        self.assertIn("Non ci sono", risposta)
        risposta, _ = self.chat("Riprendi il lavoro")
        self.assertIn("tre domande", risposta)

    def test_correzione_incompleta_mantiene_le_voci_in_anteprima(self):
        token = self.anteprima_carta_blu()
        risposta, esito = self.chat("Correggi il prossimo passo", token)
        self.assertIn("Mi dica il nuovo testo", risposta)
        self.assertIn("tre domande", esito["dati_pannello"]["testo"])
        self.assertIn("struttura a una pagina", esito["dati_pannello"]["testo"])
        risposta, _ = self.chat("Conferma solo la decisione")
        self.assertIn("Non c'è una proposta", risposta)


if __name__ == "__main__":
    unittest.main()
