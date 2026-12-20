import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import fonti_strategia
import lettura_progetti
import server
import strategia_instagram


class LetturaStrategia(unittest.TestCase):
    def test_verifica_e_ricerca_composta_usano_solo_il_vault(self):
        frasi = (
            "Verifica il mio second brain e cerca la cartella New Tech.",
            "verifica il second bren e cerca la cartella new tech",
            "verifica il mio secondo britney cerca la cartella new te",
            "Cerca nel mio Second Brain la cartella New Tech",
            "Cerca la cartella New Tech nel mio second brain",
        )
        with tempfile.TemporaryDirectory() as nome:
            root = Path(nome)
            lavoro = root / "progetti"
            vault = root / "vault"
            (lavoro / "New Tech").mkdir(parents=True)
            (vault / "Newtech").mkdir(parents=True)
            (vault / "Newtech" / "Appunti.md").write_text("Appunto di prova", encoding="utf-8")
            with patch.dict(server.env, {"JARVIS_AREA_LETTURA": str(lavoro), "JARVIS_VAULT_LETTURA": str(vault)}), \
                    patch.object(server, "prova_ricerca") as web, patch.object(server, "chiedi") as modello:
                for frase in frasi:
                    with self.subTest(frase=frase):
                        _, esito = server.risposta_pannello(frase, {})
                        self.assertEqual("lettura", esito["pannello"])
                        self.assertEqual("Second Brain", esito["dati_pannello"]["area"])
                        self.assertEqual("Newtech", esito["dati_pannello"]["titolo"])
                risposta, _ = server.risposta_pannello("Verifica il mio second brain e cerca la cartella Inesistente", {})
                self.assertIn("nel Second Brain", risposta)
                web.assert_not_called()
                modello.assert_not_called()

    def test_le_due_frasi_di_dettatura_accedono_alle_aree_abilitate(self):
        with tempfile.TemporaryDirectory() as nome:
            root = Path(nome)
            progetti = root / "progetti"
            vault = root / "vault"
            (progetti / "Progetto prova").mkdir(parents=True)
            (vault / "Appunti prova").mkdir(parents=True)
            radici = (("Progetti clienti", progetti), ("Second Brain", vault))
            risposta, dati = lettura_progetti.rispondi("controlla il mio sei con brain", radici)
            self.assertIn("Ho verificato l'accesso", risposta)
            self.assertEqual(["Second Brain"], [v["area"] for v in dati["opzioni"]])
            risposta, dati = lettura_progetti.rispondi(
                "jarvis ragiona voglio che tu acceda al mio database di cartelle e progetti", radici)
            self.assertIn("Ho verificato le cartelle", risposta)
            self.assertEqual({"Progetti clienti", "Second Brain"}, {v["area"] for v in dati["opzioni"]})
            risposta, _ = lettura_progetti.rispondi("controlla il mio sei con brain", ())
            self.assertIn("Non trovo", risposta)

    def test_frase_dettata_disambigua_i_progetti_e_percorso_preciso_legge_il_mac(self):
        with tempfile.TemporaryDirectory() as nome:
            root = Path(nome)
            lavoro = root / "lavoro"
            vault = root / "vault"
            progetto = lavoro / "Newtech-Web"
            progetto.mkdir(parents=True)
            (vault / "Newtech").mkdir(parents=True)
            (vault / "Newtech-Web").mkdir()
            (progetto / "Brief.md").write_text("Materiale di lavoro", encoding="utf-8")
            (progetto / ".env").write_text("SEGRETO", encoding="utf-8")
            radici = (("Progetti clienti", lavoro), ("Second Brain", vault))
            _, risultato = lettura_progetti.rispondi(
                "ciao jarvis puoi leggere la cartella new tech news con brand", radici)
            self.assertIn("Newtech-Web", [o["nome"] for o in risultato["opzioni"]])
            _, risultato = lettura_progetti.rispondi("Leggi la cartella Newtech-Web nei progetti", radici)
            self.assertEqual(["Brief.md"], [o["nome"] for o in risultato["elementi"]])
            _, risultato = lettura_progetti.rispondi("vuoi leggere la cartella new tech web nei progetti", radici)
            self.assertEqual("Newtech-Web", risultato["titolo"])
            _, risultato = lettura_progetti.rispondi("Leggi il file Brief.md nei progetti", radici)
            self.assertEqual("Materiale di lavoro", risultato["testo"])

    def test_lettura_rifiuta_uscite_e_collegamenti(self):
        with tempfile.TemporaryDirectory() as nome:
            root = Path(nome)
            dati = root / "area"
            dati.mkdir()
            (dati / "Documento.md").symlink_to(root / "Documento.md")
            radici = (("Progetti clienti", dati),)
            risposta, dettagli = lettura_progetti.rispondi("Leggi il file ../Documento.md", radici)
            self.assertIn("nell'area", risposta)
            risposta, dettagli = lettura_progetti.rispondi("Leggi il file Documento.md", radici)
            self.assertEqual({}, dettagli)
            self.assertIn("Non trovo", risposta)

    def test_brief_chiede_solo_quello_che_serve_prima_di_andare_in_rete(self):
        annuncio = Mock()
        modello = Mock()
        with patch.object(fonti_strategia, "cerca", return_value=([], [])) as cerca:
            risposta, dati = strategia_instagram.rispondi(
                "Jarvis aiutami a creare una strategia per un cliente su Instagram", False, annuncio, modello)
            self.assertIn("settore", risposta)
            self.assertTrue(dati["brief_instagram"])
            cerca.assert_not_called()
            annuncio.assert_not_called()
            risposta, dati = strategia_instagram.rispondi(
                "Una pasticceria a Modena per aumentare le prenotazioni.", True, annuncio, modello)
            cerca.assert_called_once_with("pasticceria", "Modena")
            self.assertIn("fonti verificabili", risposta)
            modello.assert_not_called()

    def test_risultati_pubblici_senza_fatti_o_metriche_generate(self):
        pagine = [{"nome": "Attività di prova", "fonte": "https://example.org/", "evidenza": "Produzione locale.",
                   "instagram": None}]
        profili = [{"nome": "Un profilo", "url": "https://www.instagram.com/esempio/"}]
        with patch.object(fonti_strategia, "cerca", return_value=(pagine, profili)):
            _, d = strategia_instagram.rispondi(
                "Strategia Instagram per una pasticceria a Modena per aumentare le prenotazioni",
                False, Mock(), Mock(return_value='[{"titolo":"dato inventato"}]'))
            dettagli = d["dati_pannello"]
        self.assertEqual(pagine, dettagli["fonti"])
        self.assertEqual(profili, dettagli["profili"])
        self.assertEqual([], dettagli["piano"])

    def test_lettura_pubblica_rifiuta_indirizzi_risolti_localmente(self):
        risposta_dns = [(None, None, None, None, ("127.0.0.1", 443))]
        with patch.object(fonti_strategia.socket, "getaddrinfo", return_value=risposta_dns), \
                patch.object(fonti_strategia.socket, "create_connection") as connessione:
            with self.assertRaises(ValueError):
                fonti_strategia._pagina_pubblica("https://esempio.it/")
            connessione.assert_not_called()
