"""Operazioni macOS locali selezionate esplicitamente. Nessun comando di shell generato."""
import platform
import re
import subprocess
from pathlib import Path

import aree_lettura
import azioni_file
import diagnostica
import esperienza_locale
import lessico_comandi

_APP = {"calcolatrice": "Calculator", "calendario": "Calendar", "note": "Notes", "anteprima": "Preview",
        "textedit": "TextEdit", "editor di testo": "TextEdit", "monitoraggio attività": "Utilities/Activity Monitor",
        "impostazioni di sistema": "System Settings"}
_CONFERME = {"confermo la scrittura", "confermo scrittura", "annulla la scrittura", "annulla scrittura"}


_ESPERIENZA = re.compile(
    r"(?:(?:dimmi|mostrami|mi dici) )?(?:(?:che )?cosa hai (?:imparato|appreso)|"
    r"cos hai (?:imparato|appreso)|che hai imparato|quali errori hai fatto)(?: finora| oggi| dagli errori)?"
    r"|mostrami (?:gli errori|le procedure)|mostra (?:l )?esperienza locale"
)
_ASSENSO = re.compile(
    r"(?:(?:s[iì]|ok|okay|va bene|certo|perfetto|bene|d accordo|esatto|assolutamente) ){0,3}"
    r"(?:s[iì]|ok|okay|certo|perfetto|esatto|d accordo|va (?:bene|benissimo)(?: cos[iì])?|"
    r"per me va bene|tutto (?:ok|giusto|corretto)|conferm[oa](?: (?:la )?(?:scrittura|modifica|creazione|operazione|tutto))?|"
    r"procedi|si procede|vai(?: avanti)?|continua|fall[oa]|esegui|salva(?:lo|la)?|crea(?:lo|la)|"
    r"approvo|autorizzo|applica(?:lo|la)?|puoi (?:procedere|salvare|farlo|crearl[oa])|"
    r"salva (?:il file|il documento|le modifiche)|crea (?:il file|la cartella))"
    r"(?: pure| adesso| ora)?(?: per favore| grazie)?"
)
_RIFIUTO = re.compile(r"(?:no(?: grazie)?|(?:no )?(?:annulla(?: tutto| la scrittura| scrittura)?|"
                      r"lascia (?:stare|perdere)|non (?:salvare|procedere|confermo|farlo)|fermati|scarta(?: tutto)?))")


def risposta_anteprima(messaggio, comando, dati):
    """Valuta solo la risposta integrale alla proposta di questa scheda."""
    esplicita = comando in _CONFERME
    if not dati.get("anteprima") and not esplicita:
        return None
    if not re.fullmatch(r"[\w\s,.'’!]+", messaggio) or "?" in messaggio:
        return None
    if _RIFIUTO.fullmatch(comando):
        return False
    if not _ASSENSO.fullmatch(comando):
        return None
    if not esplicita and any(dati.get(k) for k in ("promozione_id", "proposta_progetto_id", "lettura_id")):
        return None
    return True


def comando_file(messaggio, comando):
    return (comando in _CONFERME or azioni_file._APERTURA.match(messaggio)
            or azioni_file._COMANDO.fullmatch(messaggio))


