# Demo server on Windows. NO --reload (a reload kills running audits). One worker for the scheduler.
Set-Location (Join-Path $PSScriptRoot "..")
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
