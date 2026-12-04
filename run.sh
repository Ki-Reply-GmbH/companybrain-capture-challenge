#!/usr/bin/env sh
# Start command for development on macOS/Linux. The final runs run.bat on Windows.
cd "$(dirname "$0")"
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
exec "$PY" -m pipeline "$@"
