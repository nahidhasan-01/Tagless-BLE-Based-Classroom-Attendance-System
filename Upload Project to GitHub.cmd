@echo off
setlocal
cd /d "%~dp0"
where git >nul 2>nul
if errorlevel 1 (
 echo Install Git or use GitHub Desktop to publish changes.
 pause
 exit /b 1
)
git rev-parse --show-toplevel >nul 2>nul
if errorlevel 1 (
 echo Open this command inside a cloned Git repository.
 pause
 exit /b 1
)
for /f "delims=" %%R in ('git remote get-url origin') do set "PROJECT_REMOTE=%%R"
if not "%PROJECT_REMOTE%"=="https://github.com/nahidhasan-01/Tagless-BLE-Based-Classroom-Attendance-System.git" (
 echo The origin remote differs from the project repository. Nothing was pushed.
 pause
 exit /b 1
)
echo Commit your reviewed source changes before publishing. This command does not create commits.
git push origin HEAD
pause
