@echo off
REM Starts the ERP. Put a shortcut to this file in the Startup folder (Win+R, shell:startup).
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
python serve.py
