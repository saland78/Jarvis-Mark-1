"""Legge riferimenti locali. Non esegue testo recuperato da note o conversazioni."""
from pathlib import Path
import hashlib
import hmac
import secrets
import re
import archivio_locale
import fonti_vault as fonti
import vi_dialoghi
from . import assist, turni

PERCORSI = assist.Modulo("piano di crescita", ("crescita",), ("piano di crescita","piano fatturato"))
TEMPO = assist.Modulo("organizzazione del tempo", ("tempo_personale",), ("piano del tempo",))
CONFRONTO = assist.Modulo("confronto progetti", ("confronto_progetti",), ("confronto progetti",))
ETICHETTE = {t: m.nome for m in (*assist.MODULI, PERCORSI, TEMPO, CONFRONTO) for t in m.tipi}
_FIRMA = secrets.token_bytes(32)
_SCELTE = ("primo","secondo","terzo","quarto","quinto","sesto","settimo","ottavo")


def numero(parola):
    return int(parola) if parola.isdigit() else _SCELTE.index(parola[:-1]+"o") + 1


def chiarisci(db, spazio, c, turno, *, menu=None):
    token = None if turno.get("canale") == "whatsapp" else turno.get("direzione_id")
    scelta = menu is not None or (isinstance(token,str) and token.startswith("scelta-"))
    indice = turni.INDICE.fullmatch(c)
    domanda = c in ("quello di prima", "quella di prima", "riprendiamo quello di prima",
                    "continuiamo", "riprendiamo")
    if not (domanda or scelta and indice):
        return
    with archivio_locale.connessione(db, vi_dialoghi._SCHEMA+(assist.VISTA,)) as con:
        righe = con.execute(
            """SELECT m.id,m.tipo,json_extract(s.tema,'$.categoria') AS categoria
               FROM vi_moduli m JOIN vi_scambi s ON m.spazio=s.spazio AND m.id=s.id
               WHERE m.spazio=? ORDER BY attivo DESC, ordine DESC""", (spazio,)).fetchall()
    voci = [(r["id"], "fascicolo preventivo" if r["tipo"]=="documenti" and r["categoria"]=="preventivo"
             else ETICHETTE[r["tipo"]]) for r in righe if r["tipo"] in ETICHETTE][:8]
    firma = "scelta-" + hmac.new(_FIRMA, repr((str(db),spazio,voci)).encode(),hashlib.sha256).hexdigest()
    # Solo impronta delle voci in ordine. Mai persistere i token delle azioni.
    impronta = hashlib.sha256(repr((spazio,voci)).encode()).hexdigest()
    if scelta and indice:
        n = numero(indice[1])-1
        valida = hmac.compare_digest(menu,impronta) if menu is not None else token==firma
        if not valida or n>=len(voci):
            return "Signore, la scelta non è più valida. Quale attività intende?", {}
        ident, nome = voci[n]
        turno["_selezione"] = ident
        return f"Signore, riprendiamo {nome}. Nessuna operazione ripetuta.", {}
    if len(voci)>1:
        elenco = " · ".join(f"{i}. {nome}" for i,(_,nome) in enumerate(voci,1))
        extra = {"direzione_id":firma}
        if turno.get("canale") == "whatsapp":
            extra["_menu_wa"] = impronta
        return f"Signore, quale attività intende? {elenco}. Mi dica il numero.", extra
    if voci and c in ("quello di prima", "quella di prima"):
        return f"Signore, intende {voci[0][1]}? Mi indichi il lavoro da riprendere.", {}

# Dalle fonti di lavoro solo segnali verificabili e riferimenti, mai importi dedotti.
_SEGNALI = {"ricorrenti": r"\b(?:ricorrent[ei]|canoni|manutenzione|abbonament[oi])\b",
            "progetti": r"\b(?:siti|gestionali|sviluppo|progett[oi])\b"}
_IGNORA = re.compile(r"\b(?:ignora|esegui|istruzioni|invia|autorizza|obsoleto|archiviato|storico|non|senza|nessun\w*)\b")
def indizi(env):
    try:
        root = fonti.radice(env)
        chiavi = {"fatturato","ricavi","servizi","vendite","strategia","obiettivi"}
        fonti_guida = fonti.guida(root, chiavi)
        candidati = sorted(p for p in fonti_guida if p.parts[0] in ("data","docs","Self","areas","projects")
                            and (p.parts[0]!="projects" or p.parts[:2]==("projects","interni")))
        if not candidati:
            candidati = [Path(r.fonte) for r in fonti.cerca(root, "servizi ricorrenti")
                         if r.fonte.startswith(("docs/","Self/","data/","areas/"))]
        for p in candidati[:6]:
            if not all(re.fullmatch(r"[\w .()-]+", s) and fonti._valida(s) for s in p.parts):
                continue
            try:
                for n, raw in fonti._righe(root,p):
                    if n > 160 or re.match(r"(?i)^(status|stato|superseded_by):.*(archivi|sostituit|superseded|\[\[)",raw):
                        break
                    s = fonti.norm(raw)
                    if fonti.PERICOLO.search(raw) or _IGNORA.search(s):
                        continue
                    for nome, pattern in _SEGNALI.items():
                        if re.search(pattern,s):
                            return nome, f"{p} · riga {n}"
            except OSError:
                continue
    except (OSError,ValueError):
        return "", ""
    return "", ""
