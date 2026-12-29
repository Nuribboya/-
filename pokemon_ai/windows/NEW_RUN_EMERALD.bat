@echo off
rem NEW RUN for Pokemon EMERALD: puts the finished games away and starts 4 new games.
rem Nothing is deleted: old saves go to pokemon_ai_run\emerald\old_runs\run1 (run2, ...).
rem Close the game window (Esc) and the START_ALL window first.
rem Find the folder that contains the pokemon_ai folder (works next to it, inside it, or in pokemon_ai\windows)
set "BASE="
if exist "%~dp0..\__main__.py" if exist "%~dp0..\hybrid.py" set "BASE=%~dp0..\.."
if not defined BASE if exist "%~dp0__main__.py" if exist "%~dp0hybrid.py" set "BASE=%~dp0.."
if not defined BASE if exist "%~dp0pokemon_ai\__main__.py" set "BASE=%~dp0"
if not defined BASE (
  echo Cannot find the pokemon_ai folder. Put this file inside the pokemon_ai folder.
  pause
  exit /b 1
)
cd /d "%BASE%"
py -m pokemon_ai update
set POKEMON_GAME=emerald
py -m pokemon_ai new-run
if errorlevel 1 (
  pause
  exit /b 1
)
call "%BASE%\pokemon_ai\windows\EMERALD_ALL.bat"
