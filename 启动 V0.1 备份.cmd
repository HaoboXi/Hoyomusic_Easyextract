@echo off
cd /d "%~dp0"
set "HOYO_AUDIO_DATA=%~dp0backups\v0.1.0\userdata"
start "" "%~dp0dist\run.dist\HoyoAudioStudio.exe"
