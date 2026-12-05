$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& .\.venv\Scripts\python.exe -m nuitka --mode=standalone --enable-plugin=pyside6 --include-qt-plugins=multimedia --include-package=hoyo_audio_studio --include-package=qfluentwidgets --assume-yes-for-downloads --windows-console-mode=disable --output-dir=dist/v0.4.0 --output-filename=HoyoAudioStudio.exe scripts/run.py
if ($LASTEXITCODE -ne 0) { throw 'Nuitka build failed' }
New-Item -ItemType Directory -Path .\dist\v0.4.0\run.dist\LICENSES -Force | Out-Null
Copy-Item -Path .\LICENSES\* -Destination .\dist\v0.4.0\run.dist\LICENSES -Recurse -Force

New-Item -ItemType Directory -Path .\dist\v0.4.0\run.dist\tools -Force | Out-Null
Copy-Item .\tools\bin .\dist\v0.4.0\run.dist\tools -Recurse -Force
Copy-Item .\tools\runtime .\dist\v0.4.0\run.dist\tools -Recurse -Force
