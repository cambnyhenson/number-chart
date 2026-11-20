@echo off
REM Start Number Chart. First run sets up a virtual environment.
cd /d "%~dp0"
if not exist .venv (
  echo First run: setting up ^(this takes a couple of minutes^)...
  python -m venv .venv || (echo Python not found. Install it from python.org and tick "Add to PATH". & pause & exit /b 1)
  .venv\Scripts\python -m pip install --upgrade pip -q
  .venv\Scripts\pip install -r requirements.txt -q
)
start "" http://localhost:8765
.venv\Scripts\python app.py
pause
