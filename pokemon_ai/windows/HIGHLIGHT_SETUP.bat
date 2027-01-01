@echo off
rem One time: installs the free video tool (ffmpeg) used to turn highlights into vertical videos.
rem After this, START_ALL.bat makes the videos by itself: pokemon_ai_run\highlights
py -m pip install imageio-ffmpeg
if errorlevel 1 (
  echo Install failed. Check the internet connection and run this again.
  pause
  exit /b 1
)
echo Done. Videos will appear in pokemon_ai_run\highlights after START_ALL.bat runs.
pause
