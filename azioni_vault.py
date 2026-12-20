"""Comandi locali espliciti. Nessun comando da testo recuperato, nessuna consegna esterna."""

import re
import secrets
from pathlib import Path

import archivio_locale
import fonti_vault as f
import lingua_jarvis
import note_obsidian
import registro_vault as reg

_DOVE = r"(?:nel(?: mio)? (?:vault|second brain)|in obsidian|nella banca dati)"
_PATTERNS = {
    "cartella": r"crea (?:una |la )?cartella (.+?) " + _DOVE,
    "nota": r"(crea|aggiorna|modifica) (?:(?:una|la|il|un) )?(?:nota|file|documento) (.+?) "
    + _DOVE
    + r"\s*[,.:]?\s+(?:con (?:il )?testo|testo|con contenuto)\s*[:.]?\s*(.+)",
    "bozza": r"salva (?:l['’]ultima |la |questa )?(?:bozza|mail|email|preventivo) "
    + _DOVE
    + r" (?:come|con nome) (.+)",
    "appunto": r"(?:appunta|salva un appunto|prendi nota) " + _DOVE + r"[,:]? +(.+)",
    "compito": r"(?:crea|aggiungi) (?:un |il )?compito " + _DOVE + r"[,:]? +(.+)",
    "operazioni": r"(?:mostrami |elenca )?(?:le )?operazioni " + _DOVE,
    "compiti": r"(?:mostrami |elenca )?(?:i )?compiti " + _DOVE,
    "cerca": r"cerca (?:fra|tra|nei) (?:i )?(?:miei )?(?:appunti|file creati|documenti creati) (.+)",
    "controllo": r"(?:avvia|esegui) (?:il )?controllo del (?:vault|second brain)",
    "annulla": r"annulla operazione (JV-[A-Z]{8})",
}
_PATTERN = {k: re.compile(v, re.I | re.S) for k, v in _PATTERNS.items()}


def analizza(q):
    q = lingua_jarvis.senza_saluto(q).strip().rstrip(".")
    lettura = q.rstrip("?").strip()
    if m := re.fullmatch(
        r"(?:(?:che )?cosa (?:dice|contiene)|puoi (?:leggermi|leggere|aprire|mostrarmi)|leggi|leggimi|mostrami|apri) (?:la |il )?(nota|file|cartella|documento) (.+?)(?: "
        + _DOVE
        + r")?",
        lettura,
        re.I,
    ):
        return "leggi", m.groups()
    if m := re.fullmatch(r"cerca (.+?) " + _DOVE, lettura, re.I):
        return "leggi", ("nota", m[1])
    for tipo, regex in _PATTERN.items():
        if m := regex.fullmatch(q):
            return tipo, m.groups()
    return None


