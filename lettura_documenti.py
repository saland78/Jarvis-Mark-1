"""Apre solo il documento selezionato nell'indice. Nessun testo è inviato a modelli o servizi."""

import os
import re
import stat
from pathlib import Path

import aree_lettura
import azioni_file
import diario_jarvis
import formati_documento
import importi_preventivo
import indice_documenti

_IMPORTO = re.compile(
    r"\b(?:totale|importo|quant['’](?:è|era)|quanto (?:(?:gli|le|lo|la|ci|mi) )?"
    r"(?:costa\w*|era|è|veniva|viene|ammonta\w*|avevo chiesto|avevamo concordato))\b",
    re.I,
)
_FIRMATO = re.compile(r"\b(?:firmat[oa]|approvat[oa]|accettat[oa]|sottoscritt[oa])\b", re.I)
_VALUTA = re.compile(r"€|\beur(?:o)?\b", re.I)
_ALTRE_VALUTE = re.compile(r"[$£¥]|\b(?:USD|CHF|GBP|JPY|CAD|AUD|dollari|sterline|franchi)\b", re.I)
_PRIVATO = re.compile(
    r"password|passphrase|api[ _-]?key|credenzial|\b(?:pin|token|segreto|secret|bearer|otp)\b|"
    r"BEGIN .*PRIVATE KEY|\bsk-[\w-]{10,}|\bgh[pousr]_[\w-]{10,}|\bAIza[\w-]{25,}",
    re.I,
)


def _firma(s):
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def _carica(env, candidato, *, completa=False):
    area = candidato["area"]
    base = next((p for nome, p in aree_lettura.radici(env) if nome == area and p), None)
    rel = Path(candidato["relativo"])
    if (
        not base
        or not indice_documenti.ammesso(rel, immagini=completa)
        or rel.name != candidato.get("nome", rel.name)
        or not str(rel).isprintable()
    ):
        raise ValueError
    radice = Path(base).expanduser()
    if not radice.is_absolute() or radice.is_symlink():
        raise ValueError
    tipo = rel.suffix.lower()
    foto = completa and tipo in indice_documenti._IMMAGINI
    binario = foto or tipo in formati_documento.BINARI
    limite = formati_documento.MAX_FILE if binario else azioni_file._LIMITE_LETTURA
    with azioni_file._directory(radice, rel.parts[:-1]) as fd:
        riferimento = os.open(rel.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(riferimento, "rb") as file:
            st = os.fstat(file.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > limite:
                raise ValueError
            # L'indice conserva la firma completa. Anche le voci più vecchie devono almeno
            # riportare l'ora di modifica, così un file sostituito richiede una nuova ricerca.
            if st.st_mtime != candidato["mtime"] or _firma(st) != candidato.get("firma", _firma(st)):
                raise ValueError
            dati = file.read(limite + 1)
            if (
                len(dati) != st.st_size
                or (not binario and b"\0" in dati)
                or _firma(os.fstat(file.fileno())) != _firma(st)
                or _firma(os.stat(rel.name, dir_fd=fd, follow_symlinks=False)) != _firma(st)
            ):
                raise ValueError
    if foto:
        from jarvis_vi import ocr_documenti
        testo = ocr_documenti.integrale(dati, tipo)
    elif completa and tipo == ".pdf":
        testo = _pdf_integrale(dati)
    else:
        testo = azioni_file._estrai(tipo, dati)
    return radice.resolve(strict=True), rel, testo


def _pdf_integrale(dati):
    import shutil
    import subprocess
    from jarvis_vi import ocr_documenti

    eseguibile = shutil.which("pdftotext")
    if eseguibile:
        try:
            risultato = subprocess.run(
                [eseguibile, "-enc", "UTF-8", "-", "-"], input=dati, capture_output=True,
                check=True, timeout=16,
            )
            pagine = risultato.stdout.decode("utf-8").split("\f")
            if pagine and pagine[-1] == "":
                pagine.pop()
            if pagine and all(p.strip() and "�" not in p for p in pagine):
                return "\n".join(pagine)
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    return ocr_documenti.integrale(dati, ".pdf")


def _totale(testo, domanda):
    """Un'unica cifra documentata. Mai dedurre la valuta dalla sola lingua del documento."""
    righe = testo.splitlines()
    valuta_euro = any(re.fullmatch(r"valuta\s*:\s*(?:eur|euro|€)", r.strip(), re.I) for r in righe)
    if _ALTRE_VALUTE.search(testo):
        return None
    totali = list(importi_preventivo.estrai(testo))
    if _FIRMATO.search(domanda):
        totali = [t for t in totali if t.approvato]
    if len({t.cifra for t in totali}) != 1:
        return None
    return next((t for t in totali if valuta_euro or _VALUTA.search(righe[t.riga - 1])), None)


def leggi(env, candidato, domanda, *, remoto=False):
    """Restituisce dati per il pannello locale o una risposta minima per la chat personale."""
    try:
        radice, relativo, testo = _carica(env, candidato)
    except (OSError, RuntimeError, TypeError, KeyError, ValueError):
        return "Signore, il file è cambiato o non è più leggibile. Mi chieda di cercarlo di nuovo.", {}
    nome = relativo.name
    titolo = nome
    fonte = nome if not diario_jarvis._RISERVATO.search(nome) else "documento selezionato"
    if _IMPORTO.search(domanda):
        ordine = None if _ALTRE_VALUTE.search(testo) else importi_preventivo.ordine(testo, domanda)
        if ordine:
            risposta, riferimento_riga = ordine
        else:
            totale = _totale(testo, domanda)
            if totale is None or "valore_contratto:" in testo or re.search(r"\b(?:solo il sito|il sito da solo|senza (?:il )?dominio)\b",domanda):
                return "Signore, non trovo un totale unico e verificabile nel documento selezionato.", {}
            risposta = totale.euro()
            riferimento_riga = f"riga {totale.riga}"
        riferimento = f"{fonte} · {riferimento_riga}"
        if remoto:
            return f"{risposta} Fonte · {riferimento}", {}
        titolo = "Totale del documento"
        testo = f"{risposta}\n{nome} · {riferimento_riga}"
    elif remoto:
        return f"Signore, ho verificato «{fonte}». Il testo completo resta sul Mac.", {}
    elif _PRIVATO.search(testo):
        return "Signore, ho trovato dati riservati. Ho bloccato l’anteprima.", {}
    elif re.search(r"\b(?:parola per parola|integralmente|per intero)\b",domanda,re.I):
        risposta = testo[:3500] + (" Il resto è nel pannello." if 3500<len(testo)<=5500 else
                                     " Apra il file per il seguito." if len(testo)>5500 else "")
    elif re.search(r"\b(?:leggi\w*|legg[aio]|leggerm\w*|riassum\w*|sintetizz\w*|sintesi|riassunto)\b",domanda,re.I):
        from jarvis_vi import sintesi
        risposta = testo = sintesi.documento(testo,fonte)
    else:
        risposta = f"Signore, ho aperto «{nome}» nel pannello."
    dati = {
        "titolo": titolo,
        "area": candidato["area"],
        "percorso": str(relativo),
        "testo": testo[:5500],
        "estratto": len(testo) > 5500,
        "_consultazione": ("documento", str(radice)),
    }
    return risposta, {"pannello": "lettura", "dati_pannello": dati}
