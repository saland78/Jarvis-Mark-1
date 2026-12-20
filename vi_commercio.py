"""Indicatori commerciali con basi di calcolo esplicite, senza stime di vendita."""

import re
from collections import Counter, defaultdict
from statistics import median

import crm
from archivio_locale import connessione
from vi_correzioni import mostra

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS vi_andamento (
        giorno TEXT PRIMARY KEY, inviate INTEGER, accettate INTEGER, perse INTEGER, schede INTEGER)""",
)


def classifica(c):
    fase = c["fase"]
    if fase in ("persa", "esclusa"):
        return fase
    eventi = sorted(c.get("attivita", ()), key=lambda x: x["data"], reverse=True)
    for e in eventi:
        if e["esito"] in ("preventivo accettato", "rifiuto", "preventivo inviato"):
            return {"preventivo accettato": "accettata", "rifiuto": "persa", "preventivo inviato": "inviata"}[
                e["esito"]
            ]
    if c.get("firmato") and fase in ("cliente", "conclusa"):
        return "accettata"
    if fase == "preventivo inviato":
        return "inviata"
    return fase


def ritardi(c):
    """Primo riscontro in uscita dopo una sequenza in ingresso. Singola casella."""
    attesa = {}
    for s in sorted(c.get("scambi", ()), key=lambda s: s["istante"]):
        if s["criterio"] != "indirizzo":
            continue
        u = s["casella"]
        if s["tipo"] == "ricevuta":
            attesa.setdefault(u, s["istante"])
        elif s["tipo"] == "inviata" and u in attesa:
            yield (s["istante"] - attesa.pop(u)) / 3600


def andamento(db, q, salva=False):
    """Una fotografia per giornata, senza nomi o email. Non sommare fotografie fra loro."""
    if q.get("problemi"):
        return "Confronto sospeso finché tutte le schede non sono leggibili."
    esiti = Counter(classifica(c) for c in q["contatti"])
    attuali = (esiti["inviata"], esiti["accettata"], esiti["persa"], len(q["contatti"]))
    with connessione(db, _SCHEMA) as con:
        prima = con.execute(
            """SELECT giorno,inviate,accettate,perse,schede FROM vi_andamento
            WHERE giorno<? ORDER BY giorno DESC LIMIT 1""",
            (q["giorno"],),
        ).fetchone()
        if salva:
            con.execute("INSERT OR REPLACE INTO vi_andamento VALUES(?,?,?,?,?)", (q["giorno"], *attuali))
    if not prima:
        return "Manca ancora una giornata precedente per confrontare gli esiti."
    etichette = ("in attesa", "accettate", "perse", "schede")
    variazioni = [
        f"{label} {val - base:+d}" for label, val, base in zip(etichette, attuali, prima[1:]) if val != base
    ]
    return (
        f"Rispetto al {prima[0]} · "
        + (", ".join(variazioni) or "nessuna variazione nei totali")
        + ". Variazioni di stato, incluse eventuali rettifiche."
    )


def analizza(q):
    esiti = Counter()
    gruppi = defaultdict(Counter)
    intervalli = []
    redditi = []
    offerte = []
    prossime = []
    for c in q["contatti"]:
        esito = classifica(c)
        esiti[esito] += 1
        if esito == "esclusa":
            continue
        nome = c["nome"]
        for ambito in ("canale", "settore"):
            gruppi[(ambito, c.get(ambito) or "non indicato")][esito] += 1
        intervalli.extend(ritardi(c))
        if esito in ("inviata", "accettata", "persa"):
            offerte.append(nome + " · " + esito + " · " + c.get("stato_fonte", ""))
        if esito != "persa" and c["fase"] != "conclusa" and c.get("azione"):
            prossime.append((c.get("data") or "senza data", nome, c["azione"]))
        for j in c.get("lavori", []):
            if j.get("resa") is not None:
                redditi.append(
                    f"{nome} · {j['nome']} · {j['tipo']} {j['resa']} €/ora · "
                    + (", ".join(j["allarmi"]) or "nessun allarme")
                )
    n = esiti["persa"] + esiti["accettata"]
    frase = (
        f"Offerte in attesa, {esiti['inviata']}. Trattative perse, {esiti['persa']}. "
        f"Accettazioni documentate, {esiti['accettata']}."
    )
    dettagli = [
        frase,
        "Una classificazione per scheda. Contano firma registrata, fase esplicita o ultimo evento commerciale. "
        "Essere cliente o aver saldato non prova l’accettazione di uno specifico preventivo.",
    ]
    if n:
        dettagli.append(
            f"Esiti noti · {esiti['accettata']} su {n} positivi ({100 * esiti['accettata'] / n:.0f}%). "
            "Dato descrittivo, escluse le trattative ancora in corso."
        )
    dettagli += ["\nEsiti documentati", *offerte, "\nPer canale e settore"]
    for (tipo, val), g in sorted(gruppi.items()):
        dettagli.append(
            f"{tipo} · {val} · {sum(g.values())} schede, {g['accettata']} accettate, "
            f"{g['persa']} perse, {g['inviata']} inviate in attesa"
        )
    dettagli += ["\nTempi di risposta"]
    if intervalli:
        dettagli.append(
            f"Mediana {median(intervalli):.1f} ore su {len(intervalli)} intervalli. "
            "Ultimi 12 scambi per scheda, solo indirizzi diretti nella stessa casella. "
            "La successione temporale non prova che si tratti della stessa conversazione."
        )
    else:
        dettagli.append("Mancano coppie di messaggi diretti confrontabili.")
    if q["posta"]["stato"] != "ok":
        dettagli.append("Copertura della posta incompleta.")
    soglia = q["opzioni"].get("soglia")
    dettagli += [
        "\nRedditività dopo costi diretti" + (f" · soglia {soglia:g} €/ora" if soglia is not None else "")
    ]
    dettagli += redditi or [
        "Nessuna commessa con compenso, costi e durata sufficienti. Registrare anche le ore effettive."
    ]
    dettagli += [
        "\nPriorità interne",
        *(f"{d} · {nome} · {azione}" for d, nome, azione in sorted(prossime)[:8]),
    ]
    if esiti["persa"]:
        dettagli.append(
            "Separare i mancati riscontri dai rifiuti motivati prima di cambiare prezzi o proposta."
        )
    if n < 10:
        dettagli.append(
            "Pochi esiti registrati. Evitare previsioni di conversione o confronti causali fra settori."
        )
    if q.get("problemi"):
        dettagli.append("Una o più schede non sono leggibili.")
    return frase, "\n".join(dettagli)


def gestisci(c, env, reale, remoto):
    opportunita = re.search(
        r"\b(?:opportunità|opportunita|trattative|offerte) (?:commerciali )?(?:ancora |sono ancora |sono )?aperte\b",
        c,
    )
    if not opportunita and not re.fullmatch(
        r"(?:fammi |mostrami |dammi |fai |come va |analizza )?(?:un |una |l |la |il )?"
        r"(?:analisi commerciale|intelligenza commerciale|andamento commerciale|rapporto commerciale|"
        r"bilancio commerciale|opportunità commerciali|come vanno le vendite|prestazioni commerciali|"
        r"analizza le vendite|cosa hai imparato dalle vendite|analizza il crm|analisi delle vendite|analisi del crm)(?: di oggi)?",
        c,
    ):
        return None
    if re.search(r"\b(?:manda|invia|contatta|spedisci|scrivi)\b", c):
        return "Signore, nessun invio. Posso mostrarle l’analisi commerciale.", {}
    q = crm.quadro(env, reale=reale)
    frase, testo = analizza(q)
    if not remoto:
        testo += "\n\n" + andamento(env["JARVIS_MARK_III_CRONOLOGIA"], q)
    if opportunita or c == "opportunità commerciali":
        voci = [
            x
            for x in q["contatti"]
            if x["fase"] in ("in attesa", "opportunità", "in trattativa", "preventivo inviato")
            and classifica(x) not in ("accettata", "persa")
            and "scaduta" not in x["stato_fonte"].lower()
        ]
        frase = f"Trattative aperte, comprese le richieste da qualificare, {len(voci)}."
        testo = (
            "\n\n".join(f"{x['nome']} · {x['fase']}\n{x['stato_fonte']}\n{x['azione']}" for x in voci)
            or "Nessuna trattativa aperta."
        )
    if remoto:
        return "Signore, " + frase + " Dettagli sul Mac.", {}
    return mostra("Mark · Direzione commerciale", frase, testo)
