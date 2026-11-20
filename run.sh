#!/usr/bin/env bash
# Start Number Chart. First run sets up a virtual environment.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -d .venv ]; then
  echo "First run: setting up (this takes a couple of minutes)…"
  $PY -m venv .venv
  .venv/bin/pip install --upgrade pip -q
  .venv/bin/pip install -r requirements.txt -q
fi
( sleep 2; (command -v open >/dev/null && open http://localhost:${PORT:-8765}) || \
  (command -v xdg-open >/dev/null && xdg-open http://localhost:${PORT:-8765}) ) >/dev/null 2>&1 &
exec .venv/bin/python app.py
