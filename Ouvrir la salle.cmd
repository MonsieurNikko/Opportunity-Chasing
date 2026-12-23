@echo off
cd /d "%~dp0"
title Salle de reunion
uv run serveur.py
if errorlevel 1 pause
