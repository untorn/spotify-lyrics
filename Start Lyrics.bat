@echo off
cd /d "%~dp0"
python -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if errorlevel 1 (
  echo Lyrics needs Python 3.9 or newer.
  echo Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH" while installing.
  pause
  exit /b 1
)
start "" pythonw lyrics.py
