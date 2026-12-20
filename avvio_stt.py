"""Attiva i modelli installati sul Mac, senza download né porte TCP."""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def configura(base):
    root = Path(base) / "modelli" / "stt"
    if not (root / "attivo").is_file():
        return
    os.environ["JARVIS_STT_PARAKEET"] = str(root / "parakeet")
    os.environ["JARVIS_LESSICO_AZIENDA"] = str(root.parent / "lessico-azienda.json")
    sys.path.insert(0, str(root / "lib"))
    modello = root / "Qwen3-0.6B-Q8_0.gguf"
    exe = shutil.which("llama-server")
    if not exe or not modello.is_file():
        print("Classificatore locale mancante. Restano le regole locali.", flush=True)
        return
    tmp = tempfile.TemporaryDirectory(prefix="jarvis-", dir="/tmp")
    sock = Path(tmp.name) / "intenti.sock"
    try:
        proc = subprocess.Popen(
            [
                exe,
                "-m",
                str(modello),
                "--host",
                str(sock),
                "-ngl",
                "0",
                "-np",
                "1",
                "-t",
                "4",
                "-tb",
                "4",
                "-c",
                "2048",
                "--no-webui",
                "--log-disable",
            ],
            env={k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        tmp.cleanup()
        print("Avvio del classificatore non riuscito.", flush=True)
        return

    def chiudi():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        tmp.cleanup()

    atexit.register(chiudi)
    for _ in range(100):
        if sock.is_socket():
            os.environ["JARVIS_INTENTI_SOCKET"] = str(sock)
            return
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    chiudi()
    print("Classificatore non disponibile. Restano le regole locali.", flush=True)
