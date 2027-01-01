@echo off
rem Shows results per game (badges, whiteouts, stuck alerts) and saved lessons.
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
for /D %%d in (pokemon_ai_run\game*) do (
  echo ===== %%d =====
  py -m pokemon_ai stats --workdir %%d
)
if exist pokemon_ai_run\shared\lessons.json (
  echo ===== Lessons shared by all AIs =====
  py -m pokemon_ai lessons --workdir pokemon_ai_run\shared
)
pause
