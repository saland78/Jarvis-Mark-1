#!/bin/zsh
set -e
cd -- "${0:A:h}"
# La porta si legge dal .env di questa copia: Mark V non è la base sulla 8765.
porta=$(/usr/bin/sed -n 's/^JARVIS_PORTA=//p' .env 2>/dev/null | /usr/bin/tail -1)
indirizzo=http://127.0.0.1:${porta:-8765}
if ! /usr/bin/curl -fsS --noproxy '*' --max-time 2 "$indirizzo/interazione" >/dev/null 2>&1; then
  servizio="gui/$(/usr/bin/id -u)/it.andreadesign.jarvis-mark"
  if [[ "$porta" == 8773 ]] && /bin/launchctl print "$servizio" >/dev/null 2>&1; then
    /bin/launchctl kickstart "$servizio"
  elif /usr/bin/grep -q '^JARVIS_MARK_V=1' .env 2>/dev/null; then
    # Mark usa il proprio ambiente Python e le dipendenze opzionali in .venv/mark-v.
    interprete=${JARVIS_PYTHON:-.venv/python-mark/bin/python}
    [[ -d .venv/mark-v ]] && export PYTHONPATH="$PWD/.venv/mark-v"
    export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
    nohup "$interprete" -u server.py >> .venv/mark-v-server.log 2>&1 &
  else
    .venv/bin/python configura_rete_mac.py --installa
  fi
  for prova in {1..45}; do
    /usr/bin/curl -fsS --noproxy '*' --max-time 1 "$indirizzo/interazione" >/dev/null 2>&1 && break
    sleep 1
  done
  /usr/bin/curl -fsS --noproxy '*' --max-time 2 "$indirizzo/interazione" >/dev/null
fi
/usr/bin/open "$indirizzo/"
