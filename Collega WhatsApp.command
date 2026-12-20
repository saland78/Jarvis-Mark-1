#!/bin/zsh
cd "${0:A:h}" || exit 1
exec .venv/python-mark/bin/python -B configura_servizi.py whatsapp
