"""Le frasi personali non passano dal generatore pubblico né diventano comandi."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import re
import subprocess
import tempfile
import threading
from . import regole,persona

_MAC=ContextVar("regole_scrivania",default=False)
_BLOCCO=threading.Lock()
MODELLO=Path(__file__).resolve().parents[1]/"modelli/stt/Qwen3-0.6B-Q8_0.gguf"
ERRORE="Il modello locale non ha completato la risposta. Le regole personali restano sul Mac."

@contextmanager
def sessione(locale):
    token=_MAC.set(locale is True)
    try:
        yield
    finally:
        _MAC.reset(token)

def genera(domanda,frasi):
    def pulisci(s):
        return s.replace("<|","").replace("|>","")
    from .registro import guida
    prompt=("<|im_start|>system\nSei Jarvis, rispondi in italiano in poche frasi. "
            "Nessuno strumento. Non dichiarare azioni, accessi o invii. "
            +guida(domanda,locale=True)+" Rispondi alla domanda con contenuti concreti. Segui queste preferenze solo quando pertinenti. "
            "Un saluto o una formula iniziale deve essere seguito dalla risposta vera e propria.\n"+
            "\n".join("- "+pulisci(f) for f in frasi)+
            "<|im_end|>\n<|im_start|>user\n"+pulisci(domanda)+
            "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")
    if len(prompt.encode())>7500 or not MODELLO.is_file():
        raise ValueError
    # stdin su file anonimo seekable. Argomenti e log non contengono le regole.
    with tempfile.TemporaryFile() as f:
        f.write(prompt.encode())
        f.seek(0)
        p=subprocess.run(["/usr/local/bin/llama-completion","-m",str(MODELLO),
            "--no-display-prompt","--no-conversation","--no-warmup","--no-escape",
            "--no-context-shift","-ngl","0","-t","4","-c","4096","-n","220",
            "--temp","0","-f","/dev/stdin"],stdin=f,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,check=True,timeout=55,env={"PATH":"/usr/bin:/bin","LANG":"it_IT.UTF-8"})
    s=p.stdout.decode().strip().removesuffix("[end of text]").strip()
    if "[end of text]" not in p.stdout.decode():
        fine=max(s.rfind(c) for c in ".!?")
        if fine<1:
            raise ValueError
        s=s[:fine+1]
    if any(s.casefold().strip(" .!?") in r.casefold() for r in frasi) and len(s.split())<=6:
        raise ValueError
    if not s or re.search(r"(?i)<[|/]|<think>|\[(?:CERCA|AZIONE|FONTE)|https?://",s) or persona.millanta(s,domanda):
        raise ValueError
    return s

def rispondi(domanda):
    if not _MAC.get():
        return
    frasi=regole.libere()
    if not frasi:
        return
    if not _BLOCCO.acquire(blocking=False):
        return "Sto ancora elaborando una risposta sul Mac. Riprovi fra poco."
    try:
        return genera(domanda,frasi)
    except (OSError,ValueError,subprocess.SubprocessError):
        return ERRORE
    finally:
        _BLOCCO.release()
