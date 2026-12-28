@echo off
rem ONE CLICK START for Pokemon EMERALD: 4 games, same settings as START_ALL.bat.
rem Saves and notes go to pokemon_ai_run\emerald, so your FireRed games are not touched.
rem Close the FireRed emulator window (Esc) before you start this.
set POKEMON_GAME=emerald
if exist "%~dp0START_ALL.bat" (
  call "%~dp0START_ALL.bat"
) else if exist "%~dp0pokemon_ai\windows\START_ALL.bat" (
  call "%~dp0pokemon_ai\windows\START_ALL.bat"
) else if exist "%~dp0windows\START_ALL.bat" (
  call "%~dp0windows\START_ALL.bat"
) else (
  echo Cannot find START_ALL.bat. Run this file from the pokemon_ai\windows folder.
  pause
)
