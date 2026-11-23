@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if not exist "%~dp0logs" mkdir "%~dp0logs"
call "%~dp0venv\Scripts\activate.bat"
echo ================================================= >> "%~dp0logs\sync_obsidian.log"
echo [START] %DATE% %TIME% >> "%~dp0logs\sync_obsidian.log"
python "%~dp0sync_obsidian.py" >> "%~dp0logs\sync_obsidian.log" 2>&1
set RC=%ERRORLEVEL%
echo [END] %DATE% %TIME% exitcode=%RC% >> "%~dp0logs\sync_obsidian.log"
exit /b %RC%
