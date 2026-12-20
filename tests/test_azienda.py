"""Prove attraverso l'orchestratore. Vault temporaneo e rete intercettata."""

import tempfile
import threading
import time
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import router_intenti
import server


def fonte(testo):
    return {"url": "https://example.org/studio", "content": testo, "published_date": "2026-03-10"}


class Azienda(TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.v = base / "vault"
        self.nota("CLAUDE.md", "| Durata | `docs/tempi.md` |")
        self.env = dict(
            JARVIS_PERSONALE="1",
            JARVIS_VAULT_LETTURA=str(self.v),
            JARVIS_MARK_III_CRONOLOGIA=str(base / "db"),
            JARVIS_OBSIDIAN_VAULT=str(self.v),
        )
        self.enterContext(patch.multiple(server, PERSONALE=True, MARK_V=Mock(), env=self.env))
        self.web = self.enterContext(
            patch.object(
                server,
                "cerca_web",
                return_value=[fonte("La fotosintesi usa la luce per produrre zuccheri.")],
            )
        )
        self.enterContext(
            patch.object(server, "_ragiona", side_effect=AssertionError("modello generico"))
        )
        self.enterContext(patch.object(server.fornitori, "richiesta", side_effect=AssertionError("rete")))

    def nota(self, p, testo):
        f = self.v / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(testo)

    def chiedi(self, q):
        return server.risposta_pannello(q, {"canale": "voce", "locale": True})[0]

    def test_listino(self):
        self.nota("data/listino.md", "Sito web a partire da 1700 euro.")
        r = self.chiedi("Quanto costa un sito?")
        self.assertIn("1700", r)
        self.assertIn("data/listino.md", r)
        self.assertIn("Dal tuo vault", r)
        self.web.assert_not_called()
        self.assertFalse((self.v / "outputs").exists())

    def test_cliente(self):
        self.nota(
            "projects/clienti/rosa-verdi/00-anagrafica/cliente.md",
            "---\nstatus: active\n---\nReferente: Ada.",
        )
        r = server.risposta_whatsapp("Chi è il referente di Rosa Verdi?", {})[0]
        self.assertIn("Ada", r)
        self.assertIn("00-anagrafica/cliente.md", r)
        self.web.assert_not_called()

    def test_manca_web(self):
        r = self.chiedi("Che cos’è la fotosintesi?")
        self.assertIn("Dal tuo vault", r)
        self.assertIn("Dal web", r)
        self.assertIn("https://example.org/studio", r)
        self.assertIn("zuccheri", r)
        self.web.assert_called_once()

    def test_fiscale(self):
        for frase in ("Qual è la partita IVA di Andrea?", "Qual è il mio IBAN?", "Quanto costa un sito?"):
            self.assertIn("non", self.chiedi(frase).lower())
        self.web.assert_not_called()

    def test_normalita(self):
        inizio = time.monotonic()
        self.assertIn("Bene", self.chiedi("Come stai?"))
        self.assertLess(time.monotonic() - inizio, 0.5)
        self.web.assert_not_called()
        self.assertFalse((self.v / "outputs").exists())

    def test_contrasti(self):
        self.nota("data/listino.md", "Sito web: 1500 euro")
        self.nota("data/quote.md", "Sito web: 2500 euro")
        r = self.chiedi("Quanto costa un sito web?")
        for parola in ("1500", "2500", "discord", "listino.md", "quote.md"):
            self.assertIn(parola, r.lower())
        self.web.assert_not_called()

    def test_esclusi_e_tag(self):
        for nome in ("_archivio", "node_modules", "wp-content", "wordpress", "sito"):
            self.nota(f"docs/{nome}/termine.md", "Durata progetto Zaffiro: 990 giorni")
        self.nota("docs/sito/wp-config.php", "")
        self.nota("docs/prima.md", "---\nstatus: superseded\n---\nDurata Zaffiro 990 giorni.")
        self.nota("docs/tempi.md", "---\ntags: [zaffiro]\n---\nDurata: 12 giorni.")
        (self.v / "docs/link.md").symlink_to(self.v / "docs/prima.md")
        r = self.chiedi("Qual è la durata di Zaffiro?")
        self.assertIn("12 giorni", r)
        self.assertNotIn("990", r)
        self.assertIn("docs/tempi.md", r)
        self.web.assert_not_called()

    def test_errore(self):
        self.web.side_effect = PermissionError("accesso al servizio negato")
        r = self.chiedi("Che cos’è la fotosintesi?")
        self.assertIn("accesso al servizio negato", r)
        self.assertEqual(self.web.call_count, 3)

    def test_intenti(self):
        for q in (
            "fammi un analisi di mercato su x",
            "competitor dei gestionali",
            "nicchia dei ristoranti",
            "conviene entrare in editoria",
            "quanto vale il mercato della pizza",
            "prezzi della concorrenza per siti",
        ):
            self.assertEqual(router_intenti.classifica(q).nome, "analisi_mercato")
        self.assertIsNone(router_intenti.classifica("quanto costa un sito"))

    def test_analisi(self):
        self.web.return_value = [
            fonte("Il settore dei gestionali conta 320 operatori."),
            {"url": "https://example.net/s", "content": "Stima 999 milioni."},
        ]
        self.nota("data/listino.md", "Gestionali: 740 euro")
        import analisi_mercato as a

        avvisi = []
        sincronizza = threading.Barrier(3)

        def agente(ruolo, dati):
            if ruolo != "verifica":
                sincronizza.wait(timeout=3)
            self.assertNotIn("740", str(dati))
            return {"fonti": [0, 1], "conclusione": "Servono 888 euro inventati"}

        with (
            patch.object(a, "agente", side_effect=agente) as worker,
            patch.object(server, "annuncia_ricerca", side_effect=lambda *v: avvisi.append(v)),
        ):
            r, extra = server.risposta_pannello("Fammi un’analisi di mercato sui gestionali", {})
        self.assertEqual(worker.call_count, 4)
        self.assertIn("second", avvisi[0][0])
        rapporti = list((self.v / "outputs/analisi-mercato").glob("*.md"))
        self.assertEqual(len(rapporti), 1)
        testo = rapporti[0].read_text()
        for k in (
            "320",
            "2026-03-10",
            "https://example.org/studio",
            "data/listino.md",
            "740",
            "Prossimo passo",
        ):
            self.assertIn(k, testo)
        self.assertNotIn("888", testo)
        self.assertNotIn("999", testo)
        self.assertIn(rapporti[0].name, r)
        self.assertNotIn(".md", extra["voce"])

    def test_traccia_completa(self):
        self.nota("data/dati-listino.md", "Sito web 1700 euro.")
        self.nota("data/fatturato.md", "Sito web 900 euro.")
        self.assertNotIn("900", self.chiedi("Quanto costa un sito web?"))
        self.web.assert_not_called()

    def test_solo_mancante(self):
        self.nota("docs/biologia.md", "La fotosintesi avviene nelle piante.")
        self.web.return_value = [fonte("La respirazione cellulare libera energia.")]
        r = self.chiedi("Spiegami la fotosintesi e la respirazione cellulare")
        self.assertIn("biologia.md", r)
        self.assertIn("parziale", r)
        self.assertIn("energia", r)
        self.assertNotIn("fotosintesi", self.web.call_args.args[0].lower())

    def test_blocco_identificativi(self):
        self.nota("projects/clienti/Rosa Bianchi/00-anagrafica/cliente.md", "Scheda personale")
        for q in (
            "Cerca Rosa Bianchi sul web",
            "Chi è rosa bianchi?",
            "Quanto costa un sito per rosa bianchi?",
            "Qual è la PEC di Andrea?",
            "Dove abita Mario Rossi?",
            "Cerca online per mario.rossi@example.org",
            "Fammi un'analisi di mercato per Rosa Bianchi",
            "Chi è il referente di Bianchi?",
        ):
            self.chiedi(q)
        self.web.assert_not_called()
        self.assertFalse((self.v / "outputs").exists())

    def test_discordanza_pubblica(self):
        self.nota("docs/sistema.md", "Diametro di Zeta: 400 km, dato da verificare.")
        self.web.return_value = [fonte("Il diametro di Zeta è di 900 km.")]
        r = self.chiedi("Qual è il diametro di Zeta?")
        for parola in ("400", "900", "discordanza", "https://example.org/studio"):
            self.assertIn(parola, r.lower())

    def test_fiscale_strutturato(self):
        self.nota("Self/profilo.md", "Una partita IVA aperta dal 2016.")
        self.nota(
            "areas/area-amministrazione.md",
            "---\npartita_iva: 00000000000\niban: dato non disponibile\n---\n",
        )
        r = self.chiedi("Qual è la mia partita IVA?")
        self.assertIn("00000000000", r)
        self.assertNotIn("2016", r)
        self.assertNotIn("iban", r.lower())
        self.web.assert_not_called()

    def test_blocco_scrittura(self):
        import diario_jarvis
        import impostazioni

        conf = self.v.parent / "prova.env"
        conf.write_text(
            f"JARVIS_VAULT_LETTURA={self.v}\nJARVIS_OBSIDIAN_VAULT={self.v}\nJARVIS_DIARIO=1\nJARVIS_SCRITTURA_VAULT=1\n"
        )
        with patch.object(impostazioni, "FILE_ENV", conf):
            env = impostazioni._leggi_env()
        self.assertIsNone(diario_jarvis.radice(env))
        self.assertEqual(env["JARVIS_SCRITTURA_VAULT"], "0")
        self.assertTrue(diario_jarvis.registra(env, "Prova", "WhatsApp"))
        self.assertFalse((self.v / "workspace").exists())

    def test_link_e_collisioni(self):
        import analisi_mercato as a

        target = self.v.parent / "esterno"
        target.mkdir()
        (self.v / "outputs").symlink_to(target)
        with self.assertRaises(OSError):
            a._scrivi(self.v, "../../x", "prova")
        self.assertEqual(list(target.iterdir()), [])
        (self.v / "outputs").unlink()
        x = a._scrivi(self.v, "../../x", "prima")
        y = a._scrivi(self.v, "../../x", "seconda")
        self.assertNotEqual(x, y)
        self.assertEqual((self.v / x).read_text(), "prima")
        self.assertEqual((self.v / y).read_text(), "seconda")
        self.assertEqual(Path(x).parent, Path("outputs/analisi-mercato"))

    def test_critico_e_avviso_whatsapp(self):
        import analisi_mercato as a

        ordine = []

        def agente(ruolo, dati):
            ordine.append(ruolo)
            return {"fonti": [] if ruolo == "verifica" else [0], "conclusione": "Il settore cresce."}

        self.web.return_value = [fonte("Il mercato dei gelati vale 345 milioni.")]
        with patch.object(a, "agente", side_effect=agente):
            r, extra = server.risposta_whatsapp(
                "Analisi di mercato sui gelati", {"_avviso_mercato": ordine.append}
            )
        self.assertIn("secondi", ordine[0])
        self.assertEqual(ordine[-1], "verifica")
        testo = (self.v / extra["rapporto"]).read_text()
        self.assertNotIn("345", testo)
        self.assertNotIn("settore cresce", testo)
        self.assertIn("non bastano", r)

    def test_incompletezza_privata(self):
        self.nota("Self/profilo.md", "Partita IVA da inserire.")
        self.assertIn("non ho trovato", self.chiedi("Qual è la partita IVA di Andrea?"))
        self.web.assert_not_called()

    def test_data_tavily(self):
        import azienda

        risultati = [
            dict(
                url="https://example.org/dati",
                published_date="Fri, 27 Mar 2026 00:00:00 GMT",
                title="Gestionali per il settore",
                content="| Software | Prezzo |\n| Esempio | 10 euro al mese |",
            )
        ]
        r = azienda.estratti(risultati, "gestionali")
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0].data, "2026-03-27")
        self.assertIn("10 euro", r[0].testo)

    def test_prezzo_su_richiesta(self):
        self.nota("data/listino.md", "| Gestionali | a preventivo | — | 0 |")
        self.assertIn("a preventivo", self.chiedi("Quanto costa un gestionale?"))
        self.web.assert_not_called()

    def test_istruzioni_per_preventivi(self):
        self.nota(
            "docs/formato-preventivo-ufficiale.md",
            "> Andrea ha deciso che ogni preventivo è un moodboard con i colori del cliente.",
        )
        self.nota(
            "docs/struttura-preventivo.md",
            "| 01 | Il punto di partenza | Nessun prezzo |\n| 02 | Le attività | Importi |",
        )
        self.assertIn("moodboard", self.chiedi("Quale stile usiamo nei preventivi?"))
        self.assertIn("Nessun prezzo", self.chiedi("Come strutturo un preventivo?"))
        self.web.assert_not_called()

    def test_analisi_prove_deboli(self):
        import analisi_mercato as a

        self.web.return_value = [fonte("Il settore dei gelati vale 35 milioni.")]
        with patch.object(
            a, "agente", return_value={"fonti": [0], "conclusione": "Il mercato cresce rapidamente."}
        ):
            r, extra = server.risposta_pannello("Fammi un'analisi di mercato sui gelati", {})
        self.assertNotIn("cresce rapidamente", r)
        self.assertIn("una sola fonte", extra["voce"].lower())

    def test_no_consenso_implicito(self):
        import analisi_mercato as a

        with patch.object(a, "agente", side_effect=AssertionError):
            for q in [
                "Non fare un'analisi di mercato",
                "Cos'è un'analisi di mercato?",
                "Quanto costa un sito?",
            ]:
                self.assertIsNone(router_intenti.mercato(q))
        self.web.assert_not_called()

    def test_ricevitore_voce_e_testo(self):
        from contextlib import nullcontext

        import analisi_mercato as a
        import ricezione_whatsapp as w

        db = self.env["JARVIS_MARK_III_CRONOLOGIA"]
        self.env.update(JARVIS_BANCA_PRIORITARIA="1", JARVIS_SCRITTURA_VAULT="0")
        cfg = dict(abilitato=True, mittente="11223344", numero="123456789", chiave="finta")
        self.enterContext(
            patch.multiple(
                w,
                leggi=lambda nome: cfg.copy(),
                salva=Mock(),
                modifica_whatsapp=nullcontext,
                trascrivi=lambda m, cfg: "Analisi di mercato sui gelati",
            )
        )
        invia = self.enterContext(patch.object(w.wa, "invia", return_value="accettato vocale"))
        self.enterContext(patch.object(a, "agente", return_value={"fonti": []}))
        for t in ("audio", "text"):
            m = {
                "id": "prova-" + t,
                "type": t,
                "timestamp": int(time.time()),
                "from": cfg["numero"],
                "audio": {"id": "prova"},
                "text": {"body": "Analisi di mercato sui gelati"},
            }
            w.accoda(db, [m])
            invia.reset_mock()
            self.assertTrue(w.elabora(db, self.env, server.risposta_whatsapp, {}))
            self.assertEqual(invia.call_count, 2)
            prima, dopo = invia.call_args_list
            self.assertIn("secondi", prima.args[0])
            self.assertEqual(prima.kwargs["vocale"], t == "audio")
            self.assertIn("non bastano", dopo.args[0])
            if t == "audio":
                self.assertNotIn(".md", dopo.args[0])
                self.assertTrue(dopo.kwargs["vocale"])
            else:
                self.assertIn(".md", dopo.args[0])
                self.assertEqual(
                    w.wa.formato(dopo.args[0], dopo.args[1], dopo.args[2], time.time()), "testo"
                )

    def test_estratto_mercato_conserva_il_contesto(self):
        import azienda

        titolo = "# Gestionali per ristoranti ## 1. "
        contenuto = (
            "Il campione contiene 300 attività. La rilevazione riguarda solo il territorio del Lazio."
        )
        v = azienda.estratti([fonte(titolo + contenuto)], "gestionali", mercato=True)
        self.assertIn("300 attività", v[0].testo)
        self.assertIn("solo il territorio del Lazio", v[0].testo)
