@echo off
rem Double-click to close the CARLA server (frees the graphics card).
taskkill /IM CarlaUnreal-Win64-Shipping.exe /F >nul 2>&1
taskkill /IM CarlaUnreal.exe /F >nul 2>&1
echo CARLA stopped.
timeout /t 2 >nul
