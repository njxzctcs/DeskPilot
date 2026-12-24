@echo off
setlocal
set "DP_PORT=8767"
set "DP_DATA=%~dp0beta-data"
start "" "%~dp0app\DeskPilot.exe"
