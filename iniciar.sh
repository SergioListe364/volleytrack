#!/usr/bin/env sh
# Arranque en macOS / Linux
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Preparando VolleyTrack por primera vez…"
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python -m volleytrack "$@"
