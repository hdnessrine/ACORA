@echo off
cd /d "%~dp0"
echo [ACORA] Installing dependencies...
pip install -q -r requirements.txt
echo [ACORA] Testing AI connection...
python check_ai.py
if errorlevel 1 (
  echo [ACORA] AI check failed. Make sure the AI runtime is installed and logged in.
  pause
  exit /b 1
)
echo [ACORA] Starting app at http://localhost:8501
python -m streamlit run main.py
pause
