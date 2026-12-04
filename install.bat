@echo off
rem One-time setup on the reference laptop (may use the network).
cd /d "%~dp0"
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt -r pipeline\requirements.txt
echo Install Tesseract from https://github.com/UB-Mannheim/tesseract/wiki if it is not installed yet.
