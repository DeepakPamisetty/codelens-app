@echo off
cd /d "%~dp0backend"

echo Checking dependencies...
pip install -r requirements.txt -q

echo.
echo  CodeLens v3 - Starting...
echo  Open: http://localhost:8000
echo  Press Ctrl+C to stop.
echo.

start "" http://localhost:8000
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
pause
