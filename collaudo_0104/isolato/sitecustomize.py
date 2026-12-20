"""Interrompe l’accesso esterno di rete e l’esecuzione di app durante i dialoghi."""
import sys


def blocca(evento, argomenti):
    if evento in ("socket.connect","socket.sendto","subprocess.Popen","os.system","os.posix_spawn"):
        raise PermissionError("Operazione disabilitata durante il collaudo isolato")


sys.addaudithook(blocca)
sys.jarvis_collaudo_isolato=True
