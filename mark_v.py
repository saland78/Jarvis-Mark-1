"""Comandi locali Mark V per la scrivania e i clienti vocali."""

import re
import subprocess

import archivio_locale
import mark_v_visione
from mark_v_memoria import MemoriaEpisodica
from mark_v_promozione import FILE_REPORT, Promozione, PromozioneRifiutata, codice_conferma


_PREPARA_PROMOZIONE = re.compile(
    r"(?:prepara(?:mi)?|mostra(?:mi)?) (?:(?:l )?anteprima della |la |alla )?"
    r"promozione (?:di|del progetto|per) carta blu"
)


def _pannello(titolo, testo, risposta, **extra):
    return risposta, {"pannello": "lettura", "dati_pannello": {"titolo": titolo, "testo": testo}, **extra}


class MarkV:
    def __init__(self, kernel, archivio, repo, note, modello_vision):
        self.kernel = kernel
        self.promozione = Promozione(repo, archivio)
        self.memoria = MemoriaEpisodica(archivio, note)
        self.modello_vision = modello_vision

    def rispondi(self, comando, dati):
        if comando in ("guarda qui", "controlla questo errore"):
            return "Selezioni «Mostra finestra» e scelga la finestra da analizzare.", {"visione_richiesta": True}
        if comando in ("analizza il diff di carta blu", "guarda il diff di carta blu"):
            diff = self.kernel.stato()["prova"]["modifica"]
            if not diff:
                return "Esegua prima il report di prova di Carta blu.", {}
            try:
                testo = mark_v_visione.analizza_diff(diff, self.kernel.modello)
            except (OSError, ValueError, KeyError, TypeError):
                return "L'analisi locale del diff è indisponibile.", {}
            return _pannello("Analisi del diff · Carta blu", testo, testo)
        if _PREPARA_PROMOZIONE.fullmatch(comando):
            try:
                proposta = self.promozione.prepara(self.kernel.stato()["prova"])
            except (PromozioneRifiutata, OSError, subprocess.SubprocessError) as errore:
                return self._errore_promozione(errore)
            testo = (
                f"Destinazione · {self.promozione.radice / FILE_REPORT}\n"
                f"Ramo · {proposta.ramo}\nBase · {proposta.base[:12]}\n"
                f"Verifiche · {proposta.verifiche}\n"
                f"Codice · {proposta.codice}\n\n{proposta.diff}"
            )
            return _pannello("Anteprima promozione · Carta blu", testo,
                             "Ho mostrato la patch e il file di destinazione. Dica «Conferma codice» e legga le sei cifre.",
                             promozione_id=proposta.id)
        conferma = re.fullmatch(r"conferm[aeo] (?:la patch|patch|il codice|codice) (.+)", comando)
        if conferma:
            codice = codice_conferma(conferma[1])
            if not codice:
                return "Legga le sei cifre del codice riportato nell'anteprima.", {}
            try:
                commit = self.promozione.apply_sandbox_diff(dati.get("promozione_id"), codice)
            except (PromozioneRifiutata, subprocess.SubprocessError, *archivio_locale.ERRORI) as errore:
                return self._errore_promozione(errore)
            return _pannello("Promozione applicata · Carta blu", f"Commit · {commit}",
                             "Ho applicato la patch sul ramo di lavoro e salvato il backup.", promozione_id=None)
        if comando == "annulla la promozione":
            scartata = self.promozione.annulla(dati.get("promozione_id"))
            return ("Ho annullato la promozione." if scartata else "Non c'è una promozione in attesa.",
                    {"promozione_id": None})
        if comando == "mostrami il backup di carta blu":
            backup = self.promozione.ultimo_backup()
            if backup is None:
                return "Il registro non contiene ancora un backup di Carta blu.", {}
            testo = f'{backup["file"]} · {backup["ramo"]}\nBase · {backup["base"]}\n\n' + backup["prima"].decode("utf-8")
            return _pannello("Backup prima della promozione", testo, "Ho mostrato la copia precedente del report.")
        ricerca = re.fullmatch(r"cerca (?:nella|in) memoria episodica (.+)", comando)
        if ricerca or comando in ("mostra la memoria episodica", "mostrami la memoria episodica"):
            try:
                episodi = self.memoria.cerca(ricerca[1] if ricerca else "")
            except (ValueError, *archivio_locale.ERRORI) as errore:
                print("Indice episodi:", type(errore).__name__, flush=True)
                return "L'indice episodico locale non è disponibile.", {}
            righe = "\n\n".join(f'{r["tipo"].capitalize()} · {r["titolo"]}\n{r["testo"][:1800]}' for r in episodi)
            risposta = f"Ho trovato {len(episodi)} episodi." if episodi else "Non ho trovato episodi corrispondenti."
            return _pannello("Memoria episodica locale", righe, risposta)
        return None

    @staticmethod
    def _errore_promozione(errore):
        if isinstance(errore, PromozioneRifiutata):
            return str(errore), {}
        print("Promozione locale:", type(errore).__name__, flush=True)
        return "La promozione si è interrotta. Può verificare lo stato del ramo e il registro del backup.", {}
