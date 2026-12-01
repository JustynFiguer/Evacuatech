@echo off
setlocal
title EvacuaTech - Alerta con audio automatico
set "URL=http://127.0.0.1:5000/alerta"
set "PERFIL=%TEMP%\evacuatech_perfil_audio"
set "FLAGS=--autoplay-policy=no-user-gesture-required --user-data-dir=%PERFIL% --no-first-run --new-window"

rem Chrome o Edge con la reproduccion automatica de sonido permitida.
rem (Primero inicie el sistema con run_evacuatech.bat y deje esa ventana abierta.)
set "CHROME="
for %%P in ("%ProgramFiles%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" "%LocalAppData%\Google\Chrome\Application\chrome.exe") do if exist %%P set "CHROME=%%~P"
if defined CHROME ( start "" "%CHROME%" %FLAGS% "%URL%" & exit /b 0 )

set "EDGE="
for %%P in ("%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe") do if exist %%P set "EDGE=%%~P"
if defined EDGE ( start "" "%EDGE%" %FLAGS% "%URL%" & exit /b 0 )

echo No se encontro Chrome ni Edge. Abra manualmente: %URL%
pause
