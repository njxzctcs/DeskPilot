param([switch]$StageOnly)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ((Get-FileHash src/engine.exe).Hash -ne 'b440aa2344081d768ac0576df506e882475ba33566496c35ce8ba18a35de246e') { throw "engine hash mismatch" }
$guard = Join-Path $PSScriptRoot 'build\NativeGuard.exe'
New-Item -ItemType Directory -Path "$PSScriptRoot\build" -Force | Out-Null
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /reference:System.Web.Extensions.dll "/out:$guard" "$PSScriptRoot\src\NativeGuard.cs"
if ($LASTEXITCODE -ne 0) { throw "NativeGuard build failed" }
python -m PyInstaller --add-binary "$guard;." --noconfirm --clean --onedir --contents-directory _runtime06 --console --distpath build/package --name DeskPilot --hidden-import pystray._win32 --exclude-module numpy --exclude-module tkinter --add-data "$PSScriptRoot\src\engine.exe;." --add-data "$PSScriptRoot\src\index.html;." --add-data "$PSScriptRoot\src\actions.json;." src/main.py
if ($LASTEXITCODE -ne 0) { throw "build failed" }

if ($StageOnly) { return }
$stage = Join-Path $PSScriptRoot 'app'
if (Get-Process -Name DeskPilot,NativeGuard,engine -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$stage\*" }) { throw "DeskPilot is in use. Wait for safe exit before updating." }
if (Test-Path "$stage/data") { throw "Unexpected data in staging directory" }
New-Item -ItemType Directory -Force -Path $stage | Out-Null
Copy-Item -Path "$PSScriptRoot/build/package/DeskPilot/*" -Destination $stage -Recurse -Force
