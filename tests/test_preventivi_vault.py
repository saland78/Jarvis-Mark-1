"""Solo dati inventati. La voce è rappresentata dal testo registrato dallo STT."""

import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fonti_vault
import server

DETTATURA = (
    "Tutto bene, vorrei che tu facessi un preventivo per un'azienda che fa automazioni "
    "dal nome Autom, vorrei che tu facessi questo preventivo per il posizionamento organico quindi SEO."
)
GUIDA = "Voglio che tu faccia riferimento esclusivamente al file cloud.md e al volta, al mio second brain, per informarti e aggiornarti."
FONTI = (
    "projects/clienti/autom/00-anagrafica/cliente-autom.md",
    "projects/clienti/autom/02-preventivi-e-accordi/preventivo-autom.md",
    "docs/struttura-preventivo.md",
    "docs/formato-preventivo-ufficiale.md",
    "data/dati-listino-2026.md",
)


class Preventivi(unittest.TestCase):
    def scrivi(self, nome, testo):
        p = self.root / nome
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(testo)

    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = base / "Archivio"
        self.db = str(base / "test.db")
        self.env = dict(
            JARVIS_VAULT_LETTURA=str(self.root),
            JARVIS_PERSONALE="1",
            JARVIS_BANCA_PRIORITARIA="1",
            JARVIS_MARK_III_CRONOLOGIA=self.db,
        )
        self.enterContext(patch.multiple(server, env=self.env, PERSONALE=True, MARK_V=True))
        self.uscite = []
        for m, n in [
            (socket.socket, "connect"),
            (server, "cerca_web"),
            (server, "_ragiona"),
            (server, "invia_telegram"),
            (server.canale_whatsapp, "invia"),
            (server.fornitori, "richiesta"),
        ]:
            self.uscite.append(self.enterContext(patch.object(m, n, side_effect=AssertionError(n))))
        self.scrivi("CLAUDE.md", "| Fascicolo | projects/clienti/ |")
        for p, t in zip(
            FONTI,
            [
                "# Azienda simulata\nSettore: impianti dimostrativi\n",
                "## Servizio\nSEO tecnica del catalogo, 321 euro.",
                "## Le sezioni, in ordine\n| 01 | Punto di partenza | Diagnosi |\n| 02 | Attività | Costi |",
                "Ogni preventivo è un moodboard.\n- **Validità 19 giorni**, non 30.",
                "| [[prodotto-seo-marketing]] | € 555 / mese | € 777 / mese | 0 |",
            ],
        ):
            self.scrivi(p, t)

    def turno(self, q, wa=False):
        if not wa:
            return server.risposta_pannello(q, {"locale": True, "dettato": True})
        r, e = server.risposta_whatsapp(q, {"dettato": True, "_profilo_wa": "prova"})
        server.vi_dialoghi.salva(self.db, e.pop("_evento_wa", None))
        return r, e

    def verifica(self, q, wa=False):
        prima = (self.root / FONTI[1]).read_bytes()
        letture = []
        leggi = fonti_vault._righe

        def registra(root, p):
            if str(p) in FONTI and str(p) not in letture:
                letture.append(str(p))
            return leggi(root, p)

        with patch.object(fonti_vault, "_righe", side_effect=registra):
            r, e = self.turno(q, wa)
        self.assertIn("bozza", r.lower(), r)
        self.assertNotIn("?", r)
        self.assertEqual(letture, list(FONTI))
        self.assertEqual(e["fonti_preventivo"], list(FONTI))
        t = e["dati_pannello"]["testo"]
        for parte in (
            "Autom",
            "SEO",
            "aggiornamento",
            "555",
            "19 giorni",
            "Punto di partenza",
            "catalogo",
        ):
            self.assertIn(parte, t)
        self.assertNotIn("321", t)
        self.assertEqual(prima, (self.root / FONTI[1]).read_bytes())
        for mock in self.uscite:
            mock.assert_not_called()

    def test_frase_dettata(self):
        self.verifica(DETTATURA)

    def test_breve(self):
        self.verifica("preventivo SEO per AUTOM")

    def test_due_turni_mac(self):
        r, e = self.turno("preventivo SEO")
        self.assertIn("cliente", r.lower())
        self.assertNotIn("autom", str((r, e)).lower())
        self.verifica("Te l'ho detto, si chiama Autom.")

    def test_due_turni_whatsapp(self):
        r, e = self.turno("preventivo SEO", True)
        self.assertIn("cliente", r.lower())
        self.verifica("si chiama Autom", True)

    def test_sconosciuto_o_ambiguo(self):
        self.scrivi("projects/prospect/altro/lead-altro.md", "Test")
        for q in [
            "preventivo per Pippo",
            "preventivo SEO per automazioni",
            "preventivo SEO per Autom e Altro",
        ]:
            with self.subTest(q=q):
                r, e = self.turno(q)
                self.assertIn("cliente", r.lower())
                self.assertNotIn("fonti_preventivo", e)
                self.assertNotIn("preventivo-autom.md", str(e))

    def test_prospect(self):
        self.scrivi("projects/prospect/sole-blu/lead-sole-blu.md", "# Fittizio")
        r, e = self.turno("preventivo SEO per Sole Blu")
        self.assertIn("bozza", r.lower())
        self.assertEqual(e["fonti_preventivo"][0], "projects/prospect/sole-blu/lead-sole-blu.md")

    def test_prezzo_assente(self):
        self.scrivi(FONTI[-1], "Studio grafico 500 euro")
        r, e = self.turno(DETTATURA)
        self.assertIn("listino", r.lower())
        self.assertNotIn("500", str(e))

    def test_guida(self):
        r, e = self.turno(GUIDA)
        self.assertIn("CLAUDE.md", r)
        self.assertNotIn("Non trovo quel nome", r)
        for mock in self.uscite:
            mock.assert_not_called()

    def test_apri_guida(self):
        r, e = self.turno("Apri cloud.md")
        self.assertIn("CLAUDE.md", r)
        self.assertIn("Fascicolo", e["dati_pannello"]["testo"])
        self.assertIsNone(
            server.azienda.rispondi(
                self.env, "Ci vediamo alla prossima volta", {}, server.cerca_web, None
            )
        )

    def test_seguire_cliente_senza_inventare_un_nome(self):
        self.turno("preventivo SEO")
        r, e = self.turno("si chiama Auton")
        self.assertIn("cliente", r.lower())
        self.assertNotIn("fonti_preventivo", e)
        for mock in self.uscite:
            mock.assert_not_called()

    def test_sito_chiuso_richiesta_solo_seo(self):
        self.scrivi(FONTI[1], "---\nstatus: chiuso\n---\n# Preventivo sito web\n"
                    "Grafica su misura · layout · struttura sezioni · configurazione funzioni · SEO base\n"
                    "SEO inclusa nel pacchetto.")
        self.scrivi(FONTI[-1], "| Sito web con SEO | € 987 |\n| SEO | € 555 |")
        self.turno("Preventivo SEO", True)
        risposta, e = self.turno("Si chiama Autom.", True)
        for t in (risposta, e["dati_pannello"]["testo"]):
            self.assertIn("SEO", t)
            self.assertNotRegex(t.lower(), r"\bgrafica\b|layout|configurazione|pacchetto|ho ripreso|aggiornamento|987")
        self.assertIn("555", e["dati_pannello"]["testo"])
        self.assertIn("ricerche", e["dati_pannello"]["testo"])
        for mock in self.uscite:
            mock.assert_not_called()

    def test_servizi_sulla_stessa_riga(self):
        self.scrivi(FONTI[1], "SEO base e sviluppo layout del sito web")
        r, e = self.turno(DETTATURA)
        self.assertNotIn("layout", str(e))
        self.assertNotIn("Ho ripreso", r)

    def test_registra_si_chiama(self):
        import sqlite3
        for wa in (True, False):
            with self.subTest(wa=wa):
                self.turno("Preventivo SEO", wa)
                self.turno("Si chiama Autom.", wa)
                with sqlite3.connect(self.db) as c:
                    ultima = c.execute("SELECT domanda, bozza, precedente, id FROM vi_scambi ORDER BY id DESC LIMIT 1").fetchone()
                self.assertIn("autom", ultima[0].lower())
                self.assertIn("Servizio · SEO", ultima[1])
                self.assertEqual(ultima[2], ultima[3] - 1)
                r, e = self.turno("Riprendi l'ultima bozza", wa)
                self.assertIn("Servizio · SEO", str(e))
                self.assertIn("Autom", str(e))

    def test_consenso_non_registra_bozza(self):
        for frase in ("sì confermo", "si chiama Autom e invia", "si chiama Autom e paga"):
            evento = server.vi_dialoghi.evento("prova", frase, "ok", {}, {
                "canale": "whatsapp", "_seguito_lavoro": True, "_bozza": "bozza",
                "_tema_lavoro": {"tipo": "offerta"}, "dialogo": {"attesa": "cliente", "origine_vault": True}})
            self.assertNotIn("bozza", evento or {})

    def test_precedente_chiuso(self):
        self.scrivi(
            FONTI[1], "---\nstatus: chiuso\n---\n# Preventivo sito web\nServizio: sito base, 321 euro."
        )
        r, e = self.turno(DETTATURA)
        corpo = e["dati_pannello"]["testo"]
        self.assertIn("chiuso", corpo)
        self.assertNotIn("321", corpo)
        self.assertIn("555", corpo)
        self.assertIn("SEO", corpo)

    def test_omonimo_del_servizio(self):
        self.scrivi("projects/clienti/seo/00-anagrafica/cliente-seo.md", "# Caso fittizio")
        r, e = self.turno("preventivo SEO")
        self.assertNotIn("fonti_preventivo", e)
        self.assertIn("cliente", r.lower())

    def test_appunto_non_diventa_preventivo(self):
        self.turno("preventivo SEO")
        r, e = self.turno("Come stai?")
        self.assertIn("bene", r.lower())

    def test_numero_non_e_importo(self):
        for dettaglio in ("per il 2027", "per 3 pagine", "per 12 mesi"):
            with self.subTest(dettaglio=dettaglio):
                r, e = self.turno("preventivo SEO per Autom " + dettaglio)
                self.assertIn("bozza SEO", r)
                self.assertIn(dettaglio.split(" ", 1)[1], e["dati_pannello"]["testo"])
                self.assertIn("da definire", e["dati_pannello"]["testo"])

    def test_nome_prima_del_servizio(self):
        r, e = self.turno("preventivo per Autom")
        self.assertIn("quale servizio", r.lower())
        self.assertIn("rivedere", r.lower())
        self.assertNotIn("preventivo-autom.md", str(e))
        self.verifica("posizionamento organico quindi SEO")

    def test_nome_prima_della_lettura(self):
        self.turno("preventivo per Autom", True)
        r, e = self.turno("Rivedere quello esistente", True)
        self.assertIn("preventivo-autom.md", str((r, e)))
        self.assertNotIn("bozza", r.lower())

    def listino(self):
        self.scrivi(FONTI[-1], """| Prodotto | Prezzo di partenza | Fascia alta | Clienti |
|---|---|---|---|
| [[prodotto-siti-web]] | € 1.500 | € 6.000+ | 4 |
| [[prodotto-seo-marketing]] | € 600 / mese | € 2.500+ / mese | 0 |""")

    def ultima(self):
        import sqlite3
        with sqlite3.connect(self.db) as c:
            return c.execute("SELECT bozza FROM vi_scambi WHERE bozza<>'' ORDER BY id DESC LIMIT 1").fetchone()[0]

    def test_sigla_dettata_sui_due_canali(self):
        for wa in (False, True):
            with self.subTest(wa=wa):
                r, e = self.turno("Preventivo se io per Autom.", wa)
                self.assertIn("Servizio · SEO", e.get("dati_pannello", {}).get("testo", ""))
                self.assertIn("Servizio · SEO", self.ultima())
                for m in self.uscite:
                    m.assert_not_called()

    def pacchetti(self, locale="600", extra=""):
        self.scrivi(FONTI[-1], "| SEO | € 600 / mese | € 2.500 / mese (e-commerce) | 0 |")
        self.scrivi("docs/prodotto-seo-marketing.md", f"""## Pacchetti

| Pacchetto | Canone mensile | Per chi | Cosa include | Durata minima |
|---|---|---|---|---|
| Locale | da {locale} €/mese | Attività locali | Ricerca parole chiave · scheda Maps | da concordare |
| Crescita | da 890 €/mese | Imprese nazionali | Tutto il pacchetto Locale · piano editoriale | da concordare |
| E-commerce | da 2.500 €/mese | Negozi nazionali | Tutto il pacchetto Crescita · SEO tecnica · feed prodotti | da concordare |
{extra}
Fuori dal canone: il budget degli annunci Google Ads, che il cliente paga direttamente a Google. Lo sviluppo del sito è separato.
""")

    def test_attesa_voce_mac_cliente_e_seguito(self):
        import json
        import sqlite3
        self.pacchetti()
        for q in ("Preventivo SEO.", "Preventivo SEO"):
            r, e = self.turno(q)
            parlato = server.voce_scelta.filtra(e.get("voce") or r)
            self.assertEqual(parlato, "Signore, a quale cliente è destinato il preventivo "
                             "per il posizionamento sui motori di ricerca?")
            self.assertEqual(r, parlato)
            self.assertNotIn("Autom", r)
        with sqlite3.connect(self.db) as c:
            ident, tema, bozza = c.execute(
                "SELECT id, tema, bozza FROM vi_scambi ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(json.loads(tema)["attesa"], "cliente")
            self.assertEqual(json.loads(tema)["servizio"], "SEO")
            self.assertFalse(bozza)
        r, e = self.turno("Si chiama Autom.")
        self.assertIn("quale pacchetto", server.voce_scelta.filtra(e.get("voce") or r))
        self.turno("Il primo.")
        self.assertIn("Pacchetto · Locale", self.ultima())
        self.assertNotIn("2.500", self.ultima())
        with sqlite3.connect(self.db) as c:
            righe = c.execute("SELECT id, precedente FROM vi_scambi WHERE id>? ORDER BY id", (ident,)).fetchall()
            self.assertEqual([x[1] for x in righe], [ident, righe[0][0]])
        for m in self.uscite:
            m.assert_not_called()

    def test_attesa_voce_mac_altri_servizi(self):
        for q, atteso in (("Preventivo", "preventivo"), ("Preventivo sito web", "sito"),
                          ("Preventivo gestionale", "gestionale"),
                          ("Preventivo e-commerce", "commercio elettronico")):
            with self.subTest(q=q):
                r, e = self.turno(q)
                parlato = server.voce_scelta.filtra(e.get("voce") or r)
                self.assertIn("cliente", parlato)
                self.assertIn(atteso, parlato)
                self.assertTrue(parlato.endswith("?"))
        r, e = self.turno("Preventivo per Autom")
        parlato = server.voce_scelta.filtra(e.get("voce") or r)
        self.assertIn("rivedere", parlato)
        self.assertIn("quale servizio", parlato.lower())
        self.assertIn("Autom", r)

    def test_attesa_voce_italiana_whatsapp(self):
        r, e = self.turno("Preventivo SEO.", True)
        self.assertEqual(r, "Signore, a quale cliente è destinato il preventivo per il posizionamento sui motori di ricerca?")
        self.assertNotIn("voce", e)

    def test_voce_menu_e_importi_mac(self):
        self.pacchetti()
        def ascolto(q):
            r, e = self.turno(q)
            return server.voce_locale._dizione(server.voce_scelta.filtra(e.get("voce") or r))
        menu = ascolto("Preventivo SEO per Autom")
        self.assertIn("quale pacchetto", menu.lower())
        self.assertIn("posizionamento", menu.lower())
        self.assertIn("commercio elettronico", menu.lower())
        self.assertIn("890", menu)
        conferma = ascolto("Locale")
        self.assertIn("bozza", conferma)
        self.assertIn("da 600 euro", conferma)
        self.assertNotIn("2500", conferma)
        nuova = ascolto("Il preventivo è seicento euro al mese per tre mesi")
        self.assertIn("600 euro al mese", nuova)
        self.assertIn("1800 euro", nuova)
        self.assertNotIn("da 600 euro", nuova)

    def test_pacchetti_dettatura_preposizione_unita(self):
        self.pacchetti()
        self.scrivi("projects/prospect/sole-blu/lead-sole-blu.md", "# Fittizio")
        for wa in (False, True):
            for nome, atteso in (("parautom", "Autom"), ("perautom", "Autom"), ("persoleblu", "Sole Blu")):
                with self.subTest(wa=wa, nome=nome):
                    r, e = self.turno("Progetto SEO " + nome + ".", wa)
                    self.assertIn("quale pacchetto", r.lower())
                    self.assertIn(atteso, r)
                    r, e = self.turno("Il primo.", wa)
                    self.assertIn("Pacchetto · Locale", self.ultima())
                    self.assertIn("Preventivo per " + atteso, self.ultima())
                    self.assertNotIn("2.500", self.ultima())

    def test_pacchetti_nessuna_scelta_implicita(self):
        self.pacchetti()
        r, _ = server.risposta_pannello("Progetto SEO parautom.", {"locale": True})
        self.assertIn("cliente", r)
        for q in ("Progetto SEO parautomazioni.", "Progetto SEO per Parautomazione."):
            r, _ = self.turno(q)
            self.assertIn("cliente", r)
        self.scrivi("projects/prospect/autom/lead-autom.md", "# Fittizio")
        r, _ = self.turno("Progetto SEO parautom.")
        self.assertIn("cliente", r)
        self.assertNotIn("pacchetto", r)
        for m in self.uscite:
            m.assert_not_called()

    def test_pacchetti_nome_intero_prevale(self):
        self.pacchetti()
        self.scrivi("projects/prospect/parautom/lead-parautom.md", "# Fittizio")
        for wa in (True, False):
            with self.subTest(wa=wa):
                r, _ = self.turno("Progetto SEO parautom.", wa)
                self.assertIn("per Parautom?", r)
                self.assertNotIn("per Autom?", r)

    def test_pacchetti_ordinale_senza_cliente(self):
        self.pacchetti()
        for wa in (True, False):
            with self.subTest(wa=wa):
                self.turno("Progetto SEO", wa)
                r, _ = self.turno("Il primo.", wa)
                self.assertIn("cliente", r.lower())
                self.assertNotIn("Preventivo per", r)
                r, _ = self.turno("Si chiama Autom", wa)
                self.assertIn("quale pacchetto", r.lower())
                for m in self.uscite:
                    m.assert_not_called()

    def test_pacchetti_canali(self):
        import sqlite3
        self.pacchetti()
        for wa in (False, True):
            with self.subTest(wa=wa):
                r, e = self.turno("Jarvis, devo fare un progetto se io per Autom.", wa)
                self.assertIn("Locale", r)
                self.assertIn("E-commerce", r)
                self.assertIn("Attività locali", str(e))
                self.assertNotIn("Preventivo per Autom", r)
                with sqlite3.connect(self.db) as c:
                    s = c.execute("SELECT bozza,tema FROM vi_scambi ORDER BY id DESC LIMIT 1").fetchone()
                    self.assertFalse(s[0])
                    self.assertIn("scelta_pacchetto", s[1])
                r, e = self.turno("Il primo.", wa)
                b = self.ultima()
                self.assertIn("Pacchetto · Locale", b)
                self.assertIn("Canone · da 600 euro al mese", b)
                self.assertIn("Durata · da concordare", b)
                self.assertIn("scheda Maps", b)
                self.assertIn("budget degli annunci", b)
                self.assertNotRegex(b, r"2\.?500|sviluppo|feed prodotti|Totale ·")
                self.assertIn("docs/prodotto-seo-marketing.md", str(e))
                self.assertIn("600", r)
                self.turno("Il preventivo è settecento euro al mese per tre mesi", wa)
                b = self.ultima()
                self.assertIn("Pacchetto · Locale", b)
                self.assertIn("Canone · 700 euro al mese", b)
                self.assertIn("Totale · 2.100 euro", b)
                self.assertNotIn("600", b)
                self.assertIn(b, str(self.turno("Riprendi l’ultima bozza", wa)[1]["dati_pannello"]["testo"]))

    def test_pacchetti_sola_durata(self):
        self.pacchetti()
        for wa in (True, False):
            with self.subTest(wa=wa):
                self.turno("Preventivo SEO per Autom", wa)
                self.turno("Crescita", wa)
                self.turno("per sei mesi", wa)
                b = self.ultima()
                self.assertIn("Pacchetto · Crescita", b)
                self.assertIn("Canone · da 890 euro al mese", b)
                self.assertIn("Totale · da 5.340 euro", b)
                self.turno("Metti settecento euro", wa)
                b = self.ultima()
                self.assertIn("Canone · 700 euro al mese", b)
                self.assertIn("Totale · 4.200 euro", b)
                self.assertNotIn("890", b)
                self.turno("Il preventivo è 900 euro una tantum", wa)
                self.assertIn("Importo della proposta · 900 euro una tantum", self.ultima())
                self.assertNotIn("Canone ·", self.ultima())

    def test_pacchetti_crescita(self):
        self.pacchetti()
        for parola in ("il secondo", "Crescita", "quello da ottocentonovanta"):
            with self.subTest(parola=parola):
                self.turno("Preventivo SEO per Autom", True)
                r, _ = self.turno(parola, True)
                self.assertIn("Pacchetto · Crescita", r)
                self.assertIn("da 890 euro al mese", r)
                self.assertIn("scheda Maps", r)
                self.assertIn("piano editoriale", r)
                self.assertNotIn("2.500", r)

    def test_pacchetti_scelta(self):
        self.pacchetti()
        for parola in ("E-commerce", "il terzo", "quello da duemilacinquecento", "quello da 2.500 euro"):
            with self.subTest(parola=parola):
                self.turno("Preventivo SEO per Autom", True)
                r, _ = self.turno(parola, True)
                self.assertIn("Pacchetto · E-commerce", r)
                self.assertIn("da 2.500 euro al mese", r)
                self.assertIn("SEO tecnica", r)
                self.assertIn("scheda Maps", r)
                self.assertNotRegex(r, "sviluppo|600 euro")

    def test_pacchetti_diretti_e_quota(self):
        self.pacchetti()
        for richiesta in ("Preventivo SEO Locale per Autom", "Preventivo SEO per Autom, pacchetto Locale"):
            r, _ = self.turno(richiesta, True)
            self.assertIn("Pacchetto · Locale", r)
            self.assertNotIn("2.500", r)
        r, _ = self.turno("Preventivo SEO per Autom a 730 euro al mese", True)
        self.assertIn("Canone · 730 euro al mese", r)
        self.assertNotIn("2.500", r)
        self.turno("Preventivo SEO per Autom", True)
        r, _ = self.turno("Il preventivo è seicento euro al mese per tre mesi.", True)
        self.assertIn("Totale · 1.800 euro", r)
        self.assertNotIn("2.500", r)

    def test_pacchetti_scelta_sicura(self):
        self.pacchetti()
        self.turno("Preventivo SEO", True)
        r, _ = self.turno("Si chiama Autom", True)
        self.assertIn("Locale", r)
        self.pacchetti("750")
        r, _ = self.turno("il primo", True)
        self.assertIn("750", r)
        self.assertNotIn("Preventivo per Autom", r)
        r, _ = self.turno("quello da novecento", True)
        self.assertNotIn("Preventivo per Autom", r)
        r, _ = self.turno("Locale", True)
        self.assertIn("Canone · da 750 euro al mese", r)
        self.turno("Preventivo SEO per Autom", True)
        self.turno("Invia il secondo al cliente", True)
        for m in self.uscite:
            m.assert_not_called()

    def test_pacchetti_tabella_incompleta(self):
        self.pacchetti(extra="| Altro | non specificato |")
        r, _ = self.turno("Preventivo SEO per Autom", True)
        self.assertIn("catalogo seo non disponibile", r.lower())
        self.assertIn("Base di listino · € 600 / mese", r)
        self.assertNotIn("2.500", r)
        self.assertNotIn("Pacchetto ·", r)

    def test_importi_base_seo(self):
        self.listino()
        self.turno("Preventivo SEO", True)
        r, e = self.turno("Si chiama Autom.", True)
        for t in (r, e["dati_pannello"]["testo"], self.ultima()):
            self.assertRegex(t.lower(), r"base di listino.*600")
            self.assertNotRegex(t, r"2\.?500|1\.500")
            self.assertIn("da definire", t)

    def test_importi_sito(self):
        self.listino()
        self.turno("Preventivo sito web per Autom")
        t = self.ultima()
        self.assertIn("1.500", t)
        self.assertNotRegex(t, r"6\.000|mese|600|2\.500")

    def test_importi_seguono_bozza(self):
        self.listino()
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.turno("Preventivo SEO per Autom", wa)
                self.turno("Il preventivo è 800 al mese", wa)
                t = self.ultima()
                self.assertIn("800 euro al mese", t)
                self.assertIn("Servizio · SEO", t)
                self.assertIn("posizionamento organico", t)
                self.assertNotRegex(t, r"600|2\.500")
                r, e = self.turno("Riprendi l'ultima bozza", wa)
                self.assertIn(t, e["dati_pannello"]["testo"])
                if wa:
                    self.assertIn(t, r)
                for m in self.uscite:
                    m.assert_not_called()

    def test_importi_espliciti(self):
        self.listino()
        for frase, atteso in (
            ("preventivo SEO per Autom da 500 euro", "500 euro"),
            ("preventivo SEO per Autom a 780,50 € al mese per 3 mesi", "2.341,50 euro"),
            ("preventivo sito web per Autom da 2.500 euro una tantum", "2.500 euro una tantum"),
        ):
            with self.subTest(frase=frase):
                r, e = self.turno(frase, True)
                self.assertIn(atteso, r)
                self.assertNotIn("base di listino", r.lower())
                self.assertIn(atteso, self.ultima())
                self.assertNotIn("mensile", self.ultima() if "una tantum" in frase else "")

    def test_importi_prima_del_nome(self):
        self.listino()
        r, _ = self.turno("Preventivo SEO da 720 euro al mese", True)
        self.assertIn("cliente", r.lower())
        r, _ = self.turno("si chiama Autom", True)
        self.assertIn("720 euro al mese", r)

    def test_importi_doppi_e_invio(self):
        self.listino()
        self.turno("Preventivo SEO per Autom", True)
        prima = self.ultima()
        r, _ = self.turno("Il preventivo è 800 euro o 900 euro al mese", True)
        self.assertRegex(r.lower(), "un solo importo|quale dei due valori")
        self.turno("invia il preventivo a 770 euro", True)
        self.assertEqual(self.ultima(), prima)
        for m in self.uscite:
            m.assert_not_called()

    def test_importi_fascia_non_sostituisce_base(self):
        self.scrivi(FONTI[-1], "| SEO | a preventivo | € 2.500+ / mese | 0 |")
        self.turno("Preventivo SEO per Autom")
        self.assertNotIn("2.500", self.ultima())
        self.assertIn("non disponibile", self.ultima())

    def test_importi_cliente_storico_diverso(self):
        self.listino()
        self.scrivi(FONTI[1], "# Preventivo sito web\nServizio: sito web con SEO base\nPrezzo: € 2.290")
        r, _ = self.turno("Preventivo SEO per Autom", True)
        self.assertIn("600", r)
        for t in (r,self.ultima()):
            self.assertNotRegex(t, r"2\.?(?:290|500)|1\.500|6\.000")

    def test_importi_aggiornamento_senza_confondere_servizi(self):
        self.listino()
        self.turno("Preventivo SEO per Autom", True)
        r, _ = self.turno("Metti 650 euro al mese per sei mesi", True)
        self.assertIn("3.900 euro", r)
        self.assertIn("posizionamento organico", self.ultima())
        self.assertNotIn("600", self.ultima())
        self.turno("Preventivo sito web per Autom", True)
        self.assertNotRegex(self.ultima(), r"650|3\.900|al mese")

    def test_importi_non_trasferire_un_altro_servizio(self):
        self.listino()
        self.turno("Preventivo SEO per Autom", True)
        prima = self.ultima()
        r, _ = self.turno("2500 euro per lo sviluppo del sito", True)
        self.assertIn("sito", r.lower())
        self.assertIn("SEO", r)
        self.assertEqual(self.ultima(), prima)
        r, _ = self.turno("Riprendi l'ultima bozza", True)
        self.assertIn("posizionamento organico", r)
        self.assertNotIn("2.500", r)

    def test_importi_dettati_in_lettere(self):
        self.listino()
        self.turno("Preventivo SEO per Autom", False)
        self.turno("Il preventivo è seicento euro al mese per tre mesi.", False)
        self.assertIn("Totale · 1.800 euro", self.ultima())
        self.turno("Preventivo SEO per Autom", True)
        r, _ = self.turno("Il preventivo è seicento euro al mese per tre mesi.", True)
        self.assertIn("Canone · 600 euro al mese", r)
        self.assertIn("Totale · 1.800 euro", r)
        self.assertIn("posizionamento organico", self.ultima())
        self.turno("Preventivo sito web per Autom da duemilacinquecento euro", True)
        self.assertIn("Importo della proposta · 2.500 euro", self.ultima())
        self.assertNotIn("al mese", self.ultima())

    def test_importi_incrociano_due_servizi(self):
        self.listino()
        for q in ("Preventivo SEO per Autom, 2500 euro per il sito web",
                  "Preventivo per Autom SEO e sviluppo del sito a 700 euro al mese"):
            r, e = self.turno(q, True)
            self.assertIn("servizio", r.lower())
            self.assertNotIn("fonti_preventivo", e)
            self.assertNotIn("Canone ·", r)
            self.assertNotIn("Importo della proposta", r)

    def test_importi_durata_in_un_secondo_turno(self):
        self.listino()
        self.turno("Preventivo SEO per Autom da 600 euro al mese", True)
        r, _ = self.turno("per sei mesi", True)
        self.assertIn("3.600 euro", r)
        self.assertIn("posizionamento organico", self.ultima())
        self.assertIn("Canone · 600 euro al mese", self.ultima())

    def test_importo_esplicito(self):
        r, e = self.turno("Prepara un preventivo per Autom per SEO a 820 euro")
        self.assertIn("820", str(e))
        self.assertNotIn("555", str(e))
