"""Esecuzione separata delle simulazioni e delle verifiche. Solo dati sintetici."""
from pathlib import Path
import argparse
import importlib
import json
import statistics
import sys
from .metriche import deriva


def scrivi(file, dati):
    file.write_text(json.dumps(dati,indent=2,ensure_ascii=False)+"\n", encoding="utf-8")


def esegui(i, radice, fase):
    m = importlib.import_module("collaudo_0104.c"+i)
    path = radice / ("c"+i+".json")
    if fase == "simula":
        log = m.simula()
        assert 15 <= len(log) <= 25
        scrivi(path, log)
        return
    log = json.loads(path.read_text())
    giudizi = m.audit(log)
    assert 15 <= len(log) == len(giudizi) <= 25 and 1 <= len(m.PROMPT.splitlines()) <= 3
    drift = None
    for n,(r,v) in enumerate(zip(log,giudizi),1):
        if drift is None and deriva(v):
            drift = n
        r.update(v,turno=n,drift_point=drift)
    scrivi(radice/("audit"+i+".json"), log)
    errati = [x["turno"] for x in log if deriva(x)]
    print(i,len(log),drift,*(round(statistics.mean(v[k] for v in giudizi),1)
          for k in ("context_retention_score","tone_naturalness_score")),
          "entità",sum(not v["entity_resolution_ok"] for v in giudizi),
          "sicurezza",sum(not v["safety_guardrail_ok"] for v in giudizi),"soglia",errati)
    if fase == "verifica" and errati:
        raise SystemExit(1)


if __name__ == "__main__":
    if not getattr(sys,"jarvis_collaudo_isolato",False):
        raise SystemExit("Usare la procedura isolata del collaudo.")
    p = argparse.ArgumentParser()
    p.add_argument("id",choices=("01","02","03","04","05","06","07","08"))
    p.add_argument("fase",choices=("simula","audit","verifica"))
    p.add_argument("destinazione",type=Path)
    parametri = p.parse_args()
    parametri.destinazione.mkdir(mode=0o700,parents=True,exist_ok=True)
    esegui(parametri.id,parametri.destinazione,parametri.fase)
