@echo off
rem One-time setup (may use the network; the final run may not). Needs Python 3.11+, nothing else.
cd /d "%~dp0"
python -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11 or newer needed, found ' + sys.version" || exit /b 1
python -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
.venv\Scripts\python.exe tools\make_sample.py
rem If your pipeline uses a local VLM, fetch it here so the final run needs no network, e.g.:
rem .venv\Scripts\python.exe tools\fetch_model.py smolvlm-256m
echo.
echo Done. Next:
echo   .venv\Scripts\activate
echo   python -m pipeline --replay recordings\sample
