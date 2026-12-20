import socket
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import mark_iv
import mark_iv_carta_blu as carta_blu
import mark_iv_telemetria as telemetria
import ollama_locale


_CORREZIONE = 'sum(int(riga["interviste"]) for riga in righe)'


class TelemetriaMarkIV(unittest.TestCase):
    def test_primo_campione_senza_attendere_un_intervallo_intero(self):
        import time
        with tempfile.TemporaryDirectory() as cartella:
            t = telemetria.Telemetria(Path(cartella), lambda evento: None)
            t.avvia()
            try:
                fine = time.monotonic() + 3
                while not t.ultime() and time.monotonic() < fine:
                    time.sleep(0.05)
                self.assertIn("cpu_pct", t.ultime())
                self.assertIn("ram_disponibile_pct", t.ultime())
            finally:
                t.chiudi()

    def test_soglia_sostenuta_un_avviso_per_episodio(self):
        soglie = telemetria.Soglie()
        misure = {"cpu_pct": 35, "ram_disponibile_pct": 7, "disco_libero_pct": 52}
        for istante in (0, 10, 20, 29):
            self.assertEqual(soglie.valuta(misure, istante), [])
        avviso, = soglie.valuta(misure, 30)
        self.assertEqual((avviso["metrica"], avviso["gravita"], avviso["durata_s"]),
                         ("ram_disponibile_pct", "alta", 30))
        self.assertEqual(soglie.valuta(misure, 100), [])
        self.assertEqual(soglie.valuta({**misure, "ram_disponibile_pct": 24}, 110), [])
        self.assertEqual(soglie.valuta(misure, 120), [])
        self.assertEqual(len(soglie.valuta(misure, 150)), 1)

    def test_aggiornamenti_fuori_dalla_copia_non_generano_eventi(self):
        eventi = []
        prova = telemetria.Telemetria(Path("/copia"), eventi.append)
        prova._notifica_file(Path("/altra-cartella/report_carta_blu.py"))
        with patch.object(telemetria.time, "monotonic", return_value=100):
            prova._notifica_file(Path("/copia/report_carta_blu.py"))
            prova._notifica_file(Path("/copia/report_carta_blu.py"))
        self.assertEqual([evento["tipo"] for evento in eventi], ["cartella"])


