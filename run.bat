@echo off
rem Start command for the final (see docs\RUN_CONTRACT.md). Uses .venv if present.
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% -m pipeline %*
