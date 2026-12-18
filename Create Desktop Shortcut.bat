@echo off
rem Double-click this file to put a "File Converter" shortcut on the desktop
rem and in the right-click "Send to" menu. Windows blocks .ps1 scripts by
rem default, so this runs the script with that restriction lifted for this run only.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Create Desktop Shortcut.ps1"
