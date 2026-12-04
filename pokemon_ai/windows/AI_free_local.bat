@echo off
setlocal enabledelayedexpansion
rem === Settings: change these numbers/names if you want ===
rem COUNT = how many games (1 = game 1 only, 4 = games 1-4)
set COUNT=1
set MAX_ACTIONS=1000
set LOCAL_MODEL=qwen3-vl:4b
rem LOCAL_CTX: lower it (e.g. 3072) if "ollama ps" still shows CPU in PROCESSOR
set LOCAL_CTX=4096
rem 8GB GPU: use qwen3-vl:4b (8b needs about 9.4GB when running). 12GB+ GPU: qwen3-vl:8b
rem Free mode: only the local model on your GPU (Ollama). No API key needed.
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
for /L %%i in (1,1,%COUNT%) do (
  set /a PORT=8887+%%i
  start "AI %%i" cmd /k py -m pokemon_ai --port !PORT! play --workdir pokemon_ai_run\game%%i --max-actions %MAX_ACTIONS% --local-model %LOCAL_MODEL% --local-ctx %LOCAL_CTX% --local-only
)
echo Started %COUNT% AI window(s). Close a window to stop that AI.
timeout /t 5 >nul
