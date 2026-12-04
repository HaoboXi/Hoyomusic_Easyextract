@echo off
set "HOYO_AUDIO_DATA=%~dp0artifacts\v03-standalone-verified-user"
start "" "%~dp0dist\v0.3.0\run.dist\HoyoAudioStudio.exe"
