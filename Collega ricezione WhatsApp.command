#!/bin/zsh
set -eu
cd -- "${0:A:h}"
export PYTHONPATH="$PWD/.venv/mark-v"
exec .venv/python-mark/bin/python -B collega_ricezione.py
