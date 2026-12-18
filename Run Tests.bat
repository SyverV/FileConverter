@echo off
rem Runs the automated tests (they use temporary folders only).
cd /d "%~dp0"
python -m unittest discover -s tests -t .
pause
