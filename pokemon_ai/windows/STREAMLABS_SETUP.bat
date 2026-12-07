@echo off
rem One time: save your Streamlabs Socket API token (Streamlabs > Settings > API Settings > API Tokens).
rem Never show this token on stream.
rem Find the folder that contains the pokemon_ai folder (works next to it, inside it, or in pokemon_ai\windows)
set "BASE="
rem 1) this file is in pokemon_ai\windows  2) inside pokemon_ai  3) next to pokemon_ai
if exist "%~dp0..\__main__.py" if exist "%~dp0..\hybrid.py" set "BASE=%~dp0..\.."
if not defined BASE if exist "%~dp0__main__.py" if exist "%~dp0hybrid.py" set "BASE=%~dp0.."
if not defined BASE if exist "%~dp0pokemon_ai\__main__.py" set "BASE=%~dp0"
if not defined BASE (
  echo Cannot find the pokemon_ai folder. Put this file inside the pokemon_ai folder.
  pause
  exit /b 1
)
cd /d "%BASE%"
set "TOKEN="
set /p TOKEN=Paste your Streamlabs Socket API Token and press Enter: 
if not defined TOKEN exit /b 0
py -m pip install -q -r pokemon_ai\requirements.txt
py -m pokemon_ai streamlabs --set-token "%TOKEN%"
cls
echo Token saved. START_ALL.bat will now also open the Streamlabs window.
pause
