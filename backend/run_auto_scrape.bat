@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set LOG=%~dp0logs\auto_scrape.log
if not exist "%~dp0logs" mkdir "%~dp0logs"
call "%~dp0venv\Scripts\activate.bat"
echo ================================================= >> "%LOG%"
echo [START] scrape %DATE% %TIME% >> "%LOG%"
python "%~dp0auto_scrape_all.py" >> "%LOG%" 2>&1
set RC=%ERRORLEVEL%
echo [START] insights %DATE% %TIME% >> "%LOG%"
python "%~dp0collect_follower_insights.py" >> "%LOG%" 2>&1
set RC2=%ERRORLEVEL%
echo [START] push views %DATE% %TIME% >> "%LOG%"
python "%~dp0push_alt_views.py" >> "%LOG%" 2>&1
echo [START] check %DATE% %TIME% >> "%LOG%"
python "%~dp0check_daily_run.py" >> "%LOG%" 2>&1
echo [END] %DATE% %TIME% scrape=%RC% insights=%RC2% >> "%LOG%"
if not "%RC%"=="0" exit /b %RC%
exit /b %RC2%
