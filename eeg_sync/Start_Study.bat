@echo off
REM Opens the study control window (status + recording). Keep eego in Acquire mode first.
cd /d "%~dp0eeg_laptop"
python study_control.py
pause
