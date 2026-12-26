@echo off
setlocal enabledelayedexpansion
rem === Settings: change these numbers/names if you want ===
set COUNT=1
set MAX_ACTIONS=1000
rem LOCAL_MODEL: run "ollama pull qwen3-vl:4b-instruct" once
set LOCAL_MODEL=qwen3-vl:4b-instruct
rem LOCAL_CTX: lower it (e.g. 3072) if "ollama ps" still shows CPU in PROCESSOR
set LOCAL_CTX=4096
set COACH_MODEL=claude-haiku-5-5
rem 8GB GPU: qwen3-vl:4b-instruct (the plain 4b tag is the slow thinking version). 12GB+ GPU: qwen3-vl:8b-instruct
rem Recommended: local model plays, Claude (Haiku) coaches when stuck. Needs ANTHROPIC_API_KEY.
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
  start "AI %%i" cmd /k py -m pokemon_ai --port !PORT! play --workdir pokemon_ai_run\game%%i --max-actions %MAX_ACTIONS% --local-model %LOCAL_MODEL% --local-ctx %LOCAL_CTX% --model %COACH_MODEL%
)
echo Started %COUNT% AI window(s). Close a window to stop that AI.
timeout /t 5 >nul
