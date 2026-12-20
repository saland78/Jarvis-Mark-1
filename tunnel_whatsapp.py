"""Tunnel gratuito limitato alla porta del ricevitore Meta. Nessuna chiave SSH dell'utente."""
import re
import subprocess
import threading
import time
from pathlib import Path
from queue import Queue, Empty
from urllib.parse import urlencode
from urllib.request import build_opener
from fornitori import _Diretto

_HOST = Path(__file__).resolve().with_name("localhost_run.pub")
_DOMINIO = re.compile(r"https://[a-z0-9-]{8,64}\.(?:app\.)?lhr\.life(?=\s|$)")


def apri(porta):
    # La chiave pubblica dell'host è verificabile su https://localhost.run/docs/security
    opzioni = [f'UserKnownHostsFile="{_HOST}"', "GlobalKnownHostsFile=/dev/null", "StrictHostKeyChecking=yes",
               "IdentitiesOnly=yes", "IdentityAgent=none", "IdentityFile=none", "BatchMode=yes",
               "ServerAliveInterval=20", "ServerAliveCountMax=3", "ConnectTimeout=10", "ExitOnForwardFailure=yes"]
    cmd = ["/usr/bin/ssh", "-F", "/dev/null", "-T", *(v for o in opzioni for v in ("-o", o)),
           "-R", f"80:127.0.0.1:{porta}", "nokey@localhost.run"]
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, errors="replace")
    indirizzi = Queue()

    def leggi():
        ultimo = None
        for linea in p.stdout:
            m = _DOMINIO.search(linea)
            if m and m[0] != ultimo:
                ultimo = m[0]
                indirizzi.put(ultimo + "/whatsapp")
        indirizzi.put(None)
    threading.Thread(target=leggi, daemon=True).start()
    return p, indirizzi


def verifica_url(url, verifica):
    query = urlencode({"hub.mode":"subscribe", "hub.verify_token":verifica, "hub.challenge":"71842"})
    with build_opener(_Diretto()).open(url + "?" + query, timeout=9) as r:
        if r.read(6) != b"71842":
            raise OSError("Il ricevitore non risponde")


def monitora(porta, verifica, collega, stop):
    processo, indirizzi = apri(porta)
    scadenza = time.monotonic() + 30
    url = None
    try:
        while not stop.is_set() and processo.poll() is None:
            try:
                nuovo = indirizzi.get(timeout=1)
            except Empty:
                if time.monotonic() < scadenza:
                    continue
                if not url:
                    raise TimeoutError
                verifica_url(url, verifica)
                scadenza = time.monotonic() + 150
                continue
            if not nuovo:
                return
            for i in range(3):
                if stop.is_set():
                    return
                try:
                    verifica_url(nuovo, verifica)
                    collega(nuovo)
                    break
                except OSError:
                    if i == 2:
                        raise
                    stop.wait(3)
            url = nuovo
            scadenza = time.monotonic() + 150
    finally:
        if processo.poll() is None:
            processo.terminate()
            try:
                processo.wait(timeout=2)
            except subprocess.TimeoutExpired:
                processo.kill()
                processo.wait()
