@echo off
setlocal
cd /d "%~dp0backend"
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 goto failed
".venv\Scripts\python.exe" check_db.py
if errorlevel 1 goto failed
echo All checks passed.
pause
exit /b 0
:failed
echo A check failed. Read the error above.
pause
exit /b 1

