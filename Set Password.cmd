@echo off
setlocal
cd /d "%~dp0backend"
echo Set a password for an existing account.
echo Your student ID: S1003. Second demo student: S1004. Sample professor: P001.
".venv\Scripts\python.exe" set_password.py
pause
