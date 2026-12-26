@echo off
rem One time: let viewers pick the camera (2), guess boss battles (yes / no) and ask the AIs for things (turbo leave out charmander).
rem Never show this window or the API key on stream.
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
set "KEY="
set /p KEY=Paste your YouTube Data API key and press Enter: 
if not defined KEY exit /b 0
set "SRC="
set /p SRC=Your channel handle (example: @mychannel) and press Enter: 
if not defined SRC exit /b 0
set "GAME=4"
set /p GAME=Which game takes requests without a game number? 1-4 (Enter = 4): 
py -m pokemon_ai chat --set-key "%KEY%" --source "%SRC%" --game %GAME%
set "KEY="
cls
echo Saved. Close and restart START_ALL.bat to turn on the chat.
pause
