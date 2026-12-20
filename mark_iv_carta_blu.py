"""Auto-correzione del solo report di prova, su una copia temporanea."""

import ast
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import ollama_locale

MASSIMO_TENTATIVI = 3
SANDBOX = Path("/usr/bin/sandbox-exec")
_ORIGINALE = 'sum(riga["interviste"] for riga in righe)'
_NODI = (ast.Expression, ast.Call, ast.Name, ast.Load, ast.Store, ast.GeneratorExp,
         ast.comprehension, ast.Subscript, ast.Constant)
_SEGRETI = re.compile(
    r"(?i)\b[\w-]*(?:api[_-]?key|token|password|secret|authorization)\b\s*[:=]\s*"
    r"(?:Bearer\s+)?(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_PROVA = """
assert type(totale([{"interviste": "2"}, {"interviste": "3"}])) is int
assert totale([{"interviste": "2"}, {"interviste": "3"}]) == 5
assert totale([]) == 0
assert totale([{"interviste": "0"}, {"interviste": "12"}]) == 12
print("4 verifiche superate sul report di Carta blu.")
"""


@dataclass(frozen=True)
class Esito:
    stato: str
    tentativi: int
    dettaglio: str
    modifica: str = ""
    originale: str = ""
    aggiornato: str = ""


def _espressione_provabile(testo):
    if not isinstance(testo, str) or not testo.strip() or len(testo) > 300:
        return None
    try:
        albero = ast.parse(testo.strip(), mode="eval")
    except (SyntaxError, ValueError):
        return None
    for nodo in ast.walk(albero):
        if not isinstance(nodo, _NODI):
            return None
        if isinstance(nodo, ast.Name) and nodo.id not in {"sum", "int", "riga", "righe"}:
            return None
        if isinstance(nodo, ast.Call) and (
            not isinstance(nodo.func, ast.Name) or nodo.func.id not in {"sum", "int"}
            or nodo.keywords or len(nodo.args) != 1
        ):
            return None
        if isinstance(nodo, ast.Constant) and nodo.value != "interviste":
            return None
    return ast.unparse(albero)


def _pulisci_errore(errore, cartella):
    testo = errore.replace(str(cartella), "[cartella di prova]").replace(str(Path.home()), "[cartella personale]")
    return _SEGRETI.sub("[dato riservato]", testo)[-1600:].strip()


def _politica(python):
    base = str(Path(sys.base_prefix).resolve())
    return "\n".join((
        "(version 1)", "(allow default)", "(deny network*)", "(deny appleevent-send)",
        "(deny file-write*)", f"(deny process-exec (require-not (literal {json.dumps(str(python))})))",
        f"(deny file-read* (require-all (subpath {json.dumps(str(Path.home()))})"
        f" (require-not (subpath {json.dumps(base)}))))",
    ))


def _esegui(cartella, file):
    python = Path(sys.executable).resolve()
    return subprocess.run(
        [str(SANDBOX), "-p", _politica(python), str(python), "-I", "-B", file.name],
        cwd=cartella, env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=5,
    )


def _sorgente(espressione):
    return f"def totale(righe):\n    return {espressione}\n"


def verifica_promossa(sorgente):
    righe = sorgente.decode("utf-8").splitlines()
    if (len(righe) != 2 or righe[0] != "def totale(righe):"
            or not righe[1].startswith("    return ")
            or not _espressione_provabile(righe[1][11:])):
        return False
    with tempfile.TemporaryDirectory(prefix="jarvis-carta-blu-verifica-") as directory:
        cartella = Path(directory).resolve()
        file = cartella / "verifica_report.py"
        file.write_bytes(sorgente + b"\n" + _PROVA.encode("utf-8"))
        return _esegui(cartella, file).returncode == 0


def impronta():
    return hashlib.sha256((_sorgente(_ORIGINALE) + _PROVA).encode()).hexdigest()


def prova(cartella, modello, annullato, avanza, *, soluzione=None):
    if not SANDBOX.is_file():
        return Esito("interrotto", 0, "L'isolamento macOS non è disponibile.")
    espressione = _espressione_provabile(soluzione) or _ORIGINALE
    file = cartella / "report_carta_blu.py"
    for tentativo in range(1, MASSIMO_TENTATIVI + 1):
        if annullato.is_set():
            return Esito("annullato", tentativo - 1, "Prova di Carta blu annullata.")
        file.write_text(_sorgente(espressione) + _PROVA, encoding="utf-8")
        avanza(tentativo)
        try:
            esito = _esegui(cartella, file)
        except (OSError, subprocess.TimeoutExpired) as errore:
            return Esito("interrotto", tentativo, f"Prova interrotta. {type(errore).__name__}.")
        if annullato.is_set():
            return Esito("annullato", tentativo, "Prova di Carta blu annullata.")
        if esito.returncode == 0:
            diff = "".join(difflib.unified_diff(
                _sorgente(_ORIGINALE).splitlines(keepends=True),
                _sorgente(espressione).splitlines(keepends=True),
                fromfile="report_carta_blu.py (originale dimostrativo)",
                tofile="report_carta_blu.py (copia collaudata)",
            ))
            return Esito("riuscito", tentativo, esito.stdout.strip(), diff, _sorgente(_ORIGINALE), _sorgente(espressione))
        errore = _pulisci_errore(esito.stderr, cartella)
        if tentativo == MASSIMO_TENTATIVI or esito.returncode < 0:
            return Esito("fallito", tentativo, errore or "Il report di prova non ha superato le verifiche.")
        proposta = ollama_locale.correggi_report_carta_blu(modello, espressione, errore)
        if annullato.is_set():
            return Esito("annullato", tentativo, "Prova di Carta blu annullata.")
        espressione = _espressione_provabile(proposta)
        if espressione is None:
            return Esito("fallito", tentativo, "Il modello locale non ha restituito una correzione ammessa.\n" + errore)
