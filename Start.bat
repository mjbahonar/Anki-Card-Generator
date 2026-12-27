@echo off
rem Opens the settings window. The first time it also downloads what the program needs.
cd /d "%~dp0"
set "PY="
set "TEST=import sys; sys.exit(sys.version_info < (3, 11))"
python -c "%TEST%" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "%TEST%" >nul 2>nul && set "PY=py -3"
if defined PY goto run

echo This program needs Python 3.11 or newer, and this computer does not have it.
where winget >nul 2>nul || goto manual
choice /c YN /m "Download and install Python 3.13 now (with winget)"
if errorlevel 2 goto manual
winget install --exact --id Python.Python.3.13 --scope user
set "NEW=%LocalAppData%\Programs\Python\Python313\python.exe"
if exist "%NEW%" set PY="%NEW%"
if defined PY goto run

:manual
echo Install it from https://www.python.org/downloads/ and start this file again.
pause
exit /b 1

:run
%PY% main.py --gui
if errorlevel 1 pause
