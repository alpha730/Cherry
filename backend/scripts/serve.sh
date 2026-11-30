#!/usr/bin/env sh
# Demo / production server. NO --reload: a reload restarts the process and kills every running audit
# (they come back as "failed" with partial results and a "Run again" button). One worker so the
# watchdog scheduler runs once. On Render: HOST=0.0.0.0, PORT is set by the platform.
cd "$(dirname "$0")/.." || exit 1
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else PY=python; fi
exec "$PY" -m uvicorn app.main:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8000}" --workers 1
