@echo off
setlocal
cd /d "%~dp0"
set "ADB=%~dp0.android-tools\sdk\platform-tools\adb.exe"
set "APK=%~dp0student-android\app\build\outputs\apk\debug\app-debug.apk"
if not exist "%ADB%" (
 echo Android platform tools are missing.
 pause
 exit /b 1
)
if not exist "%APK%" (
 echo Build the app first using Build Android App.cmd.
 pause
 exit /b 1
)
"%ADB%" -d get-state
if errorlevel 1 (
 echo Connect one Android phone and authorize USB debugging.
 pause
 exit /b 1
)
"%ADB%" -d reverse tcp:3000 tcp:3000
if errorlevel 1 (
 echo Failed to connect to the backend.
 pause
 exit /b 1
)
"%ADB%" -d install -r "%APK%"
if errorlevel 1 (
 echo Installation failed. See the error above.
 pause
 exit /b 1
)
echo Installed. Open Classroom Student on your phone.
pause
