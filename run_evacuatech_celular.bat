@echo off
rem Inicia EvacuaTech visible para celulares del mismo Wi-Fi y con https (necesario para el microfono).
set "EVACUATECH_LAN=1"
set "EVACUATECH_SSL=1"
call "%~dp0run_evacuatech.bat"
