#!/usr/bin/env sh
# One-time setup on macOS / Linux (Windows: install.bat). Needs Python 3.11+, nothing else.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11 or newer needed, found " + sys.version'
"$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/make_sample.py
echo
echo "Done. Next:"
echo "  source .venv/bin/activate"
echo "  python -m pipeline --replay recordings/sample"