class CartaBluMarkIV(unittest.TestCase):
    def setUp(self):
        temporanea = tempfile.TemporaryDirectory()
        self.addCleanup(temporanea.cleanup)
        self.cartella = Path(temporanea.name).resolve()
        self.annullato = threading.Event()
        self.tentativi = []

    @unittest.skipUnless(carta_blu.SANDBOX.is_file(), "Richiede l'isolamento macOS.")
    def test_ripara_la_copia_e_restituisce_il_diff_con_test_veri(self):
        with patch.object(ollama_locale, "correggi_report_carta_blu", return_value=_CORREZIONE) as correggi:
            esito = carta_blu.prova(self.cartella, "locale", self.annullato, self.tentativi.append)
        self.assertEqual(self.tentativi, [1, 2])
        self.assertEqual(esito.stato, "riuscito")
        self.assertIn("4 verifiche", esito.dettaglio)
        self.assertIn("+    return sum(", esito.modifica)
        self.assertIn("TypeError", correggi.call_args.args[2])

    @unittest.skipUnless(carta_blu.SANDBOX.is_file(), "Richiede l'isolamento macOS.")
    def test_sandbox_blocca_scrittura_e_connessione_anche_nella_cartella_di_prova(self):
        with socket.socket() as servizio:
            servizio.bind(("127.0.0.1", 0))
            servizio.listen()
            porta = servizio.getsockname()[1]
            script = self.cartella / "verifica_permessi.py"
            script.write_text(f"""
import socket
from pathlib import Path
try:
    Path('controllo.txt').write_text('prova')
except PermissionError:
    print('scrittura bloccata')
else:
    raise AssertionError('scrittura disponibile')
try:
    socket.create_connection(('127.0.0.1', {porta}), timeout=1)
except PermissionError:
    print('rete bloccata')
else:
    raise AssertionError('rete disponibile')
""", encoding="utf-8")
            esito = carta_blu._esegui(self.cartella, script)
        self.assertEqual(esito.returncode, 0, esito.stderr)
        self.assertIn("scrittura bloccata", esito.stdout)
        self.assertIn("rete bloccata", esito.stdout)
        self.assertFalse((self.cartella / "controllo.txt").exists())

    @unittest.skipUnless(carta_blu.SANDBOX.is_file(), "Richiede l'isolamento macOS.")
    def test_tre_esecuzioni_totali_e_oscuramento_stderr(self):
        traccia = 'ANTHROPIC_API_KEY = "segreto-di-prova"\nTypeError: somma'
        fallimento = subprocess.CompletedProcess([], 1, "", traccia)
        with patch.object(carta_blu, "_esegui", return_value=fallimento), \
                patch.object(ollama_locale, "correggi_report_carta_blu", return_value=_CORREZIONE) as correggi:
            esito = carta_blu.prova(self.cartella, "locale", self.annullato, self.tentativi.append)
        self.assertEqual(self.tentativi, [1, 2, 3])
        self.assertEqual(correggi.call_count, 2)
        self.assertNotIn("segreto-di-prova", correggi.call_args.args[2])
        self.assertNotIn("segreto-di-prova", esito.dettaglio)
        self.assertEqual(esito.stato, "fallito")

    def test_la_modifica_accetta_solo_un_espressione_di_calcolo(self):
        self.assertIsNotNone(carta_blu._espressione_provabile(_CORREZIONE))
        for testo in ("open('report.py')", "sum(riga.keys() for riga in righe)", "sum(righe); print(righe)"):
            self.assertIsNone(carta_blu._espressione_provabile(testo), testo)

    def test_stderr_e_dato_utente_del_modello_locale(self):
        with patch.object(ollama_locale, "modello_installato", return_value=True), \
                patch.object(ollama_locale, "_richiedi", return_value={"message": {"content": '{"espressione":"sum(righe)"}'}}) as api:
            ollama_locale.correggi_report_carta_blu("locale", "sum(righe)", "TypeError sentinella")
        richiesta = api.call_args.args[1]
        self.assertNotIn("TypeError sentinella", richiesta["messages"][0]["content"])
        self.assertIn("TypeError sentinella", richiesta["messages"][1]["content"])

    @unittest.skipUnless(carta_blu.SANDBOX.is_file(), "Richiede l'isolamento macOS.")
    def test_soluzione_in_sandbox_ricontrollata_dopo_riavvio(self):
        db = self.cartella / "persistente.sqlite3"
        with patch.object(ollama_locale, "correggi_report_carta_blu", return_value=_CORREZIONE) as correggi:
            for attesi in (2, 1):
                kernel = mark_iv.Kernel(db, "locale")
                try:
                    kernel._lavoro()
                    prova = kernel.stato()["prova"]
                    self.assertEqual(prova["stato"], "riuscito")
                    self.assertEqual(prova["tentativi"], attesi)
                    self.assertIn("4 verifiche", prova["dettaglio"])
                finally:
                    kernel.chiudi()
            correggi.assert_called_once()

    def test_coda_non_blocca_lo_stato_e_accetta_annullamento(self):
        iniziato = threading.Event()

        def sospendi(_, __, annulla, avanza):
            avanza(1)
            iniziato.set()
            annulla.wait(3)
            return carta_blu.Esito("annullato", 1, "Prova annullata.")

        kernel = mark_iv.Kernel(self.cartella / "registro.sqlite3", "locale")
        self.addCleanup(kernel.chiudi)
        with patch.object(carta_blu, "prova", side_effect=sospendi):
            risposta, _ = kernel.rispondi("esegui il report di prova di carta blu")
            self.assertIn("background", risposta)
            self.assertTrue(iniziato.wait(1))
            self.assertEqual(kernel.stato()["prova"]["stato"], "in_corso")
            risposta, _ = kernel.rispondi("esegui il report di prova di carta blu")
            self.assertIn("già in corso", risposta)
            kernel.rispondi("ferma la prova di carta blu")
            kernel._futuro.result(timeout=3)
        self.assertEqual(kernel.stato()["prova"]["stato"], "annullato")
        evento, = kernel.eventi(0)
        self.assertEqual(evento["esito"], "annullato")
        self.assertEqual(kernel.eventi(evento["id"]), [])


if __name__ == "__main__":
    unittest.main()
