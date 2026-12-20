"""Confronto offline. Il processo di trascrizione riceve solo audio, motore e prompt aziendale."""

import argparse
import collections
import hashlib
import json
import os
import re
import resource
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave
from pathlib import Path


def parole(testo):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", testo).casefold())


def distanza(a, b):
    v = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        nuova = [i]
        for j, y in enumerate(b, 1):
            nuova.append(min(v[j] + 1, nuova[-1] + 1, v[j - 1] + (x != y)))
        v = nuova
    return v[-1]


def punteggi(righe):
    errori = n = ok = tot = intenti = 0
    tempi = []
    completi = 0
    for r in righe:
        a, b = parole(r["testo"]), parole(r["trascritto"])
        n += len(a)
        errori += distanza(a, b)
        chiavi = collections.Counter(parole(" ".join(r["chiavi"])))
        ok += sum((chiavi & collections.Counter(b)).values())
        completi += bool(chiavi) and not (chiavi - collections.Counter(b))
        tot += sum(chiavi.values())
        intenti += r["intento"] == r["capito"]
        tempi.append(r["ms"])
    if not n or not tot:
        raise ValueError("Campioni o riferimenti mancanti")
    return dict(
        n=len(righe),
        casi_completi=completi,
        errori=errori,
        parole=n,
        wer=round(100 * errori / n, 2),
        chiavi=ok,
        totale=tot,
        intenti=intenti,
        mediana_ms=round(statistics.median(tempi)),
        media_ms=round(statistics.mean(tempi)),
        picco_mib=max(r["mib"] for r in righe),
        risposta_ms=round(statistics.median(r["ms"] + r["router_ms"] for r in righe)),
    )


def tipo(b):
    return "audio/ogg" if b.startswith(b"OggS") else "audio/mp4" if b[4:8] == b"ftyp" else "audio/webm"


def pcm(b):
    limite = 180  # Stesso limite dei vocali remoti. Non misurare una frase tagliata.
    campione = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "pipe",
            "-i",
            "pipe:0",
            "-t",
            str(limite + 1),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=b,
        check=True,
        capture_output=True,
        timeout=12,
    ).stdout
    if len(campione)>limite*32000:
        raise ValueError("Campione oltre tre minuti, impossibile confrontarlo integralmente.")
    return campione


