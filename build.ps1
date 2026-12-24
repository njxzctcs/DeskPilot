$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ((Get-FileHash src/engine.exe).Hash -ne 'b440aa2344081d768ac0576df506e882475ba33566496c35ce8ba18a35de246e') { throw "engine hash mismatch" }
python -m PyInstaller --noconfirm --clean --onedir --contents-directory _runtime03 --console --name DeskPilot --hidden-import pystray._win32 --exclude-module numpy --exclude-module tkinter --add-data "$PSScriptRoot\src\engine.exe;." --add-data "$PSScriptRoot\src\index.html;." --add-data "$PSScriptRoot\src\actions.json;." src/main.py
if ($LASTEXITCODE -ne 0) { throw "build failed" }

