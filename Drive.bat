@echo off
rem Double-click to play (or use the "EEG Drive" icon on the desktop): starts CARLA with our
rem settings if it is not running (or restarts it if it froze), then the launcher window
rem (map, traffic, brakes, ...). Drive with the G923 as long as you like; Esc pauses.
rem Extra options can be added after the name, e.g.  Drive.bat --windowed
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo The Python environment .venv is missing. Ask Claude to run /setup-pc.
    pause
    exit /b 1
)
echo Starting CARLA (takes up to a minute the first time)...
".venv\Scripts\python.exe" tools\start_carla.py || goto failed
echo Starting the game...
".venv\Scripts\python.exe" -m shocksim play %* || goto failed
exit /b 0

:failed
echo.
echo Something went wrong; the message above says what. The run log is in the logs folder.
pause
exit /b 1
