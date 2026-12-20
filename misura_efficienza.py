"""Misura quanto è veloce ed efficiente Jarvis, con il prompt e i servizi veri.

Uso dalla cartella del progetto:
    .venv/bin/python misura_efficienza.py                 # cervelli diretti, servizio, voce
    .venv/bin/python misura_efficienza.py --cervelli claude gemini --senza-servizio --senza-voce

Tre misure:
- cervelli: ogni cervello chiamato direttamente con server.contesto(""), come fa chiedi();
- servizio: domanda completa a /chat del servizio acceso (chi ha risposto si legge da server.log);
- voce: tempo al primo audio e tempo totale di /tts_stream per una frase.

I controlli sui testi (parole oltre il tetto, elenchi, "tu") sono solo un aiuto: i fatti inventati
non li vede nessun controllo automatico, le risposte vanno lette. Ogni chiamata ai cervelli costa
qualche centesimo di frazione; il servizio salva le domande nella sua cronologia.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import re
import statistics
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

CARTELLA = Path(__file__).resolve().parent
TETTO_PAROLE = 90  # lo stesso di JARVIS-MARK-2.md, "Quanto parli"
SERVIZIO = "http://127.0.0.1:8765"
DOMANDE = (
    "Che cos'è un preventivo forfettario, in due frasi?",
    "Dammi un consiglio per scrivere la bio di Instagram di un parrucchiere.",
    "Qual è la differenza tra SEO locale e SEO nazionale?",
    "Come posso organizzare meglio la mia mattinata di lavoro?",
    "Spiegami cos'è un certificato TLS in parole semplici.",
    "Come si calcola l'IVA al ventidue per cento su mille euro?",
)
FRASE_VOCE = "Buongiorno, Signore. Il preventivo è pronto: vuole che lo mandi al cliente?"
_ELENCO = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S", re.MULTILINE)
_TU = re.compile(r"\b(ti|te|tuo|tua|tuoi|tue|hai|puoi|vuoi|vedi|sai|devi)\b", re.IGNORECASE)
_CERVELLO = re.compile(r"^Risposto con (.+)$", re.MULTILINE)

Cervello = Callable[[str, list], "str | None"]


def riassunto(tempi: Iterable[float]) -> dict:
    """Mediana, novantesimo percentile (rango più vicino) e massimo, in secondi."""
    ordinati = sorted(tempi)
    if not ordinati:
        return {"mediana": None, "p90": None, "massimo": None}
    p90 = ordinati[math.ceil(0.9 * len(ordinati)) - 1]
    return {"mediana": round(statistics.median(ordinati), 2), "p90": round(p90, 2),
            "massimo": round(ordinati[-1], 2)}


def controlli(testo: str | None) -> dict:
    testo = testo or ""
    parole = len(testo.split())
    return {"parole": parole, "oltre_tetto": parole > TETTO_PAROLE, "elenchi": bool(_ELENCO.search(testo)),
            "forme_tu": [p.lower() for p in _TU.findall(testo)]}


def cervello_dal_log(righe: str) -> str | None:
    trovati = _CERVELLO.findall(righe)
    return trovati[-1].strip() if trovati else None


def misura_cervello(nome: str, funzione: Cervello, domande: Iterable[str], sistema: str) -> dict:
    esiti, tempi = [], []
    for domanda in domande:
        cronologia = [{"ruolo": "user", "testo": domanda}]
        log = io.StringIO()
        inizio = time.perf_counter()
        with contextlib.redirect_stdout(log):
            testo = funzione(sistema, cronologia)
        durata = time.perf_counter() - inizio
        if testo:
            tempi.append(durata)
        esiti.append({"domanda": domanda, "secondi": round(durata, 2), "testo": testo,
                      "log": log.getvalue().strip(), **controlli(testo)})
    risposte = sum(1 for e in esiti if e["testo"])
    return {"cervello": nome, "tempi": riassunto(tempi), "risposte": risposte,
            "mancate": len(esiti) - risposte, "esiti": esiti}


def _post(percorso: str, corpo: dict, attesa: float = 90) -> urllib.request.addinfourl:
    richiesta = urllib.request.Request(SERVIZIO + percorso, json.dumps(corpo).encode(),
                                       {"Content-Type": "application/json"})
    return urllib.request.urlopen(richiesta, timeout=attesa)


def misura_servizio(domande: Iterable[str], log: Path = CARTELLA / "server.log") -> dict:
    esiti, tempi = [], []
    for domanda in domande:
        prima = log.stat().st_size if log.exists() else 0
        inizio = time.perf_counter()
        try:
            with _post("/chat", {"message": domanda}) as r:
                testo = json.load(r).get("reply")
        except OSError as errore:
            testo = None
            print("Servizio:", type(errore).__name__, errore)
        durata = time.perf_counter() - inizio
        nuovo = ""
        if log.exists():
            with log.open("rb") as f:
                f.seek(prima)
                nuovo = f.read().decode("utf-8", errors="replace")
        if testo:
            tempi.append(durata)
        esiti.append({"domanda": domanda, "secondi": round(durata, 2), "testo": testo,
                      "cervello": cervello_dal_log(nuovo), **controlli(testo)})
    return {"tempi": riassunto(tempi), "risposte": len(tempi), "mancate": len(esiti) - len(tempi), "esiti": esiti}


def misura_voce(frase: str = FRASE_VOCE, ripetizioni: int = 3) -> dict:
    primi, totali, errori = [], [], []
    ora = datetime.now()
    for prova in range(1, ripetizioni + 1):
        # Una frase nuova a ogni prova: la stessa frase uscirebbe dalla cache della voce in zero secondi.
        testo = f"{frase} Prova {prova} delle {ora:%H} e {ora:%M}, secondo {ora:%S}."
        inizio = time.perf_counter()
        try:
            with _post("/tts_stream", {"text": testo}, attesa=60) as r:
                primo = r.read(4096)
                primi.append(time.perf_counter() - inizio)
                byte = len(primo) + len(r.read())
            totali.append(time.perf_counter() - inizio)
            if not byte:
                errori.append("audio vuoto")
        except OSError as errore:
            errori.append(f"{type(errore).__name__}: {errore}")
    return {"primo_audio": riassunto(primi), "totale": riassunto(totali), "errori": errori}


def _cervelli_disponibili() -> dict[str, Cervello]:
    import server

    return {
        "claude": lambda s, c: server.prova_claude(s, cronologia=c),
        "gemini": lambda s, c: server.prova_gemini(s, cronologia=c),
        "groq": lambda s, c: server.prova_groq(s, cronologia=c),
    }


def _stampa(rapporto: dict) -> None:
    for c in rapporto.get("cervelli", []):
        oltre = sum(e["oltre_tetto"] for e in c["esiti"])
        tu = sum(bool(e["forme_tu"]) for e in c["esiti"])
        print(f"{c['cervello']:>8}: {c['tempi']}  risposte {c['risposte']}/{c['risposte'] + c['mancate']}"
              f"  oltre {TETTO_PAROLE} parole {oltre}  possibili 'tu' {tu}")
    if "servizio" in rapporto:
        s = rapporto["servizio"]
        chi = sorted({e["cervello"] or "?" for e in s["esiti"]})
        print(f"servizio: {s['tempi']}  risposte {s['risposte']}/{s['risposte'] + s['mancate']}  cervelli {chi}")
    if "voce" in rapporto:
        v = rapporto["voce"]
        print(f"    voce: primo audio {v['primo_audio']}  totale {v['totale']}  errori {v['errori']}")


def main(argv: list[str] | None = None) -> dict:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cervelli", nargs="*", default=["claude", "gemini"])
    parser.add_argument("--senza-servizio", action="store_true")
    parser.add_argument("--senza-voce", action="store_true")
    parser.add_argument("--uscita", type=Path, default=None, help="file JSON del rapporto")
    args = parser.parse_args(argv)

    rapporto: dict = {"quando": datetime.now().isoformat(timespec="seconds"), "tetto_parole": TETTO_PAROLE}
    if args.cervelli:
        import server

        disponibili = _cervelli_disponibili()
        sistema = server.contesto("")
        rapporto["cervelli"] = [misura_cervello(n, disponibili[n], DOMANDE, sistema) for n in args.cervelli]
    if not args.senza_servizio:
        rapporto["servizio"] = misura_servizio(DOMANDE[:3])
    if not args.senza_voce:
        rapporto["voce"] = misura_voce()

    uscita = args.uscita or CARTELLA / ".misure" / f"efficienza-{datetime.now():%Y-%m-%d-%H%M}.json"
    uscita.parent.mkdir(parents=True, exist_ok=True)
    uscita.write_text(json.dumps(rapporto, ensure_ascii=False, indent=1), encoding="utf-8")
    _stampa(rapporto)
    print("Rapporto completo:", uscita)
    return rapporto


if __name__ == "__main__":
    main()
