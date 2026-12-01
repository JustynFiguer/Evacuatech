@echo off
setlocal
cd /d "%~dp0"
title EvacuaTech - Inicio del sistema
color 1F
set "EVACUATECH_BAT=1"

echo ======================================================
echo                 EVACUATECH
echo       Sistema de planificacion y evacuacion
echo ======================================================
echo.

echo [1/3] Buscando Python...
set "PYTHON="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYTHON=py -3"
if defined PYTHON goto version
python -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYTHON=python"
if not defined PYTHON goto sinpython

:version
%PYTHON% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto pythonviejo
%PYTHON% --version

echo.
echo [2/3] Verificando Flask...
%PYTHON% -c "import flask" >nul 2>nul
if not errorlevel 1 goto iniciar
echo Flask no esta instalado. Instalando (necesita internet)...
%PYTHON% -m pip install -r requirements.txt
if errorlevel 1 goto errorpip

:iniciar
echo.
echo [3/3] Iniciando EvacuaTech...
echo El navegador se abrira solo. No cierre esta ventana mientras use el sistema.
echo Para detener la aplicacion, presione CTRL+C.
echo.
%PYTHON% -u app.py
if errorlevel 1 goto error
echo.
echo La aplicacion se ha detenido.
pause
exit /b 0

:sinpython
echo.
echo ERROR: no se encontro Python instalado.
echo 1. Descargue Python 3.10 o superior desde https://www.python.org/downloads/
echo 2. En el instalador marque la casilla "Add python.exe to PATH".
echo 3. Cuando termine, vuelva a abrir este archivo.
echo (Si Windows abre la Microsoft Store, ese no es Python: instale el de python.org.)
echo.
pause
exit /b 1

:pythonviejo
echo.
echo ERROR: su Python es muy antiguo. Este proyecto necesita Python 3.10 o superior.
echo Descargue una version nueva desde https://www.python.org/downloads/
echo.
pause
exit /b 1

:errorpip
echo.
echo ERROR: no se pudo instalar Flask.
echo Revise que tenga internet y vuelva a intentarlo, o escriba en esta ventana:
echo     %PYTHON% -m ensurepip --upgrade
echo     %PYTHON% -m pip install Flask
echo.
pause
exit /b 1

:error
echo.
echo ======================================================
echo ERROR AL INICIAR EVACUATECH
echo Lea el mensaje anterior. Esta ventana queda abierta
echo para que pueda ver cual fue el problema.
echo ======================================================
pause
exit /b 1