def whisper(audio, modello, prompt):
    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
        with wave.open(tmp, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            w.writeframes(audio)
        tmp.flush()
        args = [
            "whisper-cli",
            "-m",
            str(modello),
            "-l",
            "it",
            "-t",
            "8",
            "-bs",
            "1",
            "-bo",
            "1",
            "-nf",
            "-ac",
            "768" if len(audio) <= 384000 else "1500",
            "-nt",
            "-np",
            "-f",
            tmp.name,
        ]
        if prompt:
            args.extend(["--prompt", prompt])
        r = subprocess.run(args, capture_output=True, check=True, timeout=100)
        return " ".join(r.stdout.decode().split())


def crea_motore(nome, modello, prompt):
    if nome == "vosk":
        import dettatura_locale

        return lambda b: dettatura_locale.trascrivi(b, tipo(b))
    if nome == "whatsapp":
        from unittest.mock import patch

        import ricezione_whatsapp as wa

        def canale(b):
            if tipo(b) != "audio/ogg":
                raise ValueError("Canale WhatsApp solo su Ogg")
            with patch.object(wa.wa, "scarica_vocale", return_value=b):
                return wa.trascrivi({"type": "audio", "audio": {}}, {})

        return canale
    if nome == "parakeet":
        if prompt:
            import motore_stt

            os.environ["JARVIS_STT_PARAKEET"] = str(modello)
            return lambda b: motore_stt.riconosci(pcm(b))
        from functools import lru_cache

        import numpy as np
        import sherpa_onnx

        @lru_cache(maxsize=1)
        def rete():
            return sherpa_onnx.OfflineRecognizer.from_transducer(
                tokens=str(modello / "tokens.txt"),
                encoder=str(modello / "encoder.int8.onnx"),
                decoder=str(modello / "decoder.int8.onnx"),
                joiner=str(modello / "joiner.int8.onnx"),
                model_type="nemo_transducer",
                num_threads=8,
                decoding_method="greedy_search",
                provider="cpu",
            )

        def trascrivi(b):
            r = rete()
            s = r.create_stream()
            s.accept_waveform(16000, np.frombuffer(pcm(b), dtype="<i2").astype(np.float32) / 32768.0)
            r.decode_stream(s)
            return s.result.text.strip()

        return trascrivi
    return lambda b: whisper(pcm(b), modello, prompt)


def memoria():
    return round(
        max(resource.getrusage(k).ru_maxrss for k in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
        / (1048576 if sys.platform == "darwin" else 1024)
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifesto", type=Path)
    parser.add_argument("uscita", type=Path)
    parser.add_argument("motore", choices=["vosk", "whatsapp", "parakeet", "whisper"])
    parser.add_argument("--modello", type=Path)
    parser.add_argument("--vocabolario", type=Path)
    parser.add_argument("--verifica", action="store_true")
    parser.add_argument("--router", action="store_true")
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if args.motore in ("whisper", "parakeet") and not args.modello:
        parser.error("Indicare --modello")
    for chiave in ("JARVIS_STT_PARAKEET", "JARVIS_LESSICO_AZIENDA"):
        os.environ.pop(chiave, None)
    os.umask(0o077)
    corpus = json.loads(args.manifesto.read_text())
    prompt = ""
    if args.vocabolario:
        os.environ["JARVIS_LESSICO_AZIENDA"] = str(args.vocabolario)
        import lessico_stt

        prompt = ", ".join(lessico_stt.termini())
        if not prompt:
            parser.error("Lessico vuoto o non valido")
    motore = crea_motore(args.motore, args.modello, prompt)
    righe = []
    for caso in corpus:
        b = (args.manifesto.parent / caso["audio"]).read_bytes()
        t = time.perf_counter()
        errore = ""
        try:
            testo = motore(b)
        except (ValueError, RuntimeError, subprocess.SubprocessError) as e:
            testo = ""
            errore = type(e).__name__
        ms = round((time.perf_counter() - t) * 1000)
        righe.append(
            dict(
                **caso,
                trascritto=testo,
                errore=errore,
                ms=ms,
                mib=memoria(),
                sha256=hashlib.sha256(b).hexdigest(),
            )
        )
        print(caso["audio"], ms, errore, flush=True)
    from banco_voce.riproduci import esegui

    correttore = None
    if args.router:
        import intenti_stt

        correttore = intenti_stt.interpreta
    for r in righe:
        r.update(esegui(r["trascritto"], correttore))
    validi = [r for r in righe if r["testo"]]
    report = punteggi(validi)
    report["campioni_unici"] = len({r["sha256"] for r in validi})
    args.uscita.write_text(json.dumps(dict(riepilogo=report, righe=righe), ensure_ascii=False, indent=2))
    print(report)
    if args.baseline:
        base = json.loads(args.baseline.read_text())["righe"]

        def impronte(dati):
            return [(r["sha256"], r["testo"], r["chiavi"], r["intento"]) for r in dati if r["testo"]]

        if impronte(base) != impronte(validi):
            parser.error("Audio o riferimenti diversi dalla baseline")
        prima = punteggi([r for r in base if r["testo"]])
        bozze = [r for r in validi if r["intento"] == "bozza"]
        if args.verifica and (
            report["campioni_unici"] < 40
            or report["errori"] * 2 > prima["errori"]
            or len(bozze) < 10
            or any(not r["azione"] or r["capito"] != "bozza" for r in bozze)
        ):
            raise SystemExit(1)
    if args.verifica and (
        report["casi_completi"] < 0.9 * report["n"]
        or report["chiavi"] < 0.9 * report["totale"]
        or report["intenti"] < report["n"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
