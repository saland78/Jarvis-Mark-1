"""Accesso locale di Mark al lettore nativo di Mail. Nessun servizio di rete."""
import base64
import json
import re
import socket
import subprocess
from pathlib import Path

SERVIZIO = "it.andreadesign.jarvis-mark.posta"
PRESA = Path.home() / "Library/Application Support/JarvisMark/posta.sock"
INDICE = "indice-mail"
ACCOUNT = "account-mail"


def _richiedi(op, **parametri):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as canale:
            canale.settimeout(20)
            canale.connect(str(PRESA))
            # macOS SOL_LOCAL, LOCAL_PEERPID. Verifica prima di inviare parametri.
            pid = canale.getsockopt(0, 2)
            job = subprocess.check_output(
                ["/bin/launchctl", "list", SERVIZIO], timeout=3,
                stderr=subprocess.DEVNULL, text=True)
            if pid <= 1 or f'"PID" = {pid};' not in job:
                raise PermissionError("Il lettore non è quello registrato da macOS.")
            canale.sendall(json.dumps({"op": op, **parametri}, ensure_ascii=False).encode())
            canale.shutdown(socket.SHUT_WR)
            with canale.makefile("rb") as f:
                dati = f.read(64 * 1024 * 1024 + 1)
            if not dati or len(dati) > 64 * 1024 * 1024:
                raise OSError("Risposta assente o troppo grande dal lettore di Mail.")
            esito = json.loads(dati)["esito"]
            if esito is None:
                raise OSError("Lettura locale di Mail non disponibile.")
            return esito
    except (ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise OSError("Lettore di Mail non disponibile.") from exc


def archivi():
    # La condizione C del lettore nativo viene serializzata come intero 0/1.
    stato = _richiedi("stato")
    if type(stato) not in (int, bool) or stato != 1:
        raise PermissionError("Autorizzare Jarvis Mark a leggere Mail nelle impostazioni del Mac.")
    return ACCOUNT, INDICE


class Righe(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return self


class Lettore:
    def execute(self, sql, parametri=()):
        # L'app confronta l'intera istruzione con le letture compilate.
        righe = _richiedi("lettura", sql=" ".join(sql.split()), args=list(parametri))
        return Righe(map(tuple, righe))


def originale(ident):
    if not re.fullmatch(r"[1-9][0-9]{0,17}", str(ident)):
        return b""
    return base64.b64decode(_richiedi("originale", id=int(ident)), validate=True)
