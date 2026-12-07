@echo off
rem Double-click to drive: starts CARLA with our settings (if it is not running yet),
rem then the drive with the G923, full screen, traffic. Esc ends the drive.
rem Extra options can be added after the name, e.g.  Drive.bat --windowed --minutes 5
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo The Python environment .venv is missing. Ask Claude to run /setup-pc.
    pause
    exit /b 1
)
echo Starting CARLA (takes up to a minute the first time)...
".venv\Scripts\python.exe" tools\start_carla.py || goto failed
echo Starting the drive...
".venv\Scripts\python.exe" -m shocksim drive %* || goto failed
exit /b 0

:failed
echo.
echo Something went wrong; the message above says what. The run log is in the logs folder.
pause
exit /b 1
