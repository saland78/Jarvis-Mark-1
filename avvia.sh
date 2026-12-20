#!/bin/bash
# Avvia Jarvis nel Terminale. Apri l'indirizzo mostrato e premi Ctrl+C per spegnerlo.
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
[ -x .venv/bin/python ] && PY=.venv/bin/python
exec "$PY" avvia.py --senza-browser "$@"
