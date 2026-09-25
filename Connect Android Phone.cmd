@echo off
setlocal
cd /d "%~dp0"
set "ADB=%~dp0.android-tools\sdk\platform-tools\adb.exe"
if not exist "%ADB%" (
 echo Android platform tools are missing. See student-android\README.md.
 pause
 exit /b 1
)
"%ADB%" devices
echo.
echo Connect ONE phone with USB debugging enabled and accept its authorization prompt.
"%ADB%" -d get-state
if errorlevel 1 (
 echo Phone unavailable. Unlock your phone and accept USB debugging, then try again.
 pause
 exit /b 1
)
"%ADB%" -d reverse tcp:3000 tcp:3000
if errorlevel 1 (
 echo Could not connect the phone to the backend.
 pause
 exit /b 1
)
echo Phone connected. Keep Start Backend.cmd running.
echo The app server address is http://127.0.0.1:3000
pause
