#!/usr/bin/env sh
# Arranque en macOS / Linux
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Preparando VolleyTrack por primera vez…"
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/requisitos.txt
fi
# Si cambian las dependencias (por ejemplo al actualizar la app), se instalan las nuevas.
if ! cmp -s requirements.txt .venv/requisitos.txt; then
  .venv/bin/python -m pip install -q -r requirements.txt && cp requirements.txt .venv/requisitos.txt
fi
exec .venv/bin/python -m volleytrack "$@"