def _analisi():
    import psutil
    cpu = psutil.cpu_percent(interval=0.25)
    ram = psutil.virtual_memory()
    disco = psutil.disk_usage(str(Path.home()))
    dati = [f"macOS {platform.mac_ver()[0]} · {platform.machine()}",
            f"CPU {cpu}% · RAM {ram.percent}% · Disco libero {disco.free / 2**30:.1f} GiB"]
    processi = [(p.info["memory_info"].rss, p.info["name"]) for p in psutil.process_iter(["name", "memory_info"])
                if p.info["memory_info"] and p.info["name"]]
    dati += ["\nProcessi per memoria residente"] + [
        f"{nome} · {rss / 2**20:.0f} MiB" for rss, nome in sorted(processi, reverse=True)[:8]]
    try:
        batteria = psutil.sensors_battery()
    except (OSError, AttributeError):
        batteria = None
    if batteria:
        dati.append(f"Batteria {batteria.percent:.0f}%")
    rete = psutil.net_io_counters()
    if rete:
        dati.append(f"Rete cumulativa · ricevuti {rete.bytes_recv / 2**20:.0f} MiB · inviati {rete.bytes_sent / 2**20:.0f} MiB")
    consiglio = ("Lo spazio libero è sotto il dieci per cento." if disco.percent >= 90 else
                 "Verifichi i processi in cima all’elenco." if ram.percent >= 90 or cpu >= 90 else
                 "Ho elencato i processi che occupano più memoria.")
    return dati[1] + ". " + consiglio, {"pannello": "lettura",
            "dati_pannello": {"titolo": "Stato del Mac", "testo": "\n".join(dati)}}


def _mac(comando, env):
    if re.fullmatch(r"(?:(?:analizza|controlla|esamina) (?:il )?(?:mio )?(?:mac|computer|pc)|"
                    r"(?:diagnostica|stato|analisi) (?:del )?(?:mio )?mac|come sta il (?:mio )?mac|"
                    r"(?:mostrami|elenca) i processi(?: attivi)?|quanto spazio libero ho)", comando):
        return _analisi()
    app = re.fullmatch(r"(?:apri|avvia) (?:la |il |l )?(.+)", comando)
    cartella = re.fullmatch(r"(?:mostra(?:mi)?|apri) (?:la cartella )?(.+) (?:nel |in )finder", comando)
    if cartella:
        area = aree_lettura.stato(cartella[1], env)
        if area.codice not in ("ok", "vuota"):
            return area.messaggio, {}
        percorso = area.percorso
    elif app and app[1] in _APP:
        percorso = Path("/System/Applications") / (_APP[app[1]] + ".app")
    else:
        return None
    if not percorso.exists():
        return "Non trovo l’applicazione o la cartella richiesta.", {}
    risultato = subprocess.run(["/usr/bin/open", str(percorso)], timeout=8, capture_output=True)
    return ("Ho chiesto al Mac di aprirla." if risultato.returncode == 0 else "macOS ha rifiutato l’apertura."), {}


