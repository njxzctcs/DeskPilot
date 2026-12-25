@echo off
setlocal
set "DP_PORT=8771"
set "DP_BASE=%~dp0"
if exist "%~dp0dist06a2\app\_runtime06\index.html" set "DP_BASE=%~dp0dist06a2\"
if not exist "%DP_BASE%app\_runtime06\index.html" exit /b 1
set "DP_DATA=%DP_BASE%beta-data"
start "" "%DP_BASE%app\DeskPilot.exe"
