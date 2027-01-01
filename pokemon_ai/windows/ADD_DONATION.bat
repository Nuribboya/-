@echo off
rem Record a donation. It shows on the stream meter at the next AI action (a few seconds).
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
set "AMT="
set "WHO="
set /p AMT=Amount in USD (e.g. 5): 
if not defined AMT exit /b 0
set /p WHO=Supporter name shown on stream (English, Enter = anonymous): 
py -m pokemon_ai donate %AMT% "%WHO%"
pause
