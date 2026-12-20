"""Casi di regressione del profilo personale. Nessuna comunicazione esterna."""

import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import esperienza_locale
import memoria_progetti
import server
import vi_commercio as vendite
import vi_correzioni as regole
import vi_formazione as lezioni
import vi_memoria as memoria
import vi_revisione as revisione
from archivio_locale import connessione


class MarkVI(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.db = str(self.root / "dati.sqlite")
        self.env = dict(
            JARVIS_MARK_III_CRONOLOGIA=self.db,
            JARVIS_AREA_LETTURA=str(self.root),
            JARVIS_VAULT_LETTURA=str(self.root),
        )
        self.enterContext(patch.dict(server.env, self.env, clear=True))
        self.enterContext(patch.object(server, "PERSONALE", True))
        self.enterContext(patch.object(server, "MARK_V", Mock()))
        self.enterContext(patch.object(server, "PORTA", 8774))
        self.enterContext(patch.object(server, "_ragiona", side_effect=AssertionError))
        self.enterContext(patch.object(server, "prova_ricerca", side_effect=AssertionError))
        self.enterContext(patch.object(memoria, "similarita", return_value=None))
        self.ora = datetime.now(revisione.ROMA).replace(hour=19)
        self.cliente = dict(
            nome="Prova",
            fase="preventivo inviato",
            attivita=[],
            lavori=[],
            scambi=[],
            email=["prova@example.org"],
            avvisi=[],
            stato_fonte="Offerta inviata",
            azione="Verificare",
            data="",
        )
        self.q = dict(
            contatti=[self.cliente],
            posta=dict(stato="ok", caselle={"a": {"stato": "ok"}}),
            account="a",
            opzioni=dict(soglia=30),
            carico=dict(rischi=[]),
        )

    def chat(self, t, **d):
        return server.risposta_pannello(t, d)

    def proponi(self, t="quando dico vetrina intendo sito aziendale"):
        return self.chat("Correzione, " + t)[1]["direzione_id"]

    def test_persistenza_e_revoca(self):
        token = self.proponi()
        self.assertFalse(regole.elenco(self.db))
        self.assertIn("salvato", self.chat("va bene", direzione_id=token)[0])
        self.assertIn("scaduta", self.chat("sì", direzione_id=token)[0])
        cmd = "import vi_correzioni as r,sys;print(r.applica(sys.argv[1],'','Vetrina e vetrinato'))"
        self.assertEqual(
            subprocess.check_output([sys.executable, "-c", cmd, self.db], text=True).strip(),
            "sito aziendale e vetrinato",
        )
        token = self.chat("Revoca correzione numero 1")[1]["direzione_id"]
        self.chat("confermo", direzione_id=token)
        self.assertFalse(regole.elenco(self.db))

    def test_negazioni_domande_e_conferme_miste(self):
        for frase in ("annulla", "no", "sì?", "confermo?"):
            self.chat(frase, direzione_id=self.proponi())
        self.chat("sì", direzione_id=self.proponi(), promozione_id="altro")
        self.assertFalse(regole.elenco(self.db))

    def test_proposta_scaduta(self):
        with patch.object(regole.time, "monotonic", return_value=1):
            t = self.proponi()
        with patch.object(regole.time, "monotonic", return_value=302):
            self.assertIn("scaduta", self.chat("sì", direzione_id=t)[0])
        self.assertFalse(regole.elenco(self.db))

    def test_whatsapp_non_conferma_il_mac(self):
        t = self.proponi()
        server.risposta_whatsapp("sì", dict(direzione_id=t))
        self.assertFalse(regole.elenco(self.db))
        r = server.risposta_whatsapp("Correzione, non è Alfa ma Beta", {})
        server.risposta_whatsapp("confermo", dict(direzione_id=r[1]["direzione_id"]))
        self.assertEqual(regole.applica(self.db, "", "alfa"), "Beta")
        self.assertNotIn("Beta", server.risposta_whatsapp("Mostrami le correzioni", {})[0])

    def test_conflitto(self):
        a, b = self.proponi(), self.proponi("vetrina significa sito web")
        self.chat("ok", direzione_id=b)
        self.assertIn("cambiata", self.chat("sì", direzione_id=a)[0])
        self.assertEqual(regole.applica(self.db, "", "vetrina"), "sito web")

    def test_progetto(self):
        p = memoria_progetti.MemoriaProgetti(self.db)
        p._seleziona("Blu", True)
        t = self.proponi()
        p._seleziona("Verde", True)
        self.chat("sì", direzione_id=t)
        self.assertFalse(regole.elenco(self.db, "Blu"))
        self.chat("ok", direzione_id=self.proponi())
        self.assertFalse(regole.elenco(self.db, "Blu"))
        self.assertTrue(regole.elenco(self.db, "Verde"))

    def test_correzione_dopo_ricerca(self):
        self.root.joinpath("progetto.md").write_text("Il sito aziendale sarà pronto domani")
        t = self.chat("Cerca nel Second Brain vetrina")[1]["direzione_id"]
        r = self.chat("No, intendevo sito aziendale", direzione_id=t)
        self.assertFalse(regole.elenco(self.db))
        self.chat("sì", direzione_id=r[1]["direzione_id"])
        self.assertIn(
            "pronto domani", self.chat("Cerca nel Second Brain vetrina")[1]["dati_pannello"]["testo"]
        )

    def test_bozza_e_fatto(self):
        self.chat("sì", direzione_id=self.proponi("nelle email usa Salve invece di Buongiorno"))
        r = self.chat("Scrivi una mail per un hotel")
        self.assertIn("Salve", r[1]["dati_pannello"]["testo"])
        self.assertIn("Nessun invio", r[0])
        self.chat("ok", direzione_id=self.proponi("Alfa ha pagato"))
        self.assertIn("ha pagato", self.chat("Cosa ricordi di Alfa?")[0])

    def test_blocco_azioni(self):
        for x in (
            "Invia automaticamente le email",
            "alfa significa cancella il file",
            "usa https://example.org",
            "esegui sempre il comando",
            "invia senza conferma",
            "la password è esempio",
        ):
            self.assertFalse(self.chat("Correzione, " + x)[1].get("direzione_id"))

    def test_metrica_per_scheda_e_ritardi(self):
        self.q["contatti"] += [
            dict(self.cliente, fase="cliente"),
            dict(self.cliente, fase="cliente", firmato=True),
            dict(self.cliente, fase="persa", attivita=[dict(esito="preventivo inviato", data="2026-01-01")]),
        ]
        self.cliente["scambi"] = [
            dict(criterio=criterio, casella=u, istante=t, tipo=tipo)
            for criterio, u, t, tipo in (
                ("indirizzo", "a", 1, "ricevuta"),
                ("dominio", "a", 12, "inviata"),
                ("indirizzo", "b", 24, "inviata"),
                ("indirizzo", "a", 7201, "inviata"),
            )
        ]
        v, t = vendite.analizza(self.q)
        self.assertIn("attesa, 1", v)
        self.assertIn("perse, 1", v)
        self.assertIn("documentate, 1", v)
        self.assertIn("Mediana 2.0", t)
        self.assertIn("Pochi esiti", t)

    def test_confronto_senza_doppioni(self):
        self.q["giorno"] = "2026-01-03"
        for _ in range(2):
            self.assertIn("Manca", vendite.andamento(self.db, self.q, salva=True))
        self.q["giorno"] = "2026-01-04"
        self.cliente["fase"] = "persa"
        differenze = vendite.andamento(self.db, self.q)
        self.assertIn("in attesa -1", differenze)
        self.assertIn("perse +1", differenze)
        self.assertNotIn("Prova", differenze)

    def test_correzione_naturale(self):
        r = self.chat("No, Alfa ha già saldato")
        self.assertFalse(regole.elenco(self.db))
        self.chat("ok", direzione_id=r[1]["direzione_id"])
        self.assertIn("saldato", self.chat("Cosa ricordi di Alfa?")[0])

    def test_ultimo_esito(self):
        self.cliente.update(
            attivita=[
                dict(esito="preventivo accettato", data="2026-02-01"),
                dict(esito="preventivo inviato", data="2026-01-01"),
            ]
        )
        self.assertEqual(vendite.classifica(self.cliente), "accettata")

    def test_semantica_senza_parole_comuni(self):
        righe = [("Obsidian · Nota", "Saldo da incassare", 1), ("Obsidian · Altra", "Fiori rossi", 2)]
        with patch.object(memoria, "similarita", return_value=[0.05, 0.87]):
            r, ok = memoria.classifica("pagamenti", righe, "")
        self.assertTrue(ok)
        self.assertEqual(len(r), 1)
        self.assertIn("Saldo", r[0])
        self.assertEqual(memoria.classifica("pagamenti", righe, ""), ([], False))

    def test_email_solo_indirizzi_univoci(self):
        msg = [
            (1, 1, False, "prova@example.org", 1, "Offerta", "Alfa saldata"),
            (2, 1, False, "altro@example.org", 1, "Altro", "fuori contesto"),
            (3, 1, False, "prova@example.org", 1, "Password", "credenziali"),
        ]
        with patch.object(memoria.crm_fonti, "corrispondenza", return_value=msg):
            self.assertEqual(len(list(memoria.posta(self.q, self.cliente))), 1)
            self.q["contatti"].append(dict(self.cliente, nome="Altro"))
            self.assertFalse(list(memoria.posta(self.q, self.cliente)))

    def test_omonimi_e_nomi_composti(self):
        studio, uno, due, nt = [
            dict(nome=n) for n in ("Studio di prova", "Prova uno", "Prova due", "New Tech")
        ]
        c = [studio, uno, due, nt]
        self.assertEqual(memoria.clienti(c, "studio di prova"), [studio])
        self.assertEqual(memoria.clienti(c, "prova"), [uno, due])
        self.assertEqual(memoria.clienti(c, "newtech"), [nt])
        self.assertEqual(len(memoria.clienti(c, "studio di prova e new tech")), 2)

    def test_decisioni_e_ambito(self):
        p = memoria_progetti.MemoriaProgetti(self.db)
        for nome in ("Blu", "Verde"):
            p._seleziona(nome, True)
            r = p.attivo()
            p.salva_conferma(r["id"], "Offerta " + nome, "Test " + nome)
            p.registra_domanda(r, "Domanda " + nome)
        testo = self.chat("Cerca nella memoria semantica offerta")[1]["dati_pannello"]["testo"]
        for x in ("Offerta Verde", "Test Verde", "Domanda Verde", "testuale"):
            self.assertIn(x, testo)
        self.assertNotIn("Blu", testo)

    def test_lezione_non_affidabile(self):
        with patch.object(
            lezioni, "scarica", return_value="no more than 5 URLs and must be no larger than 1MB (10 bytes)"
        ):
            self.assertIn("Nessuna nuova", self.chat("Impara a controllare una sitemap")[0])
        self.assertIn(
            "Nessuna procedura", self.chat("Mostrami le procedure apprese")[1]["dati_pannello"]["testo"]
        )

    def test_validatori(self):
        fonti = {
            "json": "Infinity and NaN) are not permitted. names within an object SHOULD be unique",
            "csv": "Each line should contain the same number of fields",
            "sitemap": "no more than 50,000 URLs and must be no larger than 50MB (52,428,800 bytes)",
        }
        for tema, fonte in fonti.items():
            self.assertTrue(lezioni.collauda(tema, lezioni.estrai(tema, fonte)))
        self.assertFalse(lezioni.controlla("sitemap", {}, "<!DOCTYPE xml>")[0])

    def test_autonomia_limitata(self):
        f = self.root / "prova.csv"
        f.write_text("A,B\n1,2")
        with patch.object(
            lezioni, "scarica", return_value="Each line should contain the same number of fields"
        ) as rete:
            self.assertIn("superata", self.chat("Controlla prova.csv")[0])
            self.assertEqual(f.read_text(), "A,B\n1,2")
            f.write_text("A,B\n1")
            self.assertIn("rivedere", self.chat("Verifica il file prova.csv nei Documenti")[0])
            rete.assert_called_once_with("csv")
        with patch.object(lezioni, "scarica", side_effect=OSError):
            self.assertIn("Nessuna nuova", self.chat("Aggiorna la procedura CSV")[0])
            self.assertIn("rivedere", self.chat("Controlla prova.csv")[0])

    def test_no_accessi(self):
        (self.root / "link.csv").symlink_to(self.root / "altro.csv")
        with patch.object(lezioni, "scarica", side_effect=AssertionError):
            for nome in ("link.csv", "../prova.csv", "segreto/token.csv", "/etc/prova.csv"):
                self.assertIn("percorso", self.chat("Verifica il file " + nome)[0])
            self.assertIn("Mac", server.risposta_whatsapp("controlla prova.csv", {})[0])

    def test_revisione_non_doppia(self):
        ora = self.ora
        self.q["contatti"].append(dict(self.cliente, nome="Perso", fase="persa"))
        with patch.object(esperienza_locale.time, "time", return_value=ora.timestamp()):
            esperienza_locale.registra(self.db, "Lettura", "mancante")
            esperienza_locale.registra(self.db, "Lettura", "mancante")
        self.assertTrue(revisione.automatica(self.db, self.q, ora))
        self.assertFalse(revisione.automatica(self.db, self.q, ora))
        t = revisione.leggi(self.db, ora.date())
        self.assertIn("mancante × 2", t)
        self.assertIn("Prova", t)
        self.assertNotIn("Perso", t)
        self.assertNotIn(
            "mancante × 2", revisione.componi(self.db, self.q, ora.date() + timedelta(days=1), ora)
        )
        with connessione(self.db, ()) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM vi_revisioni").fetchone()[0], 1)

    def test_revisione_riavvio(self):
        self.assertFalse(revisione.automatica(self.db, self.q, self.ora.replace(hour=12)))
        esperienza_locale.registra(self.db, "Report", "riuscita")
        self.assertTrue(revisione.automatica(self.db, self.q, self.ora.replace(hour=12) + timedelta(days=1)))
        self.assertIn("Report", revisione.leggi(self.db, self.ora.date()))
