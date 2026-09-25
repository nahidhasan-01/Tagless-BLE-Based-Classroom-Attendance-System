@echo off
setlocal
cd /d "%~dp0backend"
echo Set a password for an existing account.
echo Your student ID: 23013102. Karim: 23012847. Sample professor: P001.
".venv\Scripts\python.exe" set_password.py
pause

