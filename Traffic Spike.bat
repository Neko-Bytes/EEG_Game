@echo off
rem Double-click: runs the four traffic checks (lights, collision, 80 light cars, 30 real cars) and the
rem hybrid-physics comparison, then shows where the report is. Takes about 10 minutes.
cd /d "%~dp0"
echo Starting CARLA...
".venv\Scripts\python.exe" tools\start_carla.py || goto failed
echo Running the four checks...
".venv\Scripts\python.exe" tools\traffic_spike.py --map Town10HD_Opt || goto failed
".venv\Scripts\python.exe" tools\traffic_spike.py --map Town12 || goto failed
echo.
echo Next: 40 s autopilot drive with hybrid physics ON (the current setting). Watch the tyres.
".venv\Scripts\python.exe" tools\bench_drive.py --map Town10HD_Opt --seconds 40 --hybrid-m 70 || goto failed
echo.
echo Next: 40 s autopilot drive with hybrid physics OFF. Compare the tyres and the movement.
".venv\Scripts\python.exe" tools\bench_drive.py --map Town10HD_Opt --seconds 40 --hybrid-m 0 || goto failed
echo.
echo Done. Tell Claude: how the tyres and movement looked in the two drives (better, same, worse).
echo The numbers are in the logs folder (traffic_spike.log, bench.log).
pause
exit /b 0

:failed
echo.
echo Something went wrong; the message above says what.
pause
exit /b 1
