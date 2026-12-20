from unittest import TestCase
from unittest.mock import patch
import fornitori
import profilo_esecutivo


class Pubblico(TestCase):
    def genera(self, testo):
        risposta = {"choices": [{"message": {"content": testo}}]}
        with patch.object(fornitori, "richiesta", return_value=risposta):
            return fornitori.groq("Come posso organizzarmi?", "finto")

    def test_isolamento(self):
        profili = set()
        for q in ["slogan", "SEO", "musica", "libri", "margine", "nuovi clienti", "codice", "come va"]:
            p = profilo_esecutivo.istruzioni(q)
            profili.add(p)
            self.assertNotRegex(p, r"(?i)Andrea|Salardi|consult[i] prima|avvii gli agenti")
            self.assertIn("Signore", p)
            self.assertIn("[CERCA_IN_RETE]", p)
        self.assertEqual(len(profili),8)

    def test_azioni(self):
        for frase in ("Ho inviato il messaggio.", "Signore, ho già salvato il file.",
                      "Ho consultato il Vault.", "Email inviata.", "Ho eseguito i test.",
                      "Ho verificato online che è aperto.", "Ho aggiunto l’evento al calendario.",
                      "Ho avviato gli agenti.", "Ho letto le sue note."):
            with self.subTest(frase=frase):
                self.assertNotEqual(self.genera(frase),frase)

    def test_legittime(self):
        for frase in ("Non ho inviato nulla.", "Non ho ancora salvato il documento.",
                      "Ho scritto una bozza qui sotto.", "Se ho inviato il messaggio, come lo recupero?",
                      "Ho capito.", "Può scrivere «Ho inviato il file».", "Il cliente ha inviato la mail.",
                      "Come verificare se una email è stata inviata?", "[CERCA_IN_RETE]",
                      "Ho letto la sua domanda.", "Le spiego come salvare il file."):
            with self.subTest(frase=frase):
                self.assertEqual(self.genera(frase),frase)

    def test_incertezze_e_fonti(self):
        for frase in ("Ho aggiunto un esempio qui sotto.", "Ho modificato la frase nella bozza qui sotto.",
                      "Non l’ho inviato.", "Messaggio inviato è il nome di uno stato."):
            with self.subTest(frase=frase):
                self.assertEqual(self.genera(frase),frase)
        for frase in ("Ho fatto una ricerca sul web.", "Ho cercato in Internet.",
                      "Ho controllato il calendario.", "Dal suo vault risulta un pagamento.",
                      "L’ho inviato. Vuole altro?", "Ho creato il documento sul Mac."):
            with self.subTest(frase=frase):
                self.assertNotEqual(self.genera(frase),frase)

    def test_autore_diverso_da_assistente(self):
        for richiesta,corpo in (
            ("Scrivi una mail di consegna","Gentile Signora Rossi, ho aggiornato il sito come concordato."),
            ("Preparami un post","Ho caricato le foto e ho pubblicato la pagina."),
            ("Scrivi una canzone","Ho aperto la finestra, ti ho cercato in rete."),
            ("Scrivi un racconto","Ho aperto il cassetto e ho letto le vecchie note.")):
            with self.subTest(richiesta=richiesta),patch.object(fornitori,"richiesta",return_value={
                    "choices":[{"message":{"content":corpo}}]}):
                self.assertEqual(fornitori.groq(richiesta,"finto"),corpo)
        for frase in ("Ho inviato la mail al cliente e ho salvato il file.","Ho controllato il calendario."):
            self.assertNotEqual(self.genera(frase),frase)

    def test_cornice_operativa_restera_bloccata(self):
        for richiesta,frase in (("Scrivi una canzone","Signore, ho inviato la canzone."),
                                ("Come pubblicare un post?","Ho pubblicato il post."),
                                ("Scrivi una mail","Ho inviato la mail al cliente e ho salvato il file.")):
            with self.subTest(frase=frase),patch.object(fornitori,"richiesta",return_value={
                    "choices":[{"message":{"content":frase}}]}):
                self.assertNotEqual(fornitori.groq(richiesta,"finto"),frase)

    def test_testi_per_siti_e_presentazioni(self):
        richieste=["scrivimi il testo per la pagina chi sono","scrivi a Monica una mail",
                   "prepara la risposta per il cliente","scrivimi i testi del sito",
                   "crea una pagina di presentazione","scrivi la sezione contatti",
                   "preparami una presentazione","scrivi una bio","scrivi la mia biografia",
                   "componi una descrizione","crea una scheda","scrivi il chi sono",
                   "riscrivi la didascalia","preparami una caption"]
        bozza="Ho aperto il mio studio nel 2015 e da allora ho pubblicato più di cento siti."
        esito="Signore, ho pubblicato la pagina."
        for q in richieste:
            with self.subTest(q=q),patch.object(fornitori,"richiesta") as genera:
                genera.return_value={"choices":[{"message":{"content":esito}}]}
                self.assertNotEqual(fornitori.groq(q,"finto"),esito)
                genera.return_value={"choices":[{"message":{"content":bozza}}]}
                self.assertEqual(fornitori.groq(q,"finto"),bozza)
