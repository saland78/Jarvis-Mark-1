#!/bin/zsh
set -e
cd -- "${0:A:h}"
exec "${JARVIS_PYTHON:-.venv/python-mark/bin/python}" -B configura_servizi.py motori
