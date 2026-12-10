#!/usr/bin/env bash
# Creates a virtual environment on first run, then starts the app at http://localhost:8501
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip >/dev/null
  ./.venv/bin/pip install -r requirements.txt
fi
exec ./.venv/bin/streamlit run app.py --server.address localhost --browser.gatherUsageStats false "$@"
