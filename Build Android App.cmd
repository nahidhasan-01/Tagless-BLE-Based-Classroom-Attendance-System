@echo off
setlocal
cd /d "%~dp0"
set "JAVA_HOME=%~dp0.android-tools\jdk"
set "GRADLE_USER_HOME=%~dp0.android-tools\gradle-cache"
if not exist "%JAVA_HOME%\bin\java.exe" (
 echo Build tools are missing. See student-android\README.md.
 pause
 exit /b 1
)
call "%~dp0.android-tools\gradle-8.13\bin\gradle.bat" -p student-android --no-daemon --console=plain testDebugUnitTest lintDebug assembleDebug
if errorlevel 1 (
 echo Build failed. Read the error above.
 pause
 exit /b 1
)
echo APK: student-android\app\build\outputs\apk\debug\app-debug.apk
pause
