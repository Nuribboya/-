@echo off
rem ONE CLICK START for Pokemon FIRERED (START_ALL.bat and EMERALD_ALL.bat start Emerald).
rem Close the Emerald emulator window (Esc) before you start this.
set POKEMON_GAME=firered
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
