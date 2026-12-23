@echo off
cd /d "%~dp0"
title Salle de reunion
uv run -m backend.serveur
if errorlevel 1 pause
