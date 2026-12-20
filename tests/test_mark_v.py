import io
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mark_v_memoria import MemoriaEpisodica
import mark_v_promozione as promo
from mark_v import MarkV
import mark_v_visione
import mark_v_voce
from memoria_progetti import MemoriaProgetti

ORIGINALE = 'def totale(righe):\n    return sum(riga["interviste"] for riga in righe)\n'
CORREZIONE = 'def totale(righe):\n    return sum(int(riga["interviste"]) for riga in righe)\n'
ESITO = {"stato": "riuscito", "originale": ORIGINALE, "aggiornato": CORREZIONE, "dettaglio": "4 verifiche passate"}


class CantiereMarkV(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.area = Path(area.name)
        self.repo = self.area / "carta-blu"
        self.repo.mkdir()
        self.db = self.area / "memoria.sqlite3"
        self.file = self.repo / promo.FILE_REPORT
        self.file.write_text(ORIGINALE)
        self.git("init", "-b", "carta-blu-demo")
        self.git("config", "user.name", "Collaudo Jarvis")
        self.git("config", "user.email", "jarvis@localhost")
        self.git("add", "--", promo.FILE_REPORT)
        self.git("commit", "-m", "Originale sintetico")
        self.promozione = promo.Promozione(self.repo, self.db)
        import mark_iv_carta_blu
        if not Path(mark_iv_carta_blu.SANDBOX).is_file():
            self.enterContext(patch.object(mark_iv_carta_blu, "_esegui", return_value=Mock(returncode=0)))

    def git(self, *args):
        return promo._git(self.repo, *args).decode().strip()

    def test_scadenza_a_cinque_minuti_non_scrive_e_non_riattiva_il_codice(self):
        proposta = self.promozione.prepara(ESITO)
        base = self.git("rev-parse", "HEAD")
        with patch.object(promo.time, "monotonic", return_value=proposta.scade):
            self.assertFalse(self.promozione.in_attesa())
            with self.assertRaisesRegex(promo.PromozioneRifiutata, "scaduta"):
                self.promozione.apply_sandbox_diff(proposta.id, proposta.codice)
        with self.assertRaises(promo.PromozioneRifiutata):
            self.promozione.apply_sandbox_diff(proposta.id, proposta.codice)
        self.assertEqual(self.git("rev-parse", "HEAD"), base)
        self.assertEqual(self.file.read_text(), ORIGINALE)
        self.assertIsNone(self.promozione.ultimo_backup())

    def test_codice_errato_e_conferma_unica_con_backup_e_commit(self):
        proposta = self.promozione.prepara(ESITO)
        base = self.git("rev-parse", "HEAD")
        altro = "000000" if proposta.codice != "000000" else "111111"
        with self.assertRaises(promo.PromozioneRifiutata):
            self.promozione.apply_sandbox_diff(proposta.id, altro)
        self.assertEqual(self.file.read_text(), ORIGINALE)
        self.assertIsNone(self.promozione.ultimo_backup())
        commit = self.promozione.apply_sandbox_diff(proposta.id, proposta.codice)
        self.assertEqual(self.file.read_text(), CORREZIONE)
        self.assertEqual(self.git("rev-parse", "HEAD^"), base)
        self.assertEqual(self.git("branch", "--show-current"), "carta-blu-demo")
        self.assertEqual(self.git("status", "--short"), "")
        self.assertEqual(self.promozione.ultimo_backup()["prima"], ORIGINALE.encode())
        self.assertEqual(self.promozione.ultimo_backup()["commit_git"], commit)
        with self.assertRaises(promo.PromozioneRifiutata):
            self.promozione.apply_sandbox_diff(proposta.id, proposta.codice)

    def test_prepara_anteprima_con_trascrizione_rilevata_nella_scrivania(self):
        kernel = Mock()
        kernel.stato.return_value = {"prova": ESITO}
        mark = MarkV(kernel, self.db, self.repo, None, "locale")
        base = self.git("rev-parse", "HEAD")
        for comando in (
            "prepara la promozione di carta blu",
            "prepara alla promozione di carta blu",
            "preparami l anteprima della promozione del progetto carta blu",
        ):
            with self.subTest(comando=comando):
                _, esito = mark.rispondi(comando, {})
                self.assertIn("promozione_id", esito)
                self.assertEqual(esito["dati_pannello"]["titolo"], "Anteprima promozione · Carta blu")
                self.assertIn("4 verifiche", esito["dati_pannello"]["testo"])
                self.assertIn(base[:12], esito["dati_pannello"]["testo"])
        self.assertIsNone(self.promozione.ultimo_backup())
        self.assertEqual(self.git("rev-parse", "HEAD"), base)
        self.assertEqual(self.file.read_text(), ORIGINALE)

    def test_base_cambiata_dopo_anteprima(self):
        p = self.promozione.prepara(ESITO)
        self.git("commit", "--allow-empty", "-m", "Nuova base")
        with self.assertRaises(promo.PromozioneRifiutata):
            self.promozione.apply_sandbox_diff(p.id, p.codice)
        self.assertEqual(self.file.read_text(), ORIGINALE)
        self.assertIsNone(self.promozione.ultimo_backup())

    def test_file_cambiato_dopo_anteprima(self):
        p = self.promozione.prepara(ESITO)
        modifica = "# Appunto locale di prova\n" + ORIGINALE
        self.file.write_text(modifica)
        with self.assertRaises(promo.PromozioneRifiutata):
            self.promozione.apply_sandbox_diff(p.id, p.codice)
        self.assertEqual(self.file.read_text(), modifica)

    def test_commit_fallito_ripristina_il_report(self):
        p = self.promozione.prepara(ESITO)
        git = promo._git

        def simula(radice, *args):
            if args[0] == "commit":
                raise subprocess.CalledProcessError(1, args)
            return git(radice, *args)

        with patch.object(promo, "_git", side_effect=simula), self.assertRaises(subprocess.CalledProcessError):
            self.promozione.apply_sandbox_diff(p.id, p.codice)
        self.assertEqual(self.file.read_text(), ORIGINALE)
        self.assertEqual(self.promozione.ultimo_backup()["prima"], ORIGINALE.encode())
        self.assertIsNone(self.promozione.ultimo_backup()["commit_git"])

    def test_main_rifiutato(self):
        self.git("branch", "-m", "main")
        with self.assertRaises(promo.PromozioneRifiutata):
            self.promozione.prepara(ESITO)

    def test_cerca_diff_confermato_decisione_e_nota_tra_sessioni(self):
        import importlib.util
        if importlib.util.find_spec("sqlite_vec") is None:
            self.skipTest("Richiede le dipendenze Mark V.")
        note = self.area / "note"
        note.mkdir()
        file_nota = note / "riunione.md"
        file_nota.write_text("La sala dimostrativa si chiama Quercia Turchese.")
        progetti = MemoriaProgetti(self.db)
        progetti.gestisci_comando("Lavora sul progetto Carta blu", None)
        self.assertTrue(progetti.salva_conferma(progetti.attivo()["id"], "Usare schede singole.", ""))
        p = self.promozione.prepara(ESITO)
        commit = self.promozione.apply_sandbox_diff(p.id, p.codice)
        self.assertIn("nota", {x["tipo"] for x in MemoriaEpisodica(self.db, note).cerca("Quercia Turchese")})
        episodi = MemoriaEpisodica(self.db, note).cerca()
        self.assertEqual({x["tipo"] for x in episodi}, {"nota", "patch", "decisione"})
        self.assertIn(commit, next(x["testo"] for x in episodi if x["tipo"] == "patch"))
        file_nota.unlink()
        self.assertNotIn("nota", {x["tipo"] for x in MemoriaEpisodica(self.db, note).cerca()})


class IngressiMarkV(unittest.TestCase):
    def test_codice_dettato_in_italiano(self):
        self.assertEqual(promo.codice_conferma("zero due 3 quattro cinque sei"), "023456")
        self.assertEqual(promo.codice_conferma("due righe"), "")

    def test_variante_di_trascrizione_richiede_ancora_codice_completo(self):
        mark = MarkV(None, "non-usato", None, None, "locale")
        with patch.object(mark.promozione, "apply_sandbox_diff", return_value="commit-fittizio") as applica:
            mark.rispondi("conferme codice uno due tre", {"promozione_id": "id"})
            applica.assert_not_called()
            mark.rispondi("conferme codice uno due tre quattro cinque sei", {"promozione_id": "id"})
        applica.assert_called_once_with("id", "123456")

    def test_vision_usa_un_fotogramma_in_memoria(self):
        from PIL import Image
        dati = io.BytesIO()
        Image.new("RGB", (380, 100), "white").save(dati, format="PNG")
        with patch.object(mark_v_visione, "_risposta", return_value="Ho letto il report.") as rispondi:
            self.assertEqual(mark_v_visione.analizza(dati.getvalue(), "gemma3:4b"), "Ho letto il report.")
        self.assertEqual(rispondi.call_args.args[0], "gemma3:4b")
        self.assertTrue(rispondi.call_args.args[3][0].startswith("/9j/"))

    def test_vad_rifiuta_frame_non_validi_e_silenzio(self):
        import importlib.util
        if importlib.util.find_spec("webrtcvad") is None:
            self.skipTest("Richiede le dipendenze Mark V.")
        with self.assertRaises(ValueError):
            mark_v_voce.rileva(b"interrotto")
        self.assertFalse(mark_v_voce.rileva(bytes(mark_v_voce.FRAME * 6)))


if __name__ == "__main__":
    unittest.main()
