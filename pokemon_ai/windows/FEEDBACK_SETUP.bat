@echo off
rem One time: save a GitHub token so the stream PC can post live feedback (stuck spots, errors)
rem to the GitHub feedback thread. GitHub > Settings > Developer settings > Fine-grained tokens:
rem repository "Nuribboya/-" only, permissions "Issues: Read and write" and "Pull requests: Read and write".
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
py -m pokemon_ai feedback --setup
echo.
echo If it says the token was saved, the Feedback window will start posting within a minute.
echo (If the Feedback window is not open, run START_ALL.bat again.)
pause
