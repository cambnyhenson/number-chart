@echo off
REM Start Number Chart. First run sets up a virtual environment (a few minutes).
cd /d "%~dp0"
if not exist .venv (
  echo First run: setting up ^(this takes a few minutes^)...
  python -m venv .venv || (echo Python not found. Install it from python.org and tick "Add to PATH". & pause & exit /b 1)
  .venv\Scripts\python -m pip install --upgrade pip -q
)
REM Keep dependencies current. yt-dlp updates often to keep up with YouTube.
.venv\Scripts\pip install -q -r requirements.txt
.venv\Scripts\pip install -q -U "yt-dlp[default]"
start "" http://localhost:8765
.venv\Scripts\python app.py
pause
