@echo off
rem ONE CLICK START: starts Ollama (if needed), the emulator (stream mode + AI ports, last games resume)
rem and one AI window per game. If the emulator is already running, only the AIs are started.
rem === Settings ===
rem MODE: free (local model only, no cost) / hybrid (local + Claude coach) / claude (Claude only)
set MODE=free
rem COUNT: 0 = every game in the emulator, or a number (1 = game 1 only)
set COUNT=0
rem MAX_ACTIONS: one "run" = this many actions; then a journal is written
set MAX_ACTIONS=1000
rem KEEP_GOING: on = after each run write the journal and keep playing the same game (for streams)
set KEEP_GOING=on
rem AUTO_UPDATE: on = download new versions by itself (at start, and every 10 minutes while playing)
set AUTO_UPDATE=on
rem LOCAL_MODEL: run "ollama pull qwen3-vl:4b-instruct" once
set LOCAL_MODEL=qwen3-vl:4b-instruct
set LOCAL_CTX=4096
rem EMU_ARGS: emulator options (add --speed 2 for 2x speed)
set EMU_ARGS=--stream --ai
rem EMU: full path to gbaemu.exe (leave empty = find it automatically)
set "EMU="
rem SHARE: on = all AIs share lessons and maps (pokemon_ai_run\shared) / off = each AI learns alone
set SHARE=on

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
set "EMU_OPT="
if defined EMU set EMU_OPT=--emu "%EMU%"
set "SHARE_OPT="
if /i "%SHARE%"=="off" set "SHARE_OPT=--no-share"
set "KEEP_OPT="
if /i "%KEEP_GOING%"=="on" set "KEEP_OPT=--keep-going"
set "UPD_OPT="
if /i "%AUTO_UPDATE%"=="on" (
  py -m pokemon_ai update
  set "UPD_OPT=--auto-update"
)
py -m pokemon_ai autostart --mode %MODE% --count %COUNT% --max-actions %MAX_ACTIONS% --local-model %LOCAL_MODEL% --local-ctx %LOCAL_CTX% --emu-args "%EMU_ARGS%" %EMU_OPT% -- %KEEP_OPT% %UPD_OPT% %SHARE_OPT%
if errorlevel 1 pause
timeout /t 5 >nul
