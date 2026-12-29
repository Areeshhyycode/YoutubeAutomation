@echo off
title Mano Studio
cd /d "%~dp0"
set PYTHONUTF8=1
tools\venv\Scripts\python.exe dashboard\server.py
pause
