#!/usr/bin/env bash
# Start Number Chart. First run sets up a virtual environment (a few minutes).
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -d .venv ]; then
  echo "First run: setting up (this takes a few minutes)…"
  $PY -m venv .venv
  .venv/bin/pip install --upgrade pip -q
fi
# Get the latest version of the app itself (if this folder is a git clone)
if [ -d .git ] && command -v git >/dev/null; then git pull --ff-only -q 2>/dev/null && echo "Up to date: $(git log -1 --format='%h %cd' --date=short)"; fi
# Keep dependencies current (fast when nothing changed). yt-dlp updates often to keep up with YouTube.
.venv/bin/pip install -q -r requirements.txt || echo "(couldn't check for updates, starting anyway)"
.venv/bin/pip install -q -U "yt-dlp[default]" || true
if [ "${NUMBERCHART_AI:-0}" = "1" ]; then .venv/bin/pip install -q -r requirements-ai.txt || true; fi
( sleep 2; (command -v open >/dev/null && open http://localhost:${PORT:-8765}) || \
  (command -v xdg-open >/dev/null && xdg-open http://localhost:${PORT:-8765}) ) >/dev/null 2>&1 &
exec .venv/bin/python app.py
