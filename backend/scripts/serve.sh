#!/usr/bin/env sh
# Demo / production server. NO --reload: a reload restarts the process and kills every running audit
# (they come back as "failed" with partial results and a "Run again" button). One worker so the
# watchdog scheduler runs once.
cd "$(dirname "$0")/.." || exit 1
PY=.venv/Scripts/python.exe; [ -x "$PY" ] || PY=.venv/bin/python
exec "$PY" -m uvicorn app.main:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8000}" --workers 1
