@echo off
rem Opens the play journal (JOURNAL.md) of every game in Notepad.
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
set FOUND=0
for /D %%d in (pokemon_ai_run\game*) do (
  if exist "%%d\JOURNAL.md" (
    set FOUND=1
    start "" notepad "%%d\JOURNAL.md"
  )
)
if "%FOUND%"=="0" (
  echo No journal yet. A journal is written when an AI run ends.
  pause
)
