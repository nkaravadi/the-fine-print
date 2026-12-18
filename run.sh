#!/usr/bin/env bash
# Run The Fine Print.
#   ./run.sh                  prepared answers, no key
#   SUBQ_API_KEY=... ./run.sh live mode (fresh Savant pass per free-text question)
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port "${PORT:-8000}"