def esegui(root, db, canale, azione, dati):
    tipo, args = azione
    if tipo == "annulla":
        if canale != "Mac":
            raise ValueError("Annullamento disponibile sul Mac.")
        return reg.annulla(root, db, args[0].upper())
    if tipo == "operazioni":
        return reg.elenco(root, db)
    if tipo == "controllo":
        nomi = reg.elenco(root, db, "tutte")
        anomalie = []
        for nome in nomi:
            try:
                p = reg.percorso(nome, True)
                with reg.directory(root, p.parts[:-1]) as fd:
                    import os
                    import stat

                    if stat.S_ISLNK(os.stat(p.name, dir_fd=fd, follow_symlinks=False).st_mode):
                        anomalie.append(nome)
            except (OSError, ValueError):
                anomalie.append(nome)
        return (
            f"Controllo completato. {len(nomi)} percorsi creati da Jarvis, {len(anomalie)} anomalie. "
            + " ".join(anomalie[:6])
        )
    if tipo in ("compiti", "cerca"):
        keys = f.termini(args[0]) if args else set()
        righe = []
        for nome in reg.elenco(root, db, "compito" if tipo == "compiti" else "tutte"):
            try:
                testo = reg.leggi(root, db, reg.percorso(nome))
                if not keys or keys & f.termini(nome + " " + testo):
                    righe.append(nome + " · " + testo[:300])
                if len(righe) == 8:
                    break
            except (OSError, ValueError):
                continue
        return "\n".join(righe) or "Nessun risultato nel registro."
    if tipo == "leggi":
        cartella = args[0].lower() == "cartella"
        p = reg.percorso(args[1], cartella)
        nomi = reg.elenco(root, db, "tutte")
        opzioni = [
            n
            for n in nomi
            if f.norm(n) == f.norm(str(p)) or len(p.parts) == 1 and f.norm(Path(n).name) == f.norm(p.name)
        ]
        if len(opzioni) > 1:
            return "Più corrispondenze. Indichi il percorso. " + ", ".join(opzioni[:4])
        if not opzioni:
            return None
        p = Path(opzioni[0])
        if cartella:
            return str(p) + "\n" + "\n".join(f"{n.name}" for n, _ in f._figli(root, p)[:50])
        return str(p) + "\n" + reg.leggi(root, db, p)
    if tipo == "cartella":
        return reg.scrivi(root, db, canale, reg.percorso(args[0], True), tipo)
    if tipo == "nota":
        return reg.scrivi(
            root, db, canale, reg.percorso(args[1]), tipo, args[2], args[0].lower() != "crea"
        )
    if tipo == "bozza":
        corpo = (dati.get("_filo") or {}).get("bozza")
        if not corpo:
            raise ValueError("Riprenda prima la bozza da salvare in questo canale.")
        return reg.scrivi(root, db, canale, reg.percorso(args[0]), tipo, corpo)
    testo = ("- [ ] " if tipo == "compito" else "") + args[0]
    base = "outputs/" if note_obsidian.attivo(root) else ""
    return reg.scrivi(
        root, db, canale, reg.percorso(base + "Jarvis " + tipo + " " + secrets.token_hex(4)), tipo, testo
    )


def gestisci(env, db, q, dati):
    intera=re.search(r"(?i)\s+(?:parola per parola|integralmente|per intero)[.!?]?$",q)
    origine=q[:intera.start()] if intera and re.match(r"(?i)^(?:leggi|puoi leggermi)",lingua_jarvis.senza_saluto(q)) else q
    if env.get("JARVIS_BANCA_PRIORITARIA") != "1" or not (azione := analizza(origine)):
        return
    wa = dati.get("canale") == "whatsapp"
    attendibile = (
        dati.get("_ingresso_verificato") is True and dati.get("_profilo_wa")
        if wa
        else dati.get("locale") is True
    )
    lettura = azione[0] == "leggi"
    if lettura and not attendibile:
        return
    if (
        not attendibile
        or (not lettura and q.strip().endswith("?"))
        or re.search(
            r"(?i)\b(?:invia|manda|paga|pubblica|elimina|spedisci|cancella|esegui il comando)\b", q
        )
    ):
        return "Signore, non ho scritto nulla. Mi serve un comando singolo da un canale autorizzato.", {}
    try:
        testo = esegui(f.radice(env), db, "WhatsApp" if wa else "Mac", azione, dati)
        if testo is None:
            return
        if (lettura and not wa and origine==q and azione[1][0].lower()!="cartella" and "\n" in testo
                and re.search(r"(?i)\b(?:leggi\w*|leggermi|leggere)\b",q)):
            from jarvis_vi import sintesi
            nome,corpo=testo.split("\n",1)
            testo=sintesi.documento(corpo,nome)
        dati["_consulta"] = True
        return testo, {
            "pannello": "lettura",
            "dati_pannello": {"titolo": "Operazioni nel vault", "testo": testo},
            "operazione_vault": azione[0],
        }
    except (*archivio_locale.ERRORI, ValueError) as e:
        if lettura:
            return "Signore, lettura interrotta. " + f.errore(e), {}
        return "Signore, non ho scritto nulla. " + f.errore(e), {}