def gestisci(messaggio, comando, dati, env, archivio, genera, copie):
    vocabolario = lessico_comandi.consulta(comando)
    if vocabolario:
        diagnostica.segna(intento="vocabolario", strumento="lessico locale")
        return vocabolario, {}
    if _ESPERIENZA.fullmatch(comando):
        diagnostica.segna(intento="esperienza", strumento="memoria operativa")
        return esperienza_locale.elenco(archivio)
    try:
        mac = _mac(comando, env)
    except (OSError, subprocess.SubprocessError, ImportError):
        return "Non riesco a completare il controllo sul Mac.", {}
    if mac:
        diagnostica.segna(intento="mac", strumento="gestione del Mac")
        return mac
    salva = risposta_anteprima(messaggio, comando, dati)
    ambigua = dati.get("anteprima") and (
        _ASSENSO.fullmatch(comando) or _RIFIUTO.fullmatch(comando) or
        (re.match(r"^(?:s[iì]|no|non|forse|aspetta|conferm[ao]|va bene|ok|procedi|salvalo|annulla)\b", comando)
         and not re.match(r"^(?:conferm[ao] (?:il )?codice|annulla la promozione)\b", comando)))
    if salva is None and (comando in _CONFERME or ambigua):
        diagnostica.segna(intento="chiarimento", strumento="documenti")
        return "Non ho salvato nulla. Mi serve un consenso chiaro per questa anteprima.", {"anteprima_in_attesa": True}
    try:
        if salva is not None:
            diagnostica.segna(intento="scrittura" if salva else "annullamento", strumento="documenti")
            tipo = azioni_file.conferma(dati.get("anteprima"), copie, esegui=salva)
            if salva:
                esperienza_locale.registra(archivio, "Scrittura " + tipo, "salvato")
            risposta = "Ho creato la cartella." if tipo == "cartella" else "Ho salvato il file sul Mac."
            return (risposta if salva else "Ho annullato la scrittura."), {"anteprima_chiusa": True}
        vault = aree_lettura.vault(env)
        lettura = azioni_file.consulta(messaggio, env.get("JARVIS_AREA_LETTURA"), vault)
        if lettura:
            diagnostica.segna(intento="lettura", strumento="documenti")
            esperienza_locale.registra(archivio, "Lettura documento", "riuscita")
            return lettura
        # Imperativo esplicito, solo nuovi Word con contenuto letterale.
        salva_nuovo = re.match(azioni_file._INIZIO + r"salva (?:(?:il|un) )?documento word ", messaggio, re.I)
        if salva_nuovo:
            messaggio = "crea il documento Word " + messaggio[salva_nuovo.end():]
            detto = azioni_file._DETTA_FILE.fullmatch(messaggio)
            if (not detto or not re.fullmatch(r"word [\w][\w ’'-]{0,90}", detto["nome"], re.I)
                    or not re.fullmatch(r"[\w][\w ’'-]{0,90}", detto["dir"] or "Documenti")
                    or re.search(r"\b(?:con|nei documenti|nella cartella|punto|in documenti)\b",
                                 detto["nome"] + " " + (detto["dir"] or ""), re.I)):
                return "Mi indichi il nome, la cartella e il testo del nuovo documento.", {}
        anteprima = azioni_file.proponi(messaggio, env.get("JARVIS_AREA_LAVORO"),
                    env.get("JARVIS_OBSIDIAN_VAULT") if env.get("JARVIS_SCRITTURA_VAULT") == "1" else None,
                    genera, protette=(Path(__file__).parent,), vault_lettura=vault)
        if anteprima:
            correzioni = dati.get("correzioni_voce", ())
            incerto = dati.get("dettato") is True and dati.get("concorde") is not True
            if (salva_nuovo and dati.get("locale") is True and not incerto and not correzioni
                    and not any(dati.get(k) for k in ("anteprima", "proposta_progetto_id", "promozione_id", "lettura_id"))
                    and anteprima["prima"] is None and anteprima["file"].lower().endswith(".docx")
                    and not re.search(r"\b(?:annulla|aspetta|confermo|fermati|non|anteprima)\b|[?]", messaggio, re.I)):
                diagnostica.segna(intento="scrittura", strumento="documenti")
                tipo = azioni_file.conferma(anteprima["id"], copie, esegui=True)
                esperienza_locale.registra(archivio, "Scrittura " + tipo, "creato")
                return "Ho salvato " + anteprima["file"] + ".", {"anteprima_chiusa": True}
            diagnostica.segna(intento="anteprima", strumento="documenti")
            avviso = "Verifichi il nome e il testo. " if salva_nuovo and incerto and not correzioni else ""
            if "formato Word" in correzioni:
                avviso += "Ho interpretato il formato come Word. "
            if "confermo finale" in correzioni:
                avviso += "Ho escluso «confermo» dal testo. "
            return avviso + f"Salvo {anteprima['file']}?", {
                "pannello": "file", "dati_pannello": anteprima}
    except (azioni_file.AzioneFile, OSError, UnicodeError) as err:
        diagnostica.segna(intento="documento", strumento="documenti", esito_strumento="rifiutato")
        testo = str(err) if isinstance(err, azioni_file.AzioneFile) else (
            "Non trovo la cartella indicata." if isinstance(err, FileNotFoundError) else
            "Documento non accessibile. Verifichi il formato, i permessi e i collegamenti.")
        return esperienza_locale.errore(archivio, "Documenti", testo), {"anteprima_chiusa": True}
