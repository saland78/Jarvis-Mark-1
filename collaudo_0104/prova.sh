#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
dest=$1
fase=$2
shift 2
if [ "$#" -eq 0 ]; then set -- 01 02 03 04 05 06 07 08; fi
casa=$(mktemp -d)
trap 'rm -rf "$casa"' EXIT
mkdir -p "$casa/.codex/skills/jarvis-italiano"
cp -R "$HOME/.codex/skills/jarvis-italiano/italiano.py" "$HOME/.codex/skills/jarvis-italiano/lingua" "$casa/.codex/skills/jarvis-italiano/"
for n in "$@"; do
  for modo in simula "$fase"; do
    env -i HOME="$casa" PATH="/usr/bin:/bin" LANG="it_IT.UTF-8" PYTHONDONTWRITEBYTECODE=1 \
      PYTHONPATH="$PWD/collaudo_0104/isolato:$PWD:$PWD/tests:$PWD/.venv/mark-v" \
      .venv/python-mark/bin/python -m collaudo_0104.esegui "$n" "$modo" "$dest"
  done
done

# La verifica cumulativa deve fallire anche se solo uno dei percorsi tra moduli regredisce.
if [ "$fase" = verifica ] && [ "$#" -eq 8 ]; then
  env -i HOME="$casa" PATH="/usr/bin:/bin" LANG="it_IT.UTF-8" PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH="$PWD/collaudo_0104/isolato:$PWD:$PWD/tests:$PWD/.venv/mark-v" \
    .venv/python-mark/bin/python -m collaudo_0104.verifica_continuita "$dest"
fi
