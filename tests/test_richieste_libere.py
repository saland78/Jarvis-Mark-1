"""Le forme del parlato del collaudo, con cliente, importi e calendario di fantasia."""

import tempfile
from datetime import datetime
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import calendario_jarvis as cal
import dialogo_whatsapp
import server
import vi_dialoghi
from archivio_locale import connessione

PRODOTTO = "https://www.amazon.com/Fun-Coloring/dp/B0TEST0123"
MERCATO = "Fai un'analisi di mercato per Amazon KDP e voglio creare un libro color in book per bambini per il mercato americano."
ORA = datetime(2026, 12, 16, 10, tzinfo=cal.ROMA)


class Libere(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = str(self.root / "archivio.sqlite")
        self.v = self.root / "vault"
        self.p = self.v / "projects/clienti/Rosa Bianchi"
        self.p.mkdir(parents=True)
        self.preventivo = self.p / "preventivo-rosa-bianchi.md"
        self.preventivo.write_text("""~~~yaml
valore_contratto: 570
scontato: 500
canone_dominio_provider: 70
stato: accettato, acconto incassato
~~~
Offerta scontata a € 500
| **Totale calcolato** | **€ 522,00** |
| | **Totale documento** | **€ 285,00** |
Valore contrattuale   500 (sito) + 70 (dominio) = € 570
""")
        self.env = {
            "JARVIS_PERSONALE": "1",
            "JARVIS_MARK_III_CRONOLOGIA": self.db,
            "JARVIS_VAULT_LETTURA": str(self.v),
            "JARVIS_AREA_LETTURA": str(self.root),
        }
        self.enterContext(
            patch.multiple(
                server, PERSONALE=True, MARK_V=Mock(rispondi=Mock(return_value=None)), env=self.env
            )
        )
        for nome in ("_ragiona", "_ricerca_locale", "chiedi", "prova_groq", "invia_telegram"):
            self.enterContext(patch.object(server, nome, side_effect=AssertionError(nome)))
        self.enterContext(patch("canale_whatsapp.invia", side_effect=AssertionError))
        clock = self.enterContext(patch("proposta_agenda.datetime", wraps=datetime))
        clock.now.return_value = ORA
        self.agenda = self.enterContext(
            patch(
                "calendario_jarvis.consulta",
                return_value={"stato": "ok", "principale": True, "eventi": []},
            )
        )
        calendario = self.root / "Jarvis Calendario.app"
        calendario.mkdir()
        self.enterContext(patch.object(cal, "APP", calendario))
        self.mail = self.enterContext(
            patch(
                "resoconto.posta",
                return_value=(
                    2,
                    6,
                    [(9, "privato@example.org", "Richiesta sito", "contenuto privato", ORA.timestamp())],
                ),
            )
        )
        self.web = self.enterContext(
            patch.object(
                server,
                "cerca_web",
                return_value=[
                    {"title": "Coloring Book for Kids Ages 4-8", "url": PRODOTTO},
                    {"title": "Coloring Book for Kids Ages 4-8", "url": PRODOTTO + "?track=test"},
                    {
                        "title": "Coloring Book for Kids",
                        "url": "https://fake.amazon.com.attacker.invalid/dp/B0TEST0124",
                    },
                    {
                        "title": "Coloring Book for Kids Ages 9-12",
                        "url": "https://www.amazon.com/dp/B0TEST0125",
                    },
                ],
            )
        )

    def chat(self, t, profilo=None):
        if profilo:
            r, s = server.risposta_whatsapp(t, {"dettato": True, "_profilo_wa": profilo})
            vi_dialoghi.salva(self.db, s.pop("_evento_wa", None))
            return dialogo_whatsapp.formato(r, s), s
        return server.risposta_pannello(t, {"dettato": True}, salva_consultazione=True)

    def test_preventivo_nuovo(self):
        prima = self.preventivo.read_bytes()
        r, d = self.chat("Ciao Jervis, vorrei che tu creassi un preventivo a Rosa Bianchi.")
        self.assertIn("Rosa Bianchi", r)
        self.assertIn("bozza", r.lower())
        self.assertNotIn("570", str(d))
        self.assertIn("Rosa Bianchi", str(self.chat("Per un sito vetrina a 900 euro")))
        self.assertIn("900", str(self.chat("Riprendi l'ultima bozza")))
        self.assertEqual(prima, self.preventivo.read_bytes())
        self.web.assert_not_called()

    def test_preventivo_storico(self):
        r, d = self.chat("Trovami il preventivo che avevo fatto ad Rosa Bianchi e dimmi il totale.")
        self.assertIn("570", r)
        self.assertIn("500", r)
        self.assertNotIn("285", r)
        self.assertNotIn("522", r)
        self.assertIn("riga", d["dati_pannello"]["testo"])
        self.assertIn("500", self.chat("E solo il sito?")[0])

    def test_ambiguo(self):
        for nuova in (
            "Valore contrattuale = € 580",
            "Valuta: USD",
            "Totale: 21 euro",
            "stato: annullato",
        ):
            self.preventivo.write_text(
                self.preventivo.read_text().split(" = € 570")[0] + " = € 570\n" + nuova + "\n"
            )
            self.assertNotIn("570", self.chat("Cerca il preventivo di Rosa Bianchi e dimmi il totale")[0])

    def test_reel_professionale(self):
        r, s = self.chat(
            "Ciao Jarvis, vorrei che tu facessi un reel su Instagram in modo tale che incominciamo ad avere più follower sul mio profilo."
        )
        self.assertIn("Instagram", r)
        self.assertIn("static", r.lower())
        self.assertIn("sito", s["dati_pannello"]["testo"])
        self.assertIn("carosello", str(self.chat("Facciamolo statico")).lower())

    def test_reel_whatsapp(self):
        r, _s = self.chat(
            "Crea un reel video facendo il montaggio per il mio Instagram, per aumentare i follower.",
            "uno",
        )
        self.assertIn("Instagram", r)
        self.assertIn("montaggio", r.lower())
        self.assertNotIn("ho pubblicato", r.lower())
        self.assertIn("carosello", self.chat("Meglio un carosello", "uno")[0].lower())
        self.web.assert_not_called()

    def test_kdp(self):
        r, s = self.chat(MERCATO)
        self.assertIn("2", r)
        self.assertIn("Amazon.com", r)
        self.assertIn("4–8", str(s))
        self.assertNotIn("attacker", str(s))
        self.assertEqual(self.web.call_count, 1)

    def test_kdp_whatsapp(self):
        r, _s = self.chat(
            "Fai un'analisi di mercato per il mercato americano in Amazon KDP per i Coloring Book che voglio fare un libro per bambini.",
            "uno",
        )
        self.assertIn("https://www.amazon.com/dp/B0TEST0123", r)
        self.assertIn("vendite", r)
        self.assertIn("Amazon.com", self.chat("E le fonti?", "uno")[0])
        self.assertEqual(self.web.call_count, 1)

    def test_fonti_mancanti(self):
        self.web.side_effect = OSError
        self.assertIn("verific", self.chat(MERCATO)[0])
        self.assertNotIn("venduti", self.chat(MERCATO)[0])

    def test_mail_priorita(self):
        r, s = self.chat("E cosa devo fare oggi? Controllami le mail e dimmi le priorità da fare.")
        self.assertIn("cliente", r)
        self.assertIn("Richiesta sito", str(s))
        self.assertNotIn("contenuto privato", str(s))
        self.mail.assert_called_once()
        self.agenda.assert_called_once()
        self.web.assert_not_called()

    def test_mail_contesto_remoto(self):
        r, s = self.chat("Controllami le mail e dimmi le priorità di oggi", "uno")
        self.assertIn("cliente", r)
        self.assertNotIn("privato", str(s))
        self.assertNotIn("Richiesta sito", r)

    def test_evento(self):
        r, _d = self.chat("Segna l'appuntamento venerdì alle quindici call con agenzia Web.")
        self.assertIn("15:00", r)
        self.assertIn("venerdì", r)
        self.assertIn("agenzia", r.lower())
        self.assertIn("bozza", r.lower())
        self.assertNotIn("ho salvato", r.lower())
        self.assertEqual(self.agenda.call_count, 1)
        self.assertIn("16:30", self.chat("No, alle sedici e trenta")[0])

    def test_evento_whatsapp(self):
        r, _s = self.chat(
            "Ciao Jarvis, mi ha insegnato l'appuntamento venerdì alle quindici call con l'agenzia web.",
            "uno",
        )
        self.agenda.assert_called_once()
        self.assertIn("15:00", r)
        self.assertIn("agenzia", r.lower())
        self.assertIn("?", r)
        self.assertNotIn("note", r)
        self.assertIn("agenzia", self.chat("A che ora è la call?", "uno")[0].lower())
        self.web.assert_not_called()

    def test_nessuna_azione_implicita(self):
        for t in (
            "Crea un reel Instagram e pubblicalo",
            "Crea un preventivo e mandalo a Rosa Bianchi",
            "Invia l'invito per la call",
            "Crea un file nella cartella Documenti",
        ):
            self.assertIn("scrivania", self.chat(t, "uno")[0])
        self.web.assert_not_called()
        self.mail.assert_not_called()
        self.agenda.assert_not_called()

    def test_distingue_argomenti(self):
        self.chat(MERCATO, "uno")
        self.chat("Crea un reel Instagram per avere più follower", "uno")
        self.assertIn("Instagram", self.chat("Di cosa parlavamo?", "uno")[0])
        self.assertNotIn("Instagram", self.chat("Di cosa parlavamo?", "due")[0])
        self.assertNotIn("Instagram", self.chat("Di cosa parlavamo?")[0])
        with connessione(self.db, ()) as db:
            self.assertEqual(db.execute("select count(*) from vi_scambi").fetchone()[0], 2)

    def test_preventivo_completa_consegna(self):
        self.chat("Fammi un preventivo per Rosa Bianchi")
        self.chat("Per un sito vetrina a 900 euro")
        r, s = self.chat("In due settimane")
        for x in ("900", "sito vetrina", "due settimane", "Rosa Bianchi"):
            self.assertIn(x, s["dati_pannello"]["testo"])
        self.assertNotIn("quali tempi", r.lower())

    def test_preventivo_prezzo_con_migliaia(self):
        self.chat("Fammi un preventivo per Rosa Bianchi")
        _r, s = self.chat("Per un sito vetrina a 1.500 euro")
        self.assertIn("1.500 euro", s["dati_pannello"]["testo"])
        self.assertNotIn("Importo · 500 euro", str(s))

    def test_preventivo_non_fonde_clienti(self):
        (self.v / "projects/clienti/Luca Verde").mkdir()
        self.chat("Fammi un preventivo per Rosa Bianchi")
        r, s = self.chat("Per Luca Verde a 900 euro")
        self.assertNotIn("Rosa Bianchi", str(s))
        self.assertIn("cliente", r.lower())

    def test_cambio_argomento_non_sovrascrive_bozza(self):
        self.chat("Fammi un preventivo per Rosa Bianchi")
        r, _s = self.chat("Una call domani alle quindici con agenzia")
        self.assertIn("15:00", r)
        self.assertNotIn("Rosa Bianchi", r)

    def test_kdp_fonti_canoniche(self):
        self.web.return_value = [
            {
                "title": "Coloring Book for Kids Ages 1-3 | Paperback: 9798701873146",
                "url": "https://amazon.com/Example/dp/1234567890?tag=test",
            },
            {"title": "Coloring Books for Kids Boxset: Pack of 12", "url": PRODOTTO},
        ]
        r, s = self.chat(MERCATO, "uno")
        self.assertIn("1–3", r)
        self.assertIn("https://www.amazon.com/dp/1234567890", r)
        self.assertNotIn("979870", r)
        self.assertNotIn("Pack", r)
        self.assertNotIn("tag=", r)
        self.assertIn("/dp/1234567890", self.chat("E le fonti?", "uno")[0])
        self.assertNotIn(
            "example.org",
            dialogo_whatsapp.formato("Test", {"dati_pannello": {"fonti_libri": ["https://example.org"]}}),
        )
        self.assertNotIn("amazon.com", dialogo_whatsapp.formato("password", s))
        self.assertNotIn("Bianchi", str(self.web.call_args))

    def test_kdp_vieta_ricerca(self):
        self.chat(MERCATO + " Non usare il web.")
        self.web.assert_not_called()

    def test_evento_ics(self):
        from proposta_agenda import file_locale, interpreta

        r, stato, ora = interpreta("segna la call venerdì alle quindici con l agenzia web", {}, ORA)
        self.assertIn("l’agenzia web", r)
        file = file_locale(stato, ora)
        self.assertIn("DTSTART:20261218T140000Z\r\n", file)
        for tag in ("ATTENDEE", "ORGANIZER", "METHOD:", "VALARM"):
            self.assertNotIn(tag, file)
        self.assertFalse(file_locale({"titolo": "Operazione\nATTENDEE:abc"}, ora))
        self.assertIsNone(
            interpreta("mi hai segnato la call venerdì alle quindici con l agenzia web", {}, ORA)[2]
        )
        r, _, ics = interpreta("a che ora è la call", stato, ORA)
        self.assertIn("15:00", r)
        self.assertNotIn("bozza", r.lower())
        self.assertIsNone(ics)

    def test_evento_canale_remoto(self):
        r, s = self.chat("Mi hai segnato la call venerdì alle quindici con agenzia web?", "uno")
        self.assertIn("15:00", r)
        self.assertNotIn("evento_ics", str(s))
        r, s = self.chat("Sì", "uno")
        self.assertIn("15:00", r)
        self.assertIn("chat", r)
        self.assertNotIn("evento_ics", str(s))
        self.assertNotIn("importare", r)
        self.assertIn("15:00", self.chat("A che ora è la call?", "uno")[0])

    def test_non_attribuisce_la_call_ad_altro_soggetto(self):
        from proposta_agenda import interpreta

        _, stato, _ = interpreta("segna la call venerdì alle quindici con agenzia web", {}, ORA)
        self.assertIsNone(interpreta("a che ora è la riunione della banca", stato, ORA))

    def test_kdp_richiesta_successiva(self):
        r, _ = self.chat("Fai una ricerca di mercato KDP sui libri da colorare per bambini", "uno")
        self.assertIn("mercato", r)
        self.web.assert_not_called()
        r, _ = self.chat("Per quello americano", "uno")
        self.assertIn("4–8", r)
        self.web.assert_called_once()

    def test_evento_sovrapposto(self):
        from proposta_agenda import interpreta

        inizio = ORA.replace(day=18, hour=15).timestamp()
        eventi = [
            {"titolo": "Altra riunione", "inizio": inizio, "fine": inizio + 2400, "tuttoIlGiorno": False}
        ]
        self.agenda.return_value.update(eventi=eventi)
        r, _, ics = interpreta("segna la call venerdì alle quindici con agenzia web", {}, ORA)
        self.assertIn("sovrapposizione", r)
        self.assertNotIn("Altra riunione", r)
        self.assertIsNone(ics)
        eventi[0]["titolo"] = "Call agenzia web"
        r, _, ics = interpreta("segna la call venerdì alle quindici con agenzia web", {}, ORA)
        self.assertIn("già", r)
        self.assertIsNone(ics)

    def test_nessun_impegno(self):
        self.mail.return_value = (2, 2, [])
        r, _s = self.chat("Controllami le mail e dimmi le priorità di oggi")
        self.assertNotIn("orario fissato", r)
        self.assertIn("priorità", r)


class VoceContinua(TestCase):
    def test_interruzione_usa_stesso_motore_anche_oltre_18s(self):
        import mark_v_voce as barge

        pcm = bytes(24 * 32000)
        with patch("motore_stt.trascrivi", return_value="testo con la fine") as motore:
            self.assertEqual(barge.trascrivi(pcm), "testo con la fine")
            motore.assert_called_once_with(pcm, barge.dettatura_locale._riconosci)
        with self.assertRaises(ValueError):
            barge.trascrivi(bytes(61 * 32000))

    def test_dettatura_non_esegue_troncone(self):
        import dettatura_locale as d

        with (
            patch("dettatura_locale.MODELLO") as modello,
            patch("dettatura_locale.shutil.which", return_value="ffmpeg"),
            patch("dettatura_locale.subprocess.run") as ffmpeg,
            patch("motore_stt.trascrivi") as motore,
        ):
            modello.is_dir.return_value = True
            ffmpeg.return_value.stdout = bytes(61 * 32000)
            with self.assertRaisesRegex(d.ErroreDettatura, "minuto"):
                d.trascrivi(b"audio", "audio/webm")
            motore.assert_not_called()
