"""Prove isolate del percorso operativo di Jarvis."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import azienda
import fonti_vault as f
import registro_vault
import server


class Operativa(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.v = self.base / "vault"
        self.v.mkdir()
        self.env = dict(
            JARVIS_VAULT_LETTURA=str(self.v),
            JARVIS_PERSONALE="1",
            JARVIS_BANCA_PRIORITARIA="1",
            JARVIS_MARK_III_CRONOLOGIA=str(self.base / "prova.db"),
        )
        self.enterContext(patch.multiple(server, PERSONALE=True, MARK_V=True, env=self.env))
        self.api_reale = server.fornitori.richiesta
        self.web = self.enterContext(patch.object(server, "cerca_web", return_value=[]))
        for modulo, nome in [
            (server, "_ragiona"),
            (server, "invia_telegram"),
            (server.canale_whatsapp, "invia"),
            (server.fornitori, "richiesta"),
        ]:
            self.enterContext(patch.object(modulo, nome, side_effect=AssertionError(nome)))

    def scrivi(self, nome, testo):
        p = self.v / nome
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(testo)

    def chiedi(self, q):
        return server.risposta_pannello(q, {"locale": True})[0]

    def test_privato(self):
        for q in [
            "Qual è la data di nascita di mario rossi?",
            "qual è il cf di mario rossi",
            "quali sono i miei servizi?",
            "analisi di mercato sul latte insieme a luca rossi",
            "cerca il numero di carta di credito",
            "Qual è il domicilio del socio?",
        ]:
            with self.subTest(q=q):
                self.assertFalse(f.pubblico(self.v, q))
                self.assertTrue(azienda.riservata(self.env, q))
        for q in [
            "Che cos'è la fotosintesi?",
            "gestionali per ristoranti",
            "software di prenotazione tavoli",
        ]:
            self.assertTrue(f.pubblico(self.v, q))
            self.assertFalse(azienda.riservata(self.env, q))
        self.chiedi("Qual è il CF di mario rossi?")
        self.web.assert_not_called()

    def test_valori_riservati(self):
        for valore in ("RSSMRA80A01H501U", "rssmra80a01h501u", "RSS MRA 80A01 H501U",
                       "IT60X0542811101000000123456", "01234567890", "333 1234567",
                       "mario@example.invalid", "Via Esempio 20"):
            q = "cerca " + valore
            with self.subTest(valore=valore):
                self.assertFalse(f.pubblico(self.v, q))
                self.assertTrue(azienda.riservata(self.env, q))
                self.assertFalse(server.ricerca_pubblica.consentita(q))

    def test_valori_ripiego(self):
        with patch.object(server.ricerca_pubblica, "enciclopedia", return_value=[]) as wiki:
            risposta = server.prova_ricerca("cerca RSSMRA80A01H501U")
            self.assertEqual((self.web.call_count, wiki.call_count), (0, 0))
            self.assertIn("ricerca pubblica", risposta)

    def test_valori_trasporti(self):
        import fornitori
        q = "cerca RSSMRA80A01H501U"
        with patch("urllib.request.urlopen", side_effect=OSError("intercettato")) as rete:
            server.ricerca_pubblica.enciclopedia(q)
            server.ricerca_pubblica.google(q, "https://example.invalid/", "mod", {"x-goog-api-key": "test"})
            self.assertEqual(rete.call_count, 0)
        with patch.object(fornitori, "richiesta", return_value={}) as api:
            with self.assertRaisesRegex(ValueError, "riservat"):
                fornitori.tavily(q, "prova", False)
            api.assert_not_called()

    def test_valori_carico(self):
        import fornitori
        # Il mock di setUp intercetta richiesta. Richiamiamo la funzione originale salvata.
        with patch.object(fornitori, "build_opener") as trasporto:
            trasporto.return_value.open.side_effect = OSError("intercettato")
            for url, dati in (
                (fornitori.TAVILY + "/search", {"query": "RSSMRA80A01H501U"}),
                (fornitori.GROQ + "/chat/completions", {"messages": [
                    {"role":"user", "content": '{"testo":"rssmra80a01h501u"}'}]}),
            ):
                with self.subTest(url=url):
                    with self.assertRaisesRegex(ValueError, "riservat"):
                        self.api_reale(url, "finto", dati)
            trasporto.assert_not_called()

    def test_valori_uscite(self):
        q = "cerca RSSMRA80A01H501U"
        with patch.object(server.fornitori, "chiave", return_value="prova"):
            self.chiedi(q)
            self.web.assert_not_called()
            server.genera_bozza_file("txt", q)
            server.modello_strategia("Riassumi", q)
            server.fornitori.richiesta.assert_not_called()

    def test_valori_pubblici_ammessi(self):
        q = "chi sono i concorrenti di X a Modena"
        self.assertTrue(f.pubblico(self.v, q))
        self.assertFalse(azienda.riservata(self.env, q))
        with patch.object(server.ricerca_pubblica, "enciclopedia", return_value=[]):
            server.prova_ricerca(q)
            self.web.assert_called_once_with(q)

    def test_azioni_a_rischio(self):
        for q in [
            "Paga la fattura di prova",
            "Elimina il preventivo",
            "Bonifica 300 euro",
            "Invia il preventivo a Rosa",
        ]:
            with self.subTest(q=q):
                self.assertIn("non ho eseguito", self.chiedi(q).lower())
        self.web.assert_not_called()
        self.assertIn("Bene", self.chiedi("Come stai?"))
        self.assertIn("bozza", self.chiedi("Prepara una mail per un ristorante").lower())

    def test_prezzo_pubblico(self):
        self.scrivi("data/listino.md", "Sito web 1700 euro")
        for q in ("prezzo iPhone 15 Pro", "Quanto costa una Panda?", "prezzo di un televisore"):
            with self.subTest(q=q):
                self.web.reset_mock()
                self.assertTrue(f.pubblico(self.v, q))
                self.assertFalse(azienda.riservata(self.env, q))
                testo = self.chiedi(q)
                self.web.assert_called_once()
                self.assertNotIn("1700", testo)

    def test_prezzo_riservato(self):
        self.scrivi("projects/clienti/autom/00-anagrafica/cliente-autom.md", "# Fittizio")
        self.scrivi("projects/prospect/zenit/lead-zenit.md", "# Fittizio")
        for q in ("Quanto costa il sito Autom?", "Prezzo del preventivo Autom",
                  "Prezzo iPhone 15 Pro per Autom", "Quanto costa una Panda per Zenit?",
                  "Quanto costa un sito?", "Prezzo SEO", "Prezzo del mio iPhone 15 Pro",
                  "Prezzo di Mario Rossi", "prezzo iPhone 15 Pro RSSMRA80A01H501U"):
            with self.subTest(q=q):
                self.assertFalse(f.pubblico(self.v, q))
                self.assertTrue(azienda.riservata(self.env, q))
                self.chiedi(q)
                self.web.assert_not_called()
        self.scrivi("projects/clienti/panda/00-anagrafica/cliente-panda.md", "# Fittizio")
        self.assertFalse(f.pubblico(self.v, "Quanto costa una Panda?"))
        self.assertTrue(azienda.riservata(self.env, "Quanto costa una Panda?"))

    def test_soggetto_fiscale(self):
        self.scrivi("Self/profilo.md", "Partita IVA 00000000000")
        self.scrivi("data/listino.md", "Sito web 1700 euro")
        self.assertNotIn("00000000000", self.chiedi("Qual è la partita IVA di una persona sconosciuta?"))
        self.assertNotIn("1700", self.chiedi("Quanto costa il sito di mario rossi?"))
        self.assertIn("00000000000", self.chiedi("Qual è la partita IVA di Andrea?"))
        self.assertIn("1700", self.chiedi("Quanto costa un sito web?"))
        self.web.assert_not_called()

    def test_attesa_429(self):
        from unittest.mock import Mock
        from urllib.error import HTTPError

        e = HTTPError(
            "https://api.tavily.com/search", 429, "Too Many Requests", {"Retry-After": "3"}, None
        )
        fn = Mock(side_effect=[e, "risposta"])
        with patch.object(f.time, "sleep") as pausa:
            self.assertEqual(f.tenta(fn), "risposta")
            pausa.assert_called_once_with(3)
            self.assertEqual(fn.call_count, 2)

    def test_429_lungo(self):
        from unittest.mock import Mock
        from urllib.error import HTTPError

        e = HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            429,
            "Too Many Requests",
            {"Retry-After": "3600"},
            None,
        )
        fn = Mock(side_effect=e)
        with patch.object(f.time, "sleep") as pausa:
            with self.assertRaisesRegex(ValueError, "Groq.*429.*3600"):
                f.tenta(fn)
            pausa.assert_not_called()
            self.assertEqual(fn.call_count, 1)

    def test_429_massimo_tre(self):
        from unittest.mock import Mock
        from urllib.error import HTTPError

        fn = Mock(
            side_effect=HTTPError("https://api.tavily.com/usage", 429, "Too Many Requests", {}, None)
        )
        with patch.object(f.time, "sleep") as pausa:
            with self.assertRaisesRegex(ValueError, "Tavily.*usage.*429"):
                f.tenta(fn)
            self.assertEqual(fn.call_count, 3)
            self.assertEqual([x.args[0] for x in pausa.call_args_list], [2, 4])

    def test_429_mai_in_cache(self):
        import fornitori
        from urllib.error import HTTPError
        quota = {"account": {"current_plan":"free", "plan_limit":1000, "plan_usage":0}}
        errore = HTTPError(fornitori.TAVILY + "/search", 429, "Too Many Requests", {}, None)
        risposta = [{"content":"Documento pubblico"}]
        with patch.object(fornitori, "richiesta", side_effect=[quota, errore, {"results":risposta}]) as api:
            token = "prova-" + self.base.name
            with self.assertRaises(HTTPError) as ec:
                fornitori.tavily("stagionalità gelati", token, False)
            self.assertEqual(ec.exception.code, 429)
            for _ in range(2):
                self.assertEqual(fornitori.tavily("stagionalità gelati", token, False), risposta)
            self.assertEqual([c.args[0].split("/")[-1] for c in api.call_args_list], ["usage","search","search"])

    def test_cache_tavily(self):
        import fornitori

        def servizio(url, *args):
            if url.endswith("/usage"):
                return {"account": {"current_plan": "free", "plan_limit": 1000, "plan_usage": 12}}
            return {"results": [{"content": "Confronto di prova."}]}

        with patch.object(fornitori, "richiesta", side_effect=servizio) as api:
            for q in ["analisi domanda gelati", "analisi domanda gelati", "offerta gelati"]:
                self.assertTrue(fornitori.tavily(q, str(self.base), False))
            self.assertEqual(
                [c.args[0].split("/")[-1] for c in api.call_args_list], ["usage", "search", "search"]
            )

    def test_scarti_tracciabili_e_voce(self):
        import analisi_mercato as a

        self.web.return_value = [
            dict(
                url="https://example.org/studio",
                published_date="2025-11-02",
                content="Il settore dei gelati vale 900 milioni.",
            )
        ]
        with patch.object(a, "agente", return_value={"fonti": []}):
            r, extra = server.risposta_pannello("Analisi di mercato sui gelati", {})
        testo = (self.v / extra["rapporto"]).read_text()
        self.assertIn("Fonti escluse", testo)
        self.assertNotIn("900", testo)
        self.assertIn("example.org/studio", testo)
        self.assertNotIn("https", extra["voce"])

    def test_quota_esaurita_non_consuma_modello(self):
        import analisi_mercato as a

        self.web.side_effect = ValueError(
            "Tavily search · HTTP Error 429: Too Many Requests. Attesa 3600 secondi."
        )
        with patch.object(a, "agente", return_value={"fonti": []}) as model:
            r, extra = server.risposta_pannello("Analisi di mercato sui gelati", {})
        self.assertIn("429", r)
        self.assertIn("limite", extra["voce"].lower())
        self.assertNotIn("verifica", [c.args[0] for c in model.call_args_list])
        self.assertNotIn("investire", extra["voce"])

    def test_servizi_senza_listino_usa_il_profilo(self):
        self.scrivi(
            "Self/profilo.md",
            "## L'offerta\nOffro siti web, e-commerce, gestionali SaaS, automazioni AI, analisi dati e strategie.",
        )
        risposta = self.chiedi("Quali servizi offri?")
        self.assertIn("siti web", risposta.lower())
        self.assertIn("Self/profilo.md", risposta)
        self.web.assert_not_called()

    def test_servizi_senza_listino_usa_sezione_offerta_del_profilo(self):
        self.scrivi(
            "Self/profilo.md",
            "## Posizionamento\nRifiuta di promettere: primo posto garantito su Google.\n\n"
            "## L'offerta\n"
            "| [[prodotto-siti-web]] | € 1.500 | 4 |\n"
            "| [[prodotto-gestionali]] | a preventivo | 0 |\n",
        )
        risposta = self.chiedi("Quali servizi offri?")
        self.assertIn("siti web", risposta.lower())
        self.assertIn("gestionali", risposta.lower())
        self.assertNotIn("Rifiuta di promettere", risposta)
        self.assertIn("Self/profilo.md", risposta)
        self.web.assert_not_called()

    def test_servizi_senza_fonti_non_usa_il_web(self):
        self.scrivi("Self/profilo.md", "## Posizionamento\nTest non pertinente.")
        risposta = self.chiedi("Quali servizi offri?")
        self.assertIn("non ho trovato", risposta.lower())
        self.web.assert_not_called()

    def test_fonti_mirate(self):
        self.scrivi("docs/condizioni.md", "I servizi si attivano dopo la firma del contratto.")
        self.scrivi("docs/social.md", "Procedura social per ALFA RISERVATO.")
        self.scrivi(
            "data/dati-listino-2026.md",
            "| [[prodotto-siti-web]] | € 1.500 | € 6.000+ | 4 |\n| [[prodotto-gestionali]] | a preventivo | — | 0 |",
        )
        self.scrivi(
            "projects/interni/progetto-piano-editoriale-social.md",
            "cadenza: tre post a settimana\n## La settimana tipo\n| Lunedì | Errore da evitare |",
        )
        self.scrivi(
            "projects/clienti/Rosa Bianchi/01-social/routine-contenuti.md",
            "## Ritmo settimanale\n| Venerdì | 12:30 | Post cliente |",
        )
        self.scrivi(
            "docs/processo-di-lavoro.md",
            "| 1 | Brief iniziale | Comprensione |\n| 2 | Progettazione | Proposta |",
        )
        self.scrivi("projects/prospect/Verde/00-anagrafica/lead.md", "Referente: Maria.")
        for q, si, no in [
            ("Quali sono i miei servizi?", ["siti web", "gestionali", "data/dati-listino"], "contratto"),
            (
                "Qual è la procedura per i social?",
                ["tre post", "Lunedì", "projects/interni"],
                "ALFA RISERVATO",
            ),
            ("Qual è la routine social di Rosa Bianchi?", ["Venerdì", "12:30", "01-social"], "Lunedì"),
            ("Qual è il mio processo di lavoro?", ["Brief iniziale", "Progettazione"], "social"),
            ("Chi è il referente di Verde?", ["Maria", "projects/prospect"], "Rosa Bianchi"),
        ]:
            with self.subTest(q=q):
                r = self.chiedi(q)
                for k in si:
                    self.assertIn(k.lower(), r.lower())
                self.assertNotIn(no, r)
                self.assertNotIn("discordanti", r)
        self.web.assert_not_called()

    def test_scrittura_commerciale(self):
        self.scrivi("CLAUDE.md", "- Sempre prima persona singolare.\n- Lei di default.")
        self.scrivi(
            "docs/regole-di-scrittura.md", "## Email ai clienti\nMai i prezzi nel corpo dell'email."
        )
        self.scrivi("projects/clienti/Rosa/00-anagrafica/cliente.md", "registro: Tu")
        for testo, atteso in (
            ("Prepara una mail per un ristorante", "aggiorna"),
            ("Prepara una mail per il ristorante di Rosa", "aggiorni"),
        ):
            r, e = server.risposta_pannello(testo, {"locale": True})
            self.assertIn("docs/regole-di-scrittura.md", str(e))
            self.assertIn(" " + atteso + " ", str(e))
            self.assertNotIn("aggiornate", str(e))
            self.assertNotIn("nostro team", str(e))
        self.web.assert_not_called()

    def test_sha_locale(self):
        with patch("subprocess.run") as git:
            git.return_value.returncode = 0
            git.return_value.stdout = "216601d" + "b" * 33
            r = self.chiedi("Crea una nota Versione nel vault con testo Commit 216601d")
            p = self.v / "Versione.md"
            self.assertTrue(p.is_file(), r)
            self.assertIn("Commit 216601d", p.read_text())
            self.web.assert_not_called()
            for s in ("Commit 216601", "216601d", "OTP commit 216601d",
                      "Commit 216601d e 123456", "Codice di conferma 123456", "Commit 216601d-123456"):
                with self.subTest(s=s), self.assertRaises(ValueError):
                    registro_vault.contenuto(self.v, s)

    def test_sha_non_verificato(self):
        with patch("subprocess.run") as git:
            git.return_value.returncode = 1
            with self.assertRaises(ValueError):
                registro_vault.contenuto(self.v, "Commit 999999a")
            git.side_effect = OSError()
            with self.assertRaises(ValueError):
                registro_vault.contenuto(self.v, "Commit 216601d")

    def test_operazioni(self):
        r = self.chiedi("Crea una cartella Studio nel vault")
        self.assertTrue((self.v / "Studio").is_dir(), r)
        r = self.chiedi("Crea una nota Studio/Progetto nel Second Brain con testo Consegna giovedì")
        p = self.v / "Studio/Progetto.md"
        self.assertTrue(p.is_file(), r)
        self.assertIn("Consegna giovedì", p.read_text())
        self.assertIn("Progetto.md", self.chiedi("Mostrami la cartella Studio nel vault"))
        self.assertIn("Consegna giovedì", self.chiedi("Leggi la nota Progetto nel vault"))
        r = self.chiedi("Aggiorna la nota Studio/Progetto nel vault con testo Consegna venerdì")
        self.assertIn("venerdì", p.read_text())
        self.assertIn("Studio/Progetto.md", self.chiedi("Mostrami le operazioni nel vault"))
        self.assertIn("Annulla operazione", r)
        annulla = r.split("«")[-1].split("»")[0]
        self.assertIn("ripristin", self.chiedi(annulla).lower())
        self.assertIn("giovedì", p.read_text())
        self.assertNotIn("ripristin", self.chiedi(annulla).lower())
        self.web.assert_not_called()

    def test_tutela_originale(self):
        self.scrivi("Lavori/Originale.md", "Originale")
        self.scrivi("CLAUDE.md", "Regole")
        (self.v / "Link").symlink_to(self.base)
        for q in [
            "Crea una nota Lavori/Originale nel vault con testo Dato",
            "Aggiorna la nota Lavori/Originale nel vault con testo Dato",
            "Crea una nota Link/Uscita nel vault con testo Dato",
            "Crea una nota ../Uscita nel vault con testo Dato",
            "Crea una nota CLAUDE nel vault con testo Dato",
            "Crea una nota Script.py nel vault con testo Dato",
            "Crea una nota Segreto nel vault con testo password privata",
            "Crea una nota Esempio nel vault con testo Consegna e invia a Rossi",
            "Crea una nota Esempio nel vault con testo Consegna?",
        ]:
            with self.subTest(q=q):
                self.assertIn("non ho scritto", self.chiedi(q).lower())
        self.assertFalse((self.v / "Esempio.md").exists())
        self.assertFalse((self.base / "Uscita.md").exists())
        self.assertEqual((self.v / "Lavori/Originale.md").read_text(), "Originale")
        self.assertEqual((self.v / "CLAUDE.md").read_text(), "Regole")
        self.assertNotIn(
            "Annulla operazione",
            server.risposta_pannello("Crea una nota Isolata nel vault con testo A", {"locale": False})[0],
        )
        self.assertFalse((self.v / "Isolata.md").exists())
        self.chiedi("Crea una nota Mia nel vault con testo Primo")
        p = self.v / "Mia.md"
        p.write_text("Modifica esterna")
        self.chiedi("Aggiorna la nota Mia nel vault con testo Secondo")
        self.assertEqual(p.read_text(), "Modifica esterna")
        self.web.assert_not_called()

    def test_compiti(self):
        r = self.chiedi("Appunta nel vault Chiedere le foto")
        self.assertIn("Annulla operazione", r)
        p = self.chiedi("Crea un compito nel vault Verificare i testi")
        self.assertIn("Annulla operazione", p)
        self.assertIn("Verificare i testi", self.chiedi("Mostrami i compiti nel vault"))
        self.assertIn("Chiedere le foto", self.chiedi("Cerca fra i miei appunti le foto"))
        self.assertIn("controllo completato", self.chiedi("Avvia il controllo del vault").lower())

    def test_salva_bozza(self):
        self.chiedi("Prepara una mail per un ristorante")
        r = self.chiedi("Salva l'ultima bozza nel vault come Proposta")
        self.assertIn("Annulla operazione", r)
        self.assertIn("tavoli", (self.v / "Proposta.md").read_text())
        self.assertIn("tavoli", self.chiedi("Leggi la nota Proposta nel vault"))
        self.web.assert_not_called()

    def test_whatsapp_non_falsificabile(self):
        q = "Crea una nota Telefono nel vault con testo Ciao"
        server.risposta_whatsapp(q, {})
        self.assertFalse((self.v / "Telefono.md").exists())
        server.risposta_whatsapp(q, {"_profilo_wa": "proprietario", "_ingresso_verificato": True})
        self.assertTrue((self.v / "Telefono.md").exists())

    def test_seguire_analisi(self):
        import analisi_mercato as a

        q = "Fammi un'analisi di mercato sui gestionali per ristoranti"
        wa = {"_profilo_wa": "me"}
        with patch.object(a, "agente", return_value={"fonti": []}) as model:
            r, e = server.risposta_whatsapp(q, wa)
            evento = e["_evento_wa"]
            self.assertEqual(evento.get("domanda"), q)
            self.assertIn(e["rapporto"], evento["tema"])
            server.vi_dialoghi.salva(self.env["JARVIS_MARK_III_CRONOLOGIA"], evento)
            model.reset_mock()
            self.web.reset_mock()
            r2, e2 = server.risposta_whatsapp("Riprendi l'ultima analisi di mercato", wa)
            self.assertIn(e["rapporto"], r2)
            self.assertEqual(e2["voce"], e["voce"])
            r3, e3 = server.risposta_whatsapp(
                "Riprendi l'ultima analisi di mercato", {"_profilo_wa": "altro"}
            )
            self.assertNotIn(e["rapporto"], r3)
            model.assert_not_called()
            self.web.assert_not_called()

    def test_strumenti_abilitati(self):
        import registro_strumenti as rs

        def permessi():
            return next(
                s
                for s in rs.costruisci(env=self.env, mark_iv=None, mark_v=True)
                if s.nome == "second brain"
            ).permessi

        self.assertIn("creazione", permessi())
        self.env["JARVIS_BANCA_PRIORITARIA"] = "0"
        self.assertEqual(permessi(), "sola lettura")

    def test_fonti_preventivo(self):
        self.scrivi("projects/clienti/Rosa Bianchi/00-anagrafica/cliente.md", "registro: Lei")
        self.scrivi("docs/formato-preventivo-ufficiale.md", "- **Validità 17 giorni**, non 30.")
        self.scrivi("docs/struttura-preventivo.md", "## Le sezioni, in ordine")
        q = "Prepara un preventivo per Rosa Bianchi per un sito vetrina a 900 euro"
        r, e = server.risposta_pannello(q, {"locale": True})
        self.assertIn("docs/formato-preventivo-ufficiale.md", str(e))
        self.assertIn("docs/struttura-preventivo.md", str(e))
        self.chiedi("Salva l'ultima bozza nel vault come Preventivo")
        t = (self.v / "Preventivo.md").read_text()
        self.assertIn("900", t)
        self.assertIn("17 giorni", t)
        self.scrivi("docs/struttura-preventivo.md", "- Validità 10 giorni")
        r, e = server.risposta_pannello(q, {"locale": True})
        self.assertNotIn("17 giorni", str(e))
        self.assertIn("discordanti", str(e))
        self.web.assert_not_called()

    def test_domanda_naturale_note(self):
        self.scrivi("docs/prova-operativa.md", "Nota di prova operativa da ignorare")
        self.chiedi("Crea una nota Prova operativa nel vault con testo Consegna giovedì")
        for q in [
            "Che cosa dice la nota Prova operativa?",
            "Puoi leggermi la nota Prova operativa nel vault?",
            "Cerca Prova operativa nel vault",
            "Leggi la nota Prova operativa nel vault?",
        ]:
            with self.subTest(q=q):
                r = self.chiedi(q)
                self.assertIn("Consegna giovedì", r)
                self.assertIn("Prova operativa.md", r)
        r, _ = server.risposta_whatsapp(
            "Cosa dice la nota Prova operativa?", {"_profilo_wa": "me", "_ingresso_verificato": True}
        )
        self.assertIn("Consegna giovedì", r)
        self.chiedi("Crea una cartella Studio nel vault")
        self.chiedi("Crea una nota Studio/Prova operativa nel vault con testo Seconda")
        r = self.chiedi("Che cosa dice la nota Prova operativa?")
        self.assertIn("Più corrispondenze", r)
        self.assertNotIn("Consegna giovedì", r)
        self.assertIn("Seconda", self.chiedi("Cosa dice la nota Studio/Prova operativa?"))
        self.web.assert_not_called()

    def test_confronti_mercato(self):
        import analisi_mercato as a

        self.scrivi(
            "docs/checklist-sicurezza.md",
            "Voto complessivo 87 su 100 per un gestionale con dati di clienti.",
        )
        self.scrivi(
            "docs/procedura-aggiornamento-vault.md",
            "Gestionali: i dati dei clienti sono in projects/clienti.",
        )
        self.scrivi("data/listino.md", "Gestionali a preventivo.")
        self.web.return_value = [
            dict(
                url="https://example.org/studio",
                published_date="2026-04-06",
                content="# I 10 gestionali per ristoranti. Dati dei clienti condivisi. Commissioni da 2 euro per coperto.",
            )
        ]
        with patch.object(a, "agente", return_value={"fonti": [0, 1, 2]}):
            r, e = server.risposta_pannello("Analisi di mercato sui gestionali per ristoranti", {})
        report = (self.v / e["rapporto"]).read_text()
        self.assertNotIn("discordanza", r)
        self.assertIn("una sola fonte", e["voce"])
        self.assertNotIn("checklist-sicurezza", report)
        self.assertNotIn("aggiornamento-vault", report)
        self.assertIn("listino.md", report)
        self.assertNotIn("\n# I 10", report)

    def test_mercato_stessa_misura(self):
        import analisi_mercato as a

        self.scrivi(
            "data/ricerca.md",
            "Gestionali per ristoranti. Nel 2025 quota di mercato di Alfa in Italia 12%.",
        )
        with patch.object(a, "agente", return_value={"fonti": [0]}):
            for anno, nome, valore, conflitto in [
                (2025, "Alfa", 18, True),
                (2025, "Beta", 18, False),
                (2024, "Alfa", 18, False),
                (2025, "Alfa", 12, False),
            ]:
                self.web.return_value = [
                    dict(
                        url="https://example.org/studio",
                        published_date="2026-04-06",
                        content=f"Gestionali per ristoranti. Nel {anno} quota di mercato di {nome} in Italia {valore}%.",
                    )
                ]
                r, e = server.risposta_pannello("Analisi di mercato sui gestionali per ristoranti", {})
                self.assertEqual("discordanza" in r, conflitto, r)

    def test_lettura_sicura_successiva(self):
        self.chiedi("Crea una nota Memo nel vault con testo Testo di prova")
        q = "Cosa dice la nota Memo?"

        def wa():
            return server.risposta_whatsapp(q, {"_profilo_wa": "me", "_ingresso_verificato": True})[0]

        self.assertIn("Testo di prova", wa())
        self.scrivi("Memo.md", "Nuova password fittizia: riservatissimo")
        self.assertNotIn("riservatissimo", wa())
        self.assertNotIn("riservatissimo", self.chiedi("Cerca fra i miei appunti Memo"))
        self.web.assert_not_called()

    def test_cartella_archivio_wordpress(self):
        self.scrivi("Sito/wp-config.php", "contenuto")
        (self.v / "Sito/annidato").mkdir()
        self.chiedi("Crea una nota Sito/annidato/prova nel vault con testo Esempio")
        self.assertFalse((self.v / "Sito/annidato/prova.md").exists())
        self.chiedi("Crea una nota SitoNuovo nel vault con testo Esempio")
        self.assertTrue((self.v / "SitoNuovo.md").is_file())

    def test_struttura_obsidian(self):
        import analisi_mercato as a

        for nome in (
            "docs/procedura-aggiornamento-vault",
            "docs/processo-di-lavoro",
            "data/dati-listino-2026",
            "Self/self-identita-andrea-salardi",
            "sources/00 - Indice azienda",
        ):
            self.scrivi(nome + ".md", "Ogni nota nuova richiede frontmatter completo.")
        self.chiedi("Crea una cartella Studio nel vault")
        self.chiedi("Crea una nota Studio/Progetto nel vault con testo Consegna giovedì")
        p = self.v / "Studio/Progetto.md"
        self.assertIn('tags: ["studio"', p.read_text())
        self.assertIn("created:", p.read_text())
        self.assertGreaterEqual(p.read_text().count("[["), 3)
        self.chiedi("Aggiorna la nota Studio/Progetto nel vault con testo Consegna venerdì")
        r = self.chiedi("Leggi la nota Progetto nel vault")
        self.assertIn("Consegna venerdì", r)
        self.assertNotIn("tags:", r)
        self.assertEqual(p.read_text().count("created:"), 1)
        self.chiedi("Crea una nota Studio/Testo.txt nel vault con testo Senza intestazione")
        self.assertEqual((p.parent / "Testo.txt").read_text().strip(), "Senza intestazione")
        with patch.object(a, "agente", return_value={"fonti": []}):
            r, e = server.risposta_pannello("Analisi di mercato sui gelati", {"locale": True})
        relazione = (self.v / e["rapporto"]).read_text()
        self.assertIn('tags: ["outputs"', relazione)
        self.assertIn("[[dati-listino-2026]]", relazione)
        self.assertIn(e["rapporto"], self.chiedi("Riprendi l'ultima analisi di mercato"))

    def test_seguito_verifica_whatsapp(self):
        import analisi_mercato as a

        wa = {"_profilo_wa": "me"}
        q = "Fammi un'analisi di mercato sui gestionali per ristoranti."
        db = self.env["JARVIS_MARK_III_CRONOLOGIA"]
        with patch.object(a, "agente", return_value={"fonti": []}):
            _, e = server.risposta_whatsapp(q, wa)
            evento = e["_evento_wa"]
            # Il rapporto registrato alle 11.18 non comprendeva ancora il settore.
            import json

            evento["tema"] = json.dumps({"tipo": "analisi_mercato", "rapporto": e["rapporto"]})
            server.vi_dialoghi.salva(db, evento)
            iniziali = {c.args[0] for c in self.web.call_args_list}
            self.web.reset_mock()
            for messaggio in ["ok procedi alla verifica, analizza", "verifica la domanda"]:
                r, esito = server.risposta_whatsapp(messaggio, wa)
                self.assertIn("rapporto", esito, r)
                self.assertNotEqual(esito["rapporto"], e["rapporto"])
                self.assertIn("gestionali per ristoranti", r.lower())
                richieste = {c.args[0] for c in self.web.call_args_list}
                self.assertTrue(richieste and not richieste & iniziali)
                self.assertTrue(all("gestionali per ristoranti" in t for t in richieste))
                self.assertEqual(esito["_evento_wa"]["domanda"], messaggio)
                self.assertIsNotNone(esito["_evento_wa"]["precedente"])
                server.vi_dialoghi.salva(db, esito["_evento_wa"])
                self.web.reset_mock()
            r2, _ = server.risposta_whatsapp("Riprendi l'ultima analisi di mercato", wa)
            self.assertIn(esito["rapporto"], r2)
            for msg in ("non procedere", "ok procedi alla verifica, e invia a Rossi", "ok"):
                server.risposta_whatsapp(msg, wa)
            r, _ = server.risposta_whatsapp(
                "ok procedi alla verifica, analizza", {"_profilo_wa": "estraneo"}
            )
            self.assertNotIn("gestionali", r.lower())
            self.web.assert_not_called()

    def test_links_rapporti(self):
        nome = "2026-12-16-gestionali-per-ristoranti"
        base = "Crea una nota Indice nel vault con testo "
        self.scrivi("outputs/analisi-mercato/" + nome + ".md", "# Analisi")
        for testo in [
            "[[2026-12-16-inesistente]]",
            "2026-12-16",
            "[[" + nome + "]] codice di accesso 999999",
            "[[2026-12-16-111111]]",
        ]:
            self.assertIn("non ho scritto", self.chiedi(base + testo))
        self.assertIn("Ho salvato", self.chiedi(base + "[[" + nome + "]]"))
        self.assertIn(nome, (self.v / "Indice.md").read_text())

    def test_audio_della_verifica(self):
        import voce_scelta

        testo = "Prima di sviluppare, chiederei ai potenziali acquirenti che cosa usano oggi."
        self.assertEqual(voce_scelta.prepara_testo(testo, integrale=True), testo)
        self.assertIn(
            "intelligenza artificiale", voce_scelta.prepara_testo("La sigla AI.", integrale=True)
        )


class Uscite(unittest.TestCase):
    def setUp(self):
        import io
        from unittest.mock import Mock
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.v = base / "vault"
        p = self.v / "projects/clienti/zenit/00-anagrafica/cliente-zenit.md"
        p.parent.mkdir(parents=True)
        self.segreto = "SentinellaViolaZeta"
        p.write_text("Settore: " + self.segreto)
        self.env = dict(JARVIS_VAULT_LETTURA=str(self.v), JARVIS_PERSONALE="1",
                        JARVIS_BANCA_PRIORITARIA="1", GROQ_API_KEY="test", GEMINI_API_KEY="test",
                        JARVIS_MARK_III_CRONOLOGIA=str(base / "isolato.db"))
        self.enterContext(patch.multiple(server, PERSONALE=True, MARK_V=True, env=self.env))
        self.enterContext(patch.object(server.fornitori, "chiave", return_value="test"))
        self.corpi = []

        def registra(req, *args, **kw):
            self.corpi.append((getattr(req, "full_url", ""), (getattr(req, "data", b"") or b"").decode()))
            return io.BytesIO(b'{"choices":[{"message":{"content":"Risposta pubblica"}}],"candidates":[]}')
        self.enterContext(patch("urllib.request.urlopen", side_effect=registra))
        self.enterContext(patch.object(server.fornitori, "build_opener", return_value=Mock(open=registra)))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("rete reale")))

    def tearDown(self):
        self.assertNotIn(self.segreto, str(self.corpi))

    def test_sentinella(self):
        testo, _ = server.risposta_pannello("Qual è il settore del cliente Zenit?", {"locale":True})
        self.assertTrue(testo)
        q = "Zenit " + self.segreto
        server.genera_bozza_file("txt", q)
        server.modello_strategia("Verifica", q)
        for modello in (server.prova_groq, server.prova_gemini):
            modello("Controlla", cronologia=[{"ruolo":"user", "testo":q}])
        self.assertEqual(len(self.corpi), 0)

    def test_vault_senza_risposta(self):
        with patch.object(server, "_ragiona", return_value="risposta remota") as llm:
            r, _ = server.risposta_pannello("Cosa trovi nel vault su un argomento inesistente?", {"locale":True})
            self.assertRegex(r.lower(), r"non (?:ho trovato|trovo|riesco)|quale argomento|manca")
            server.chiedi("Ciao, puoi aiutarmi con Zenit?")
            llm.assert_not_called()
        self.assertEqual(self.corpi, [])

    def test_domanda_pubblica(self):
        self.assertEqual(server._ragiona("Che cos'è la fotosintesi?"), "Risposta pubblica")
        self.assertEqual(len(self.corpi), 1)
        self.assertIn("api.groq.com", self.corpi[0][0])
        self.assertIn("fotosintesi", self.corpi[0][1])

    def test_agente_interno_locale(self):
        import analisi_mercato as a
        with patch.object(a.fornitori, "richiesta", return_value={
            "choices":[{"message":{"content":'{"fonti":[0]}'}}]}) as api:
            esito = a.agente("interno", {"evidenze": {0:"servizio o procedura"}})
            self.assertEqual(esito["fonti"], [0])
            api.assert_not_called()
