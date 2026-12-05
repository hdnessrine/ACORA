@echo off
cd /d "%~dp0"
echo [ACORA] Installing dependencies...
pip install -q -r requirements.txt
echo [ACORA] Testing Claude connection...
python check_claude.py
if errorlevel 1 (
  echo [ACORA] Claude check failed. Make sure Claude Code is installed and logged in.
  pause
  exit /b 1
)
echo [ACORA] Starting app at http://localhost:8501
python -m streamlit run main.py
pause
