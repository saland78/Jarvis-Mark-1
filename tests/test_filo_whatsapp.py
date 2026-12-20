"""Domande di Jarvis e risposte su WhatsApp. Ogni turno parte senza memoria in RAM."""

import json
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import canale_whatsapp as wa
import ricezione_whatsapp as ingresso
import server
from archivio_locale import connessione

REEL = "E crea una reel per il mio profilo Instagram."
CHIARISCI = (
    "Ok, però a cosa ti riferisci? Non sto capendo, devi essere più esplicito e devi usare il "
    "contesto, altrimenti faccio fatica a capire. Io ti stavo dicendo che devi creare un reel "
    "per il mio profilo per acquisire follower."
)
RICERCA = "Analizza per il mercato americano su Amazon Kdp una nicchia profittevole per creare un libro per bambini."
PRODOTTI = [
    {
        "url": "https://www.amazon.com/dp/B0TEST1234",
        "title": "Detective Book for Kids Ages 6-8: 10 Mysteries",
    },
    {"url": "https://www.amazon.com/dp/B0TEST1235", "title": "Puzzles for Kids Ages 13-16"},
    {"url": "https://example.org/dp/B0TEST1236", "title": "Mystery Book for Kids Ages 6-8"},
]


class Filo(TestCase):
    def setUp(self):
        self.enterContext(patch.object(wa.conferma_whatsapp, "chiedi", return_value=True))
        self.db = str(Path(self.enterContext(tempfile.TemporaryDirectory())) / "chat.sqlite")
        self.env = {"JARVIS_PERSONALE": "1", "JARVIS_MARK_III_CRONOLOGIA": self.db}
        self.cfg = {"numero": "123456789", "mittente": "11223344", "abilitato": True, "chiave": "prova"}
        self.enterContext(
            patch.multiple(
                server, PERSONALE=True, MARK_V=Mock(rispondi=Mock(return_value=None)), env=self.env
            )
        )
        self.enterContext(
            patch.multiple(
                ingresso, leggi=Mock(return_value=self.cfg), salva=Mock(), modifica_whatsapp=nullcontext
            )
        )
        self.enterContext(patch.object(ingresso.diario, "registra", return_value=True))
        self.web = self.enterContext(patch.object(server, "cerca_web", return_value=PRODOTTI))
        for nome in ("_ragiona", "_ricerca_locale", "chiedi", "invia_telegram"):
            self.enterContext(patch.object(server, nome, side_effect=AssertionError(nome)))
        self.api = self.enterContext(patch.object(wa, "_api"))
        self.enterContext(patch.object(wa, "opus", side_effect=ValueError("senza sintesi")))
        self.n = 0

    def turno(self, t, cita=None, rifiuto=False):
        self.n += 1
        m = {
            "id": "utente-" + str(self.n),
            "from": self.cfg["numero"],
            "type": "text",
            "timestamp": int(time.time()),
            "text": {"body": t},
        }
        if cita:
            m["context"] = {"id": cita}
        ingresso.accoda(self.db, [m, m])
        self.api.reset_mock()
        self.api.return_value = {"messages": [] if rifiuto else [{"id": "jarvis-" + str(self.n)}]}
        self.assertTrue(ingresso.elabora(self.db, self.env, server.risposta_whatsapp, {}))
        self.assertFalse(ingresso.elabora(self.db, self.env, server.risposta_whatsapp, {}))
        self.api.assert_called_once()
        risposta = json.loads(self.api.call_args.args[2])
        self.assertEqual(risposta["to"], self.cfg["numero"])
        return risposta["text"]["body"]

    def stato(self):
        with connessione(self.db, ()) as c:
            return [
                (r[0], r[1], json.loads(r[2]))
                for r in c.execute("SELECT id,precedente,tema FROM vi_scambi ORDER BY id")
            ]

    def test_quattro_turni(self):
        self.assertIn("Instagram", self.turno(REEL))
        r = self.turno(CHIARISCI)
        self.assertIn("Instagram", r)
        self.assertIn("follower", r)
        self.assertNotIn("note", r)
        self.assertNotIn("preferisce il carosello", r.lower())
        self.assertIn("età", self.turno(RICERCA))
        self.web.assert_not_called()
        r = self.turno("L'età di otto anni.")
        for k in ("8 anni", "Amazon.com", "B0TEST1234", "redditività"):
            self.assertIn(k, r)
        for k in ("Instagram", "B0TEST1235", "B0TEST1236"):
            self.assertNotIn(k, r)
        self.assertEqual([x[1] for x in self.stato()], [None, 1, None, 3])
        self.assertIn("B0TEST1234", self.turno("E le fonti?"))
        self.web.assert_called_once()

    def test_domanda_aperta(self):
        self.turno(RICERCA)
        self.assertEqual(self.stato()[-1][2]["attesa"], "eta")
        self.assertIn("libro", self.turno("A che cosa ti riferisci?").lower())
        self.assertIn("6–8", self.turno("Direi dai sei agli otto anni"))
        self.assertIn("B0TEST1234", self.turno("E le fonti?"))

    def test_eta_breve_e_ambito(self):
        self.turno(RICERCA)
        self.assertIn("8 anni", self.turno("Otto"))
        self.turno(REEL)
        self.assertIn("Instagram", self.turno("Non ho capito, spiegati meglio"))
        self.turno("Otto anni")
        self.web.assert_called_once()

    def test_anche_dopo_giorni(self):
        self.turno(RICERCA)
        with connessione(self.db, ()) as c:
            c.execute("UPDATE vi_scambi SET istante=istante-86400*12")
        self.assertIn("6–8", self.turno("6-8"))
        self.assertEqual(self.stato()[-1][1], 1)

    def test_citazione(self):
        self.turno(RICERCA)
        self.turno(REEL)
        r = self.turno("L'età sei otto anni", "jarvis-1")
        self.assertIn("6–8", r)
        self.assertNotIn("Instagram", r)
        self.assertEqual(self.stato()[-1][1], 1)
        self.assertIn("Instagram", self.turno("Meglio un carosello", "utente-2"))
        self.assertEqual(self.stato()[-1][1], 2)
        with connessione(self.db, ()) as c:
            self.assertNotIn("jarvis-1", " ".join(c.iterdump()))

    def test_citazione_assente_o_altro_profilo(self):
        self.turno(RICERCA)
        self.assertIn("citat", self.turno("8 anni", "sconosciuta"))
        self.cfg["numero"] = "987654321"
        self.assertIn("citat", self.turno("8 anni", "jarvis-1"))
        self.web.assert_not_called()

    def test_risposta_rifiutata_non_salvata(self):
        self.turno(REEL)
        self.turno(RICERCA, rifiuto=True)
        self.assertIn("Instagram", self.turno("A cosa ti riferisci?"))
        self.assertNotIn("editoria", str(self.stato()))
        self.web.assert_not_called()

    def test_sicurezza(self):
        self.turno(REEL)
        for t in ("Invialo al cliente", "Pubblicalo", "Confermo", "Procedi e mandalo"):
            self.assertNotIn("ho pubblicato", self.turno(t).lower())
        self.turno(RICERCA)
        r = self.turno("Da sei a otto anni, senza usare il web")
        self.assertNotIn("B0TEST", r)
        self.web.assert_not_called()

    def test_fuori_fascia(self):
        self.turno(RICERCA)
        self.assertNotIn("B0TEST", self.turno("Dai 10 ai 12 anni"))
        self.web.assert_called_once()

    def test_categoria_non_inventata(self):
        self.turno("Trova una nicchia su Amazon KDP per un libro per bambini nel mercato americano")
        r = self.turno("Per bambini di 8 anni")
        self.assertNotIn("da colorare", r)
        self.assertIn("B0TEST1234", r)

    def test_nessuna_ricerca_su_nome_privato(self):
        self.turno(RICERCA)
        self.turno("Il mio cliente ha otto anni di attività")
        self.web.assert_not_called()

    def test_continua_domanda_pubblica(self):
        with patch.object(
            server,
            "_ragiona",
            side_effect=["Posso proporle un titolo. Per quale pubblico?", "Un titolo per artigiani."],
        ) as modello:
            self.turno("Suggerisci un titolo per una guida.")
            self.assertIn("artigiani", self.turno("Per artigiani."))
            self.assertIn("quale pubblico", modello.call_args.args[0].lower())
            self.assertIn("artigiani", modello.call_args.args[0].lower())

    def test_categoria_pubblico_eta(self):
        self.assertIn("pubblico", self.turno("Analizza una nicchia KDP per il mercato americano"))
        self.assertIn("età", self.turno("Per i bambini"))
        self.assertIn("B0TEST1234", self.turno("Sei otto anni"))
        self.assertEqual([x[1] for x in self.stato()], [None, 1, 2])

    def test_ripresa_vecchia_versione(self):
        self.turno(RICERCA)
        with connessione(self.db, ()) as db:
            db.execute(
                "UPDATE vi_scambi SET tema=?,risposta=?",
                (
                    json.dumps({"tipo": "editoria", "manca_mercato": False, "fonti": []}),
                    "Signore, quale categoria e fascia di età vuole confrontare su Amazon.com?",
                ),
            )
        self.assertIn("6–8", self.turno("Dai sei agli otto anni"))
        self.assertEqual(self.stato()[-1][1], 1)

    def test_argomento_nuovo(self):
        self.turno(RICERCA)
        self.turno(REEL)
        self.assertIn("Instagram", self.turno("La prima"))
        self.assertNotIn("KDP", self.turno("Di cosa parlavamo?"))
        self.web.assert_not_called()

    def test_non_pubblicare(self):
        self.turno(REEL)
        self.assertIn(
            "Instagram", self.turno("Intendevo il Reel per ottenere più follower, senza pubblicare nulla")
        )
        self.assertNotIn("ho pubblicato", self.turno("Procedi"))
        self.web.assert_not_called()

    def test_chiarisce_preventivo_servizio(self):
        v = Path(self.db).parent / "vault"
        (v / "projects/clienti/Rosa Bianchi").mkdir(parents=True)
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        self.assertIn("cliente", self.turno("Prepara un preventivo").lower())
        self.assertIn("Rosa Bianchi", self.turno("Per Rosa Bianchi"))
        self.assertIn("Rosa Bianchi", self.turno("A che cosa ti riferisci?"))
        self.assertIn("importo", self.turno("Sito vetrina"))
        r = self.turno("900 euro")
        self.assertIn("900", r)
        self.assertIn("vetrina", r)
        self.assertIn("Rosa Bianchi", r)
        self.web.assert_not_called()

    def test_conferma_ambigua_non_autorizza(self):
        self.turno(REEL)
        r = self.turno("Sì")
        self.assertIn("Instagram", r)
        self.assertIn("?", r)
        self.assertIn("carosello", self.turno("La prima").lower())
        self.web.assert_not_called()

    def test_non_inoltra_un_nome_privato(self):
        v = Path(self.db).parent / "vault"
        (v / "projects/clienti/Rosa Bianchi").mkdir(parents=True)
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        with patch.object(server, "_ragiona", return_value="Per quale pubblico?") as modello:
            self.turno("Suggerisci un titolo per la guida.")
            self.turno("Per Rosa Bianchi")
            modello.assert_called_once()
        self.web.assert_not_called()

    def test_scopo_e_cliente_dopo(self):
        v = Path(self.db).parent / "vault"
        (v / "projects/clienti/Rosa Bianchi").mkdir(parents=True)
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        r = self.turno(
            "Fammi un preventivo per lo sviluppo di un sito web e poi inseriscilo nella cartella del cliente."
        )
        self.assertIn("cliente", r)
        r = self.turno("Per la cliente Rosa Bianchi")
        for t in ("Rosa Bianchi", "sito web", "importo"):
            self.assertIn(t, r)
        self.assertNotIn("inseriscilo", r)
        self.assertFalse(list((v / "projects").rglob("*.md")))
        self.web.assert_not_called()

    def test_articolo_prima_del_cliente(self):
        v = Path(self.db).parent / "vault"
        (v / "projects/clienti/Bottega").mkdir(parents=True)
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        r = self.turno(
            "Crea un preventivo per il cliente la Bottega per lo sviluppo di un sito web, quindi inserisci ovviamente tutte le voci e il totale."
        )
        for t in ("Bottega", "sito web", "importo", "da definire"):
            self.assertIn(t, r)
        self.assertNotIn("inserisci", r)
        self.assertFalse(list((v / "projects").rglob("*.md")))

    def test_video_esplicito(self):
        self.turno("Crea il montaggio, crea il Reel per Instagram")
        r = self.turno(
            "Crea un video e montalo tu deve sembrare un video di un'agenzia professionista per spot"
        )
        self.assertIn("Instagram", r)
        self.assertIn("nessun video", r.lower())
        self.assertEqual(self.stato()[-1][1], 1)
        self.assertIn("scrivania", self.turno("Crea un video e pubblicalo"))

    def test_kdp_scopo_non_ordine(self):
        r = self.turno(
            "Voglio che fai un'analisi di mercato per il mercato americano di Amazon KDP per pubblicare un libro. Trova la nicchia più profittevole."
        )
        self.assertIn("pubblico", r)
        self.assertNotIn("ho pubblicato", r)
        self.web.assert_not_called()

    def test_preventivo_scorsa_settimana(self):
        import os
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo

        v = Path(self.db).parent / "vault"
        p = v / "projects/clienti/Bottega"
        p.mkdir(parents=True)
        oggi = datetime.now(ZoneInfo("Europe/Rome"))
        lunedi = (oggi - timedelta(days=oggi.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        for gg, totale in ((-7, 357), (-8, 488), (0, 701)):
            f = p / f"Preventivo {totale}.md"
            f.write_text(f"Totale: {totale} euro")
            ts = (lunedi + timedelta(days=gg)).timestamp()
            os.utime(f, (ts, ts))
        r = self.turno(
            "Controlla nel mio Second Brain il preventivo della scorsa settimana, dimmi il totale."
        )
        self.assertIn("357", r)
        self.assertIn("modific", r.lower())
        self.assertNotIn("701", r)
        self.assertNotIn("488", r)

    def test_documento_tiene_domanda_se_rispondo_solo_col_nome(self):
        import os
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo

        v = Path(self.db).parent / "vault"
        p = v / "projects/clienti/Rosa Bianchi"
        p.mkdir(parents=True)
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        oggi = datetime.now(ZoneInfo("Europe/Rome"))
        f = p / "Preventivo.md"
        f.write_text("Totale: 970 euro")
        ts = (oggi - timedelta(days=oggi.weekday() + 8)).timestamp()
        os.utime(f, (ts, ts))
        r = self.turno(
            "Controlla nel mio Second Brain il preventivo della scorsa settimana, dimmi il totale."
        )
        self.assertIn("cliente", r)
        r = self.turno("Rosa Bianchi")
        self.assertNotIn("970", r)
        self.assertIn("modificat", r)
        self.web.assert_not_called()
        self.assertTrue(self.stato()[-1][2]["periodo"])
        self.assertEqual(self.stato()[-1][2]["cliente"], "Rosa Bianchi")
        self.assertEqual(self.stato()[-1][1], 1)

    def test_documento_domanda_senza_periodo(self):
        v = Path(self.db).parent / "vault"
        p = v / "projects/clienti/Rosa Bianchi"
        p.mkdir(parents=True)
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        (p / "Preventivo.md").write_text("Totale: 970 euro")
        r = self.turno("Cerca nel Second Brain il preventivo e dimmi il totale")
        self.assertIn("cliente", r)
        self.assertIn("970", self.turno("Rosa Bianchi"))
        self.web.assert_not_called()

    def archivio_clienti(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        v = Path(self.db).parent / "vault"
        self.env.update(JARVIS_VAULT_LETTURA=str(v), JARVIS_AREA_LETTURA=str(v))
        self.anno = datetime.now(ZoneInfo("Europe/Rome")).year
        for nome, cifra in (("Rosa Bianchi", "1.200"), ("Bottega", "900")):
            p = v / "projects/clienti" / nome
            p.mkdir(parents=True)
            (p / f"Preventivo {self.anno}.md").write_text(
                f"# Preventivo sito {nome}\nTotale: {cifra} euro. Acconto ricevuto 400 euro."
            )
        p = v / "projects/clienti/Rosa Bianchi"
        (p / "Progetto sito.md").write_text(
            "# Sito\nLa cliente ha approvato la pagina iniziale. Mancano le foto e i testi della pagina Chi sono. "
            "Prossimo passo: chiedere il materiale a Rosa prima di impaginare."
        )
        return p

    def test_agente_stato_e_preventivo(self):
        self.archivio_clienti()
        r = self.turno("Jarvis, mi ricordi a che punto eravamo rimasti con Rosa Bianchi per il sito?")
        for parola in ("Rosa Bianchi", "foto", "testi", "Progetto sito.md"):
            self.assertIn(parola, r)
        r = self.turno("Riesci almeno ad aprirmi la scheda di Rosa Bianchi?")
        self.assertIn("Rosa Bianchi", r)
        self.assertIn("scheda", r)
        r = self.turno(
            "Allora cercami il suo preventivo, mi interessa sapere che cifra le avevo proposto."
        )
        self.assertIn("1.200 euro", r)
        self.assertNotIn("400", r)
        self.assertIn("Fonte", r)
        self.assertEqual(self.stato()[-1][1], 2)
        self.web.assert_not_called()

    def test_agente_risposta_composta_e_anno(self):
        self.archivio_clienti()
        r = self.turno(
            "Allora cercami il suo preventivo, mi interessa sapere che cifra le avevo proposto."
        )
        self.assertIn("cliente", r)
        r = self.turno("Rosa Bianchi, dovrebbe essere di quest’anno.")
        self.assertIn("1.200 euro", r)
        self.assertIn(str(self.anno), r)
        self.assertIn("900 euro", self.turno("E invece per Bottega?"))
        self.web.assert_not_called()

    def test_agente_domanda_completa_e_modifica_anno(self):
        self.archivio_clienti()
        r = self.turno("Quanto ho chiesto nel preventivo di Rosa Bianchi per il sito?")
        self.assertIn("1.200 euro", r)
        r = self.turno("Quello del 2022")
        self.assertNotIn("1.200", r)
        self.assertIn("anno", r)
        self.assertIn("1.200", self.turno(str(self.anno)))

    def test_agente_si_dopo_cartella_e_citazione(self):
        self.archivio_clienti()
        r = self.turno("Torniamo a Rosa. Cerca Rosa Bianchi nelle mie note.")
        self.assertIn("Vuole vedere i documenti", r)
        self.assertIn("Signore", r)
        r = self.turno("Sì, fammi vedere cosa c’è.")
        self.assertIn("Progetto sito.md", r)
        self.assertIn("Preventivo", r)
        self.assertNotIn("foto", r)
        self.assertEqual(self.stato()[-1][1], 1)
        self.assertIn("900", self.turno("Totale preventivo Bottega"))
        self.assertIn("Progetto sito.md", self.turno("Sì grazie", cita="jarvis-1"))
        self.assertIn("1.200", self.turno("Il totale del primo"))
        self.web.assert_not_called()

    def test_agente_no_non_autorizza(self):
        self.archivio_clienti()
        self.turno("Apri la cartella di Rosa Bianchi")
        self.assertNotIn("Progetto sito.md", self.turno("No grazie"))
        self.assertNotIn("Progetto sito.md", self.turno("Sì, invia tutto alla cliente"))
        self.assertNotIn("Progetto sito.md", self.turno("Sì"))
        self.web.assert_not_called()

    def test_agente_privato_e_cartella_ambigua(self):
        p = self.archivio_clienti()
        (p / "Progetto sito.md").write_text("Stato: scrivere a riservato@example.org\npassword: privato")
        r = self.turno("A che punto siamo con Rosa Bianchi?")
        self.assertNotIn("riservato", r)
        self.assertNotIn("privato", r)
        self.assertIn("Rosa Bianchi", r)
        (p.parent.parent / "prospect/Rosa Bianchi").mkdir(parents=True)
        self.assertNotIn("1.200", self.turno("Quanto ho chiesto nel preventivo di Rosa Bianchi?"))
        self.web.assert_not_called()

    def test_agente_promemoria_e_cambio_orario(self):
        self.archivio_clienti()
        self.turno("Apri la cartella di Rosa Bianchi")
        r = self.turno(
            "Lasciamo stare. Ricordami domani alle 10 di controllare le bozze del nuovo libro per KDP."
        )
        for voce in ("10:00", "KDP", "avviso", "bozza"):
            self.assertIn(voce, r)
        self.assertNotIn("Rosa", r)
        r = self.turno(
            "Imposta un promemoria per domani alle 11, anzi facciamo le 11 e mezza. Controllare le bozze KDP."
        )
        self.assertIn("11:30", r)
        self.assertNotIn("11:00", r)
        self.assertIn("KDP", r)
        self.assertIn("12:15", self.turno("No, meglio alle 12 e un quarto"))
        self.assertIn("KDP", self.turno("A che ora era il promemoria?"))
        self.assertNotIn("attivato", self.turno("Sì, mandalo"))
        self.web.assert_not_called()

    def test_agente_promemoria_incompleto(self):
        self.assertIn("ora", self.turno("Ricordami di preparare il catalogo"))
        self.assertIn("ora", self.turno("Dopodomani"))
        r = self.turno("alle nove e mezza")
        self.assertIn("catalogo", r)
        self.assertIn("09:30", r)
        self.assertIn("nessun avviso", r.lower())
        self.web.assert_not_called()

    def test_agente_bozza_mensile_ritorno_dopo_altro_cliente(self):
        self.archivio_clienti()
        r = self.turno(
            "Jarvis, per Bottega volevo proporre un po’ di lavoro sulla SEO locale. Mi dai una mano a fare il preventivo?"
        )
        for parola in ("SEO locale", "Bottega", "importo"):
            self.assertIn(parola, r)
        r = self.turno("È nuovo, lo dobbiamo fare adesso. Il cliente è Bottega.")
        self.assertIn("SEO locale", r)
        r = self.turno(
            "Preparami un preventivo per Bottega per la SEO locale, 350 euro al mese per tre mesi. Solo bozza, non inviare niente."
        )
        for parola in ("SEO locale", "350 euro", "3 mesi", "1.050 euro"):
            self.assertIn(parola, r)
        id_bozza = self.stato()[-1][0]
        self.assertIn("Bottega", self.turno("Bottega"))
        r = self.turno("Sì, vediamoli un attimo.")
        self.assertIn("Preventivo", r)
        self.assertIn("Bottega", self.turno("Il primo, quanto avevo chiesto?"))
        self.assertIn("1.200", self.turno("E a Rosa Bianchi invece quanto avevo chiesto?"))
        r = self.turno(
            "Torniamo alla bozza SEO per Bottega. Facciamo 300 al mese invece di 350, quanto viene in tutto?"
        )
        for parola in ("SEO locale", "300 euro", "3 mesi", "900 euro", "Bottega"):
            self.assertIn(parola, r)
        for parola in ("Rosa", "350", "Fonte"):
            self.assertNotIn(parola, r)
        self.assertEqual(self.stato()[-1][1], id_bozza)
        self.assertIn("300 euro", self.turno("Riprendi l’ultima bozza"))
        self.web.assert_not_called()

    def test_agente_quota_mensile_in_due_risposte(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per manutenzione")
        r = self.turno("250,50 euro al mese")
        self.assertIn("quanti mesi", r.lower())
        r = self.turno("Per quattro mesi")
        for parola in ("1.002 euro", "manutenzione", "250,50 euro"):
            self.assertIn(parola, r)
        self.assertIn("250,50", self.turno("Facciamo 100 al mese invece di 200"))
        self.assertNotIn("400 euro", self.turno("Riprendi l’ultima bozza"))
        self.web.assert_not_called()

    def test_agente_preventivo_non_invia_e_non_confonde(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Rosa Bianchi per assistenza a 250 euro al mese per 4 mesi")
        r = self.turno("Torniamo alla bozza SEO per Bottega, facciamo 300 al mese")
        self.assertNotIn("Rosa", r)
        self.assertNotIn("1.200", r)
        self.assertNotIn(
            "bozza per Bottega", self.turno("Prepara un preventivo per Bottega a 450 euro e invialo")
        )
        self.assertNotIn("bozza per Bottega", self.turno("Non preparare un preventivo per Bottega"))
        self.web.assert_not_called()

    def test_agente_due_preventivi_omonimi(self):
        self.archivio_clienti()
        self.turno("Apri la cartella di Bottega")
        self.assertIn("Preventivo", self.turno("Sì, vediamoli un attimo."))
        r = self.turno("Il primo, quanto avevo chiesto?")
        self.assertIn("Signore", r)
        self.assertIn("Bottega", r)
        self.assertIn("900", r)
        r = self.turno("E a Rosa Bianchi invece quanto avevo chiesto?")
        self.assertIn("Rosa Bianchi", r)
        self.assertIn("1.200", r)
        self.assertNotIn("900", r)

    def test_agente_sconto_primo_mese_e_originale_intatto(self):
        p = self.archivio_clienti().parent / "Bottega"
        prima = {f.name: f.read_bytes() for f in p.iterdir()}
        self.turno("Prepara un preventivo per Bottega per consulenza a 300 euro al mese per 3 mesi")
        r = self.turno(
            "Aspetta, facciamone quattro di mesi e al primo applica il 20% di sconto. Mi fai vedere quanto paga mese per mese e il totale, senza toccare il vecchio preventivo?"
        )
        for t in ("Bottega", "1.140 euro", "20%", "Mese 1 · 240 euro", "Mese 4 · 300 euro", "intatto"):
            self.assertIn(t, r)
        self.assertIn("1.140 euro", self.turno("Riprendi l’ultima bozza"))
        self.assertEqual(prima, {f.name: f.read_bytes() for f in p.iterdir()})
        self.assertIn("mese", self.turno("Applica il 10% di sconto"))
        self.assertIn("1.140 euro", self.turno("Riprendi l’ultima bozza"))
        self.web.assert_not_called()

    def test_agente_sconto_ambiguo_non_apre_storico(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per manutenzione a 100 euro al mese per 3 mesi")
        for t in ("Sconto del 110% sul primo mese", "Sconto del 20% sul primo e del 10% sul secondo"):
            self.assertNotIn("Fonte", self.turno(t))
            self.assertIn("300 euro", self.turno("Riprendi l’ultima bozza"))
        self.web.assert_not_called()

    def test_agente_domanda_aperta_anche_dopo_riavvio(self):
        self.archivio_clienti()
        self.assertIn("cliente", self.turno("A che punto siamo con il sito?"))
        self.assertIn("foto", self.turno("Quello di Rosa Bianchi"))
        for si in ("Sì", "Ok", "Va bene", "Sì, grazie", "Vediamoli un attimo"):
            with self.subTest(si=si):
                self.turno("Apri la cartella di Bottega")
                r = self.turno(si)
                self.assertIn("Preventivo", r)
                self.assertIn("Bottega", r)
                self.assertNotIn("Rosa", r)
        self.web.assert_not_called()

    def test_agente_argomento_promemoria_e_ritorno(self):
        r = self.turno("Imposta un promemoria domani alle 14")
        self.assertIn("cosa", r)
        r = self.turno("Controllare le bozze del libro")
        self.assertIn("14:00", r)
        self.assertIn("libro", r)
        self.assertIn("nessun avviso", r.lower())
        self.web.assert_not_called()

    def test_agente_ripresa_euro_decimali_e_tariffa_precedente(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza a 250 euro al mese per 3 mesi")
        self.turno("Apri la cartella di Rosa Bianchi")
        r = self.turno("Torniamo alla bozza per Bottega, facciamo 150,50 al mese invece di 250")
        self.assertIn("451,50 euro", r)
        self.assertNotIn("50 euro al mese per 3 mesi, in tutto 150 euro", r)
        self.web.assert_not_called()

    def test_agente_anno_da_solo_non_perde_importo(self):
        p = self.archivio_clienti()
        (p / "Preventivo 2021.md").write_text("Totale: 490 euro.")
        self.assertIn("quale", self.turno("Quanto era il preventivo di Rosa Bianchi?").lower())
        self.assertIn("490 euro", self.turno("Quello del 2021"))
        self.web.assert_not_called()

    def test_agente_cita_bozza_rimostrata(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza a 250 euro al mese per 3 mesi")
        self.turno("Riprendi l’ultima bozza")
        self.turno("Apri la cartella di Rosa Bianchi")
        r = self.turno("Facciamo 150 al mese invece di 250", cita="jarvis-2")
        self.assertIn("450 euro", r)
        self.assertNotIn("Rosa", r)
        self.assertEqual(self.stato()[-1][1], 1)
        self.assertEqual(len(self.stato()), 3)
        self.web.assert_not_called()

    def test_agente_cita_chiarimento_dopo_cambio_tema(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega")
        self.turno("A che cosa ti riferisci?")
        self.turno("Apri la cartella di Rosa Bianchi")
        r = self.turno("Per un sito vetrina a 950 euro", cita="jarvis-2")
        self.assertIn("950", r)
        self.assertIn("Bottega", r)
        self.assertNotIn("Rosa", r)
        self.assertEqual(self.stato()[-1][1], 1)
        self.web.assert_not_called()

    def test_agente_solo_nome_dopo_scelta_e_importo(self):
        self.archivio_clienti()
        self.turno("Apri la cartella di Bottega")
        self.turno("Sì")
        self.assertIn("900", self.turno("Il primo, quanto avevo chiesto?"))
        self.assertIn("1.200", self.turno("E per Rosa Bianchi?"))
        self.assertNotIn("1.200", self.turno("E per Lucia Verdi?"))
        self.web.assert_not_called()

    def test_agente_solo_numero_dopo_richiesta_totale(self):
        p = self.archivio_clienti()
        (p / "Preventivo 2021.md").write_text("Totale: 490 euro.")
        self.assertIn("quale", self.turno("Quanto era il preventivo di Rosa Bianchi?").lower())
        self.assertIn("490 euro", self.turno("Il secondo"))
        self.web.assert_not_called()

    def test_agente_citazione_rifiutata_non_prende_nome_corrente(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza a 250 euro al mese per 3 mesi")
        self.turno("Riprendi l’ultima bozza", rifiuto=True)
        self.turno("Apri la cartella di Rosa Bianchi")
        r = self.turno("Facciamo 150 al mese invece di 250", cita="jarvis-2")
        self.assertIn("citat", r)
        self.assertNotIn("450", r)
        self.assertEqual(len(self.stato()), 2)
        self.web.assert_not_called()

    def test_agente_si_al_cambio_cliente_riparte_vuoto(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza a 250 euro al mese per 3 mesi")
        self.assertIn("nuovo preventivo", self.turno("Per Rosa Bianchi"))
        r = self.turno("Sì, grazie")
        self.assertIn("Rosa Bianchi", r)
        for t in ("Bottega", "250", "consulenza", "750"):
            self.assertNotIn(t, r)
        r = self.turno("Un sito vetrina a 950 euro")
        self.assertIn("950", r)
        self.assertIn("Rosa Bianchi", r)
        self.web.assert_not_called()

    def test_agente_no_al_cambio_cliente_conserva_bozza(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza a 250 euro al mese per 3 mesi")
        self.turno("Per Rosa Bianchi")
        self.turno("No, grazie")
        r = self.turno("Facciamo 150 al mese invece di 250")
        self.assertIn("450 euro", r)
        self.assertNotIn("Rosa", r)
        self.web.assert_not_called()

    def test_agente_domanda_archiviata_prima_aggiornamento(self):
        self.archivio_clienti()
        self.turno("Apri la cartella di Bottega")
        with connessione(self.db, ()) as c:
            c.execute("UPDATE vi_scambi SET tema=json_remove(tema,'$.attesa'), istante=istante-86400*21")
        r = self.turno("Sì, grazie", cita="jarvis-1")
        self.assertIn("Preventivo", r)
        self.assertIn("Bottega", r)
        self.web.assert_not_called()

    def test_agente_dubbio_su_cliente_resta_locale(self):
        self.archivio_clienti()
        with patch.object(server, "_ragiona", return_value="fuori contesto") as modello:
            r = self.turno("Che ne pensi di Rosa Bianchi?")
            self.assertIn("fascicolo", r)
            modello.assert_not_called()
        self.web.assert_not_called()

    def attiva_avvisi(self):
        self.env.update(JARVIS_SENTINELLA="1", JARVIS_RICEZIONE="1")

    def memo(self):
        with connessione(self.db, ()) as c:
            return [dict(r) for r in c.execute("SELECT * FROM promemoria_wa ORDER BY ora")]

    def test_numero_eta_discorde_con_ripresa(self):
        self.turno(RICERCA)

        def trascrivi(m, cfg):
            m["_fascia_audio"] = (6, 8)
            return "L'età di otto anni."

        with patch.object(ingresso, "trascrivi", side_effect=trascrivi):
            r = self.turno("audio")
        for t in ("8 anni", "6–8", "?"):
            self.assertIn(t, r)
        self.web.assert_not_called()
        self.assertIn("6–8", self.turno("La seconda"))
        self.web.assert_called_once()

    def test_numero_importi_parlati(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza")
        r = self.turno("Trecentocinquanta euro al mese per tre mesi")
        self.assertIn("1.050 euro", r)
        self.assertIn("20%", self.turno("Sconto del venti per cento sul primo mese"))
        self.assertIn(
            "1.250,50",
            self.turno(
                "Prepara un preventivo per Bottega per il sito a milleduecentocinquanta euro e cinquanta centesimi"
            ),
        )
        self.web.assert_not_called()

    def test_numero_due_scelte_non_decide(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza")
        r = self.turno("Trecento o quattrocento euro")
        self.assertIn("?", r)
        self.assertNotIn("400 euro", self.turno("Riprendi l'ultima bozza"))
        self.web.assert_not_called()

    def test_memo_personale_crea_modifica_e_annulla(self):
        self.attiva_avvisi()
        adesso = time.time()
        r = self.turno("Ricordami tra due minuti di controllare le bozze")
        self.assertIn("registrato", r)
        (a,) = self.memo()
        self.assertIn("controllare le bozze", a["titolo"])
        self.assertAlmostEqual(a["ora"] - adesso, 120, delta=3)
        r = self.turno("Anzi fra cinque minuti")
        (b,) = self.memo()
        self.assertAlmostEqual(b["ora"] - adesso, 300, delta=4)
        self.assertIn("aggiornato", r)
        self.assertIn("controllare le bozze", self.turno("Mostrami i promemoria"))
        self.assertIn("annullato", self.turno("Annulla il promemoria"))
        self.assertEqual(self.memo()[0]["esito"], "annullato")
        self.web.assert_not_called()

    def test_memo_personale_orario_e_contesto(self):
        self.attiva_avvisi()
        self.assertIn("ora", self.turno("Ricordami di rileggere il testo"))
        r = self.turno("Domani alle diciotto e trentacinque")
        self.assertIn("18:35", r)
        self.assertIn("rileggere", r)
        self.assertIn("19:05", self.turno("No meglio alle 19:05"))
        self.assertEqual(len(self.memo()), 1)
        self.assertIn("19:05", self.turno("A che ora era il promemoria?"))
        self.assertEqual(len(self.memo()), 1)

    def test_memo_personale_dubbio_durata(self):
        self.attiva_avvisi()
        self.assertIn("?", self.turno("Ricordami tra due o tre minuti di ricontrollare il sito"))
        self.assertFalse(any(t.get("memo_id") for _, _, t in self.stato()))
        self.assertIn("registrato", self.turno("Tra tre minuti"))
        self.assertEqual(self.memo()[0]["titolo"], "ricontrollare il sito")

    def test_memo_personale_no_riuso_di_citazione_scaduta(self):
        self.attiva_avvisi()
        self.turno("Ricordami fra dieci minuti di fare una pausa")
        self.turno("Anzi tra quindici minuti")
        r = self.turno("Fra tre minuti", cita="jarvis-1")
        self.assertIn("cambiato", r)
        self.assertAlmostEqual(self.memo()[0]["ora"] - time.time(), 900, delta=4)

    def test_memo_personale_mai_a_terzi(self):
        import promemoria_wa

        self.attiva_avvisi()
        self.turno("Ricordami tra un minuto di chiamare il cliente")
        d = self.memo()[0]
        self.cfg["numero"] = "987654321"
        with (
            patch.object(promemoria_wa, "leggi", return_value=self.cfg),
            patch.object(wa, "invia", side_effect=AssertionError),
        ):
            promemoria_wa.notifica(self.db, d["ora"] + 1, Mock())
        self.assertNotIn("accettato", self.memo()[0]["esito"])

    def test_memo_personale_scatta_una_volta(self):
        import promemoria_wa

        self.attiva_avvisi()
        self.turno("Ricordami tra un minuto di verificare la prova")
        self.turno("Ricordami tra un minuto di verificare la prova")
        (d,) = self.memo()
        with (
            patch.object(promemoria_wa, "leggi", return_value=self.cfg),
            patch.object(wa, "invia", return_value="accettato testo") as invia,
        ):
            promemoria_wa.notifica(self.db, d["ora"] - 1, Mock())
            invia.assert_not_called()
            for _ in range(2):
                promemoria_wa.notifica(self.db, d["ora"] + 1, Mock())
            invia.assert_called_once()
            self.assertIn("verificare la prova", invia.call_args.args[0])
            self.assertEqual(invia.call_args.args[2]["numero"], "123456789")
        self.assertEqual(self.memo()[0]["esito"], "accettato testo")

    def test_numero_eta_scelta_non_e_conferma(self):
        self.turno(RICERCA)

        def trascrivi(m, cfg):
            m["_fascia_audio"] = (6, 8)
            return "Otto anni"

        with patch.object(ingresso, "trascrivi", side_effect=trascrivi):
            self.turno("audio")
        self.assertIn("6–8", self.turno("Sì"))
        self.web.assert_not_called()
        self.assertIn("8 anni", self.turno("La prima"))
        self.assertNotIn("6–8", self.stato()[-1][2].get("attesa") or "")
        self.assertEqual(self.stato()[-1][2]["fascia"], [8, 8])

    def test_memo_personale_orario_non_valido(self):
        self.attiva_avvisi()
        for t in (
            "Ricordami domani alle 14:99 di fare una pausa",
            "Ricordami domani alle 15 o alle 16 di fare una pausa",
            "Ricordami tra zero minuti di controllare il numero",
            "Ricordami tra un minuto e trenta secondi di fare una prova",
        ):
            self.assertNotIn("registrato", self.turno(t), t)
        self.assertFalse(any(tema.get("memo_id") for _, _, tema in self.stato()))

    def test_memo_personale_chiusura_e_dati_sensibili(self):
        import promemoria_wa

        self.attiva_avvisi()
        self.assertIn("Mac", self.turno("Ricordami tra un minuto la password riservata"))
        self.assertIn("finestra gratuita", self.turno("Ricordami tra 48 ore di verificare le note"))
        (d,) = self.memo()
        locale = Mock()
        with (
            patch.object(promemoria_wa, "leggi", return_value=self.cfg),
            patch.object(wa.time, "time", return_value=d["ora"] + 1),
        ):
            self.api.reset_mock()
            promemoria_wa.notifica(self.db, d["ora"] + 1, locale)
            locale.assert_called_once()
            self.api.assert_not_called()
            self.assertEqual(self.memo()[0]["esito"], "attesa")

    def test_memo_personale_citazione_e_profilo_isolati(self):
        self.attiva_avvisi()
        self.turno("Ricordami fra due minuti di controllare il catalogo")
        self.cfg["numero"] = "987654321"
        self.assertNotIn("catalogo", self.turno("Mostrami i promemoria"))
        self.assertIn("citat", self.turno("Annulla il promemoria", cita="jarvis-1"))
        self.assertEqual(self.memo()[0]["esito"], "attivo")

    def test_memo_personale_orario_parlato(self):
        self.attiva_avvisi()
        r = self.turno("Ricordami domani alle dieci e un quarto di controllare il calendario")
        self.assertIn("10:15", r)
        self.assertIn("calendario", r)
        self.assertIn("11:30", self.turno("Anzi facciamo alle undici e mezza"))
        self.assertEqual(len(self.memo()), 1)

    def test_numero_documento_ogg_e_pdf_del_solo_titolare(self):
        def riconosci(mime, mittente, media="9876543"):
            m = {
                "id": "prova",
                "timestamp": int(time.time()),
                "from": mittente,
                "type": "document",
                "document": {"id": media, "mime_type": mime},
            }
            v = {"metadata": {"phone_number_id": self.cfg["mittente"]}, "messages": [m]}
            p = {
                "object": "whatsapp_business_account",
                "entry": [{"id": "1234", "changes": [{"field": "messages", "value": v}]}],
            }
            return list(ingresso.eventi(p, self.cfg, {"waba": "1234"}))

        n = self.cfg["numero"]
        self.assertEqual(riconosci("audio/ogg; codecs=opus", n)[0]["audio"], {"id": "9876543"})
        self.assertFalse(riconosci("audio/ogg", "87654321"))
        self.assertEqual(riconosci("application/pdf", n)[0]["type"], "document")
        self.assertFalse(riconosci("audio/ogg", n, "non numerico"))

    def test_memo_personale_frazioni(self):
        self.attiva_avvisi()
        for i, t in enumerate(
            (
                "un quarto d’ora",
                "mezz'ora",
                "tre quarti d'ora",
                "un'ora",
                "un'ora e un quarto",
                "un'ora e mezza",
                "un'ora e tre quarti",
            )
        ):
            r = self.turno(f"Ricordami tra {t} di rileggere il testo")
            self.assertIn("registrato", r)
            self.assertAlmostEqual(self.memo()[-1]["ora"] - time.time(), 900 * (i + 1), delta=4)
        self.assertIn("?", self.turno("Ricordami tra un'ora e qualcosa di fare una pausa"))
        self.assertEqual(len(self.memo()), 7)

    def test_memo_personale_ore_e_minuti(self):
        self.attiva_avvisi()
        self.assertIn(
            "registrato", self.turno("Ricordami tra due ore e ventitré minuti di rileggere la bozza")
        )
        self.assertAlmostEqual(self.memo()[0]["ora"] - time.time(), 143 * 60, delta=4)
        self.assertIn("aggiornato", self.turno("Anzi fra un'ora e dieci"))
        self.assertAlmostEqual(self.memo()[0]["ora"] - time.time(), 70 * 60, delta=4)
        self.assertIn("?", self.turno("Ricordami fra un'ora e ottanta minuti di fare una pausa"))
        self.assertEqual(len(self.memo()), 1)

    def test_memo_personale_verbi_e_limiti(self):
        self.attiva_avvisi()
        self.assertIn(
            "registrato", self.turno("Crea un promemoria domani alle 16 di inviare la mail al cliente")
        )
        self.assertEqual(self.memo()[0]["titolo"], "inviare la mail al cliente")
        self.assertIn("aggiornato", self.turno("Sposta il promemoria alle 17"))
        self.assertIn("scrivania", self.turno("Sposta la cartella documenti"))
        self.assertIn("scrivania", self.turno("Invia la mail al cliente"))
        self.assertIn("annullato", self.turno("Disattiva il promemoria"))
        self.assertEqual(len(self.memo()), 1)
        self.web.assert_not_called()

    def test_memo_personale_solo_chat_attiva(self):
        self.assertIn("scrivania", self.turno("Crea un promemoria domani alle 16 di rileggere il testo"))
        self.assertIn("scrivania", self.turno("Sposta il promemoria alle 17"))
        self.assertIn("scrivania", self.turno("Disattiva il promemoria"))
        with connessione(self.db, ()) as c:
            self.assertFalse(
                c.execute("select 1 from sqlite_master where name='promemoria_wa'").fetchone()
            )

    def test_memo_personale_ricevuta_rapida_da_audio(self):
        self.attiva_avvisi()
        for i, frase in enumerate(("Ricordami tra un minuto di controllare il numero 23.", "Come stai?")):
            m = {
                "id": "voce-" + str(i),
                "from": self.cfg["numero"],
                "type": "audio",
                "timestamp": int(time.time()),
                "audio": {"id": "2345678"},
            }
            ingresso.accoda(self.db, [m, m])
            with (
                patch.object(ingresso, "trascrivi", return_value=frase),
                patch.object(wa, "invia", return_value="accettato testo") as invia,
            ):
                self.assertTrue(ingresso.elabora(self.db, self.env, server.risposta_whatsapp, {}))
                invia.assert_called_once()
                self.assertEqual(invia.call_args.kwargs["vocale"], bool(i))
                if not i:
                    self.assertIn("numero 23", invia.call_args.args[0])
            self.assertEqual(len(self.memo()), 1)
        with connessione(self.db, ()) as c:
            righe = c.execute(
                "SELECT totale_ms,ingresso_ms,elaborazione_ms,risposta_ms FROM tempi_vocali_wa"
            ).fetchall()
            self.assertEqual(len(righe), 2)
            for r in righe:
                self.assertLessEqual(abs(r[0] - sum(r[1:])), 2)

    def test_dettatura_preventivo_dialogo(self):
        self.archivio_clienti()
        r = self.turno("Ciao Jarvis, mi serve che tu mi faccia un preventivo per un cliente.")
        self.assertIn("cliente", r)
        self.assertNotIn("riservat", r)
        self.assertEqual(self.stato()[-1][2]["attesa"], "cliente")
        r = self.turno(
            "Mi serve che tu crei un nuovo preventivo per rosabienchi e per quanto riguarda il posizionamento organico.",
            cita="jarvis-1",
        )
        self.assertIn("Rosa Bianchi", r)
        self.assertIn("posizionamento organico", r)
        self.assertIn("?", r)
        self.assertNotIn("Importo ·", r)
        self.assertEqual(self.stato()[-1][1], 1)
        r = self.turno("Sì, esatto.")
        for t in ("Rosa Bianchi", "posizionamento organico", "importo"):
            self.assertIn(t, r)
        r = self.turno("Trecento euro al mese per sei mesi")
        for t in ("1.800", "Rosa Bianchi", "posizionamento organico"):
            self.assertIn(t, r)
        self.web.assert_not_called()

    def test_dettatura_preventivo_citazione_persa(self):
        self.archivio_clienti()
        self.turno("Prepara un preventivo per Bottega per consulenza a 750 euro")
        r = self.turno(
            "Mi serve che tu crei un nuovo preventivo per rosabienchi e per quanto riguarda il posizionamento organico.",
            cita="inesistente",
        )
        self.assertIn("Rosa Bianchi", r)
        self.assertNotIn("Bottega", r)
        self.assertNotIn("750", r)
        self.assertIsNone(self.stato()[-1][1])
        self.assertIn("posizionamento organico", self.turno("Sì"))
        self.assertIn("citat", self.turno("Sì", cita="inesistente"))
        self.assertIn("citat", self.turno("Prepara un preventivo per lei", cita="inesistente"))
        self.web.assert_not_called()

    def test_dettatura_preventivo_nome_e_servizio(self):
        self.archivio_clienti()
        self.turno("Mi occorre un preventivo per un cliente")
        r = self.turno("Per Rosa Bianchi, per quanto riguarda il posizionamento organico")
        self.assertIn("Servizio · posizionamento organico", r)
        self.assertIn("importo", r)
        r = self.turno("Vorrei che facessi un nuovo preventivo per Rosa Bianchi per la SEO locale")
        self.assertIn("Rosa Bianchi", r)
        self.assertIn("SEO locale", r)
        self.web.assert_not_called()

    def test_dettatura_preventivo_omonimi(self):
        self.archivio_clienti()
        (Path(self.db).parent / "vault/projects/clienti/Rosa Bionchi").mkdir()
        r = self.turno("Mi serve che tu crei un preventivo per rosabienchi per consulenza")
        self.assertNotIn("Rosa", r)
        self.assertIn("cliente", r)
        self.assertNotIn("Importo ·", self.turno("Sì"))
        self.web.assert_not_called()

    def test_dettatura_preventivo_correggi_cliente(self):
        self.archivio_clienti()
        self.turno("Mi serve un preventivo per rosabienchi per posizionamento organico")
        r = self.turno("No, per Bottega")
        self.assertIn("Bottega", r)
        self.assertIn("posizionamento organico", r)
        self.assertNotIn("Rosa", r)
        self.assertNotIn("Importo ·", self.turno("Invialo al cliente"))
        self.web.assert_not_called()

    def test_dettatura_preventivo_breve_con_refuso(self):
        self.archivio_clienti()
        self.turno("Mi serve un preventivo")
        r = self.turno("Per rosabienchi e per quanto riguarda il posizionamento organico")
        self.assertIn("Rosa Bianchi", r)
        self.assertIn("posizionamento organico", r)
        self.assertIn("?", r)
        self.assertNotIn("Importo ·", r)
        self.assertIn("cliente", self.turno("No grazie"))
        self.assertIn("posizionamento organico", self.turno("Per Bottega"))
        self.web.assert_not_called()

    def test_dettatura_preventivo_citazione_non_esegue(self):
        self.archivio_clienti()
        for t in (
            "Mi serve che tu crei un nuovo preventivo per Rosa Bianchi e mandalo",
            "Mi serve che tu crei un nuovo preventivo per lei",
            "Il nuovo preventivo per Rosa Bianchi quanto costava?",
            "Modifica la bozza precedente",
        ):
            r = self.turno(t, cita="assente")
            self.assertNotIn("Importo ·", r)
            self.assertNotIn("bozza per Rosa", r)
        self.assertEqual(self.stato(), [])
        self.web.assert_not_called()

    def test_dettatura_preventivo_nome_senza_spazi(self):
        self.archivio_clienti()
        self.turno("Vorrei un nuovo preventivo")
        r = self.turno("RosaBianchi per la SEO locale")
        self.assertIn("Rosa Bianchi", r)
        self.assertIn("SEO locale", r)
        self.assertIn("importo", r)
        self.web.assert_not_called()


class Voce(TestCase):
    def setUp(self):
        self.enterContext(patch.object(wa.conferma_whatsapp, "chiedi", return_value=True))

    def test_secondo_ascolto_fascia(self):
        from eta_lettori import doppia_lettura

        altre = ["l'età sei otto anni", "le età sei otto anni", "letta sei otto anni"]
        self.assertEqual(doppia_lettura("L'età di otto anni.", altre), (6, 8))
        self.assertIsNone(doppia_lettura("L'età di otto anni.", [altre[0], "sette otto anni"]))
        self.assertIsNone(doppia_lettura("Alle otto", altre))
        self.assertIsNone(doppia_lettura("Otto euro", altre))
        self.assertIsNone(doppia_lettura("L'età di nove anni.", altre))

    def test_mai_audio_mutilato(self):
        testo = (
            "Signore, per Instagram ho preparato un Reel. Aveva scelto contenuti statici. Vuole il Reel?"
        )
        cfg = {
            "numero": "123456789",
            "mittente": "11223344",
            "abilitato": True,
            "chiave": "prova",
            "ultimo_ingresso": time.time(),
        }
        with (
            patch.object(wa.voce_locale, "pcm_locale", return_value=b"1234") as pcm,
            patch.object(wa, "_carica", return_value="prova") as media,
            patch.object(wa, "_api", return_value={"messages": [{"id": "finto"}]}) as api,
        ):
            self.assertEqual(wa.invia(testo, False, cfg, vocale=True), "accettato testo")
            self.assertEqual(json.loads(api.call_args.args[2])["text"]["body"], testo)
            pcm.assert_not_called()
            media.assert_not_called()
            api.assert_called_once()
