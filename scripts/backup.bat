@echo off
REM Nightly backup. Schedule it in Task Scheduler (daily, 11 PM).
REM To get a cloud copy, set ERP_BACKUP_DIR to a OneDrive or Google Drive folder, e.g.:
REM   setx ERP_BACKUP_DIR "%USERPROFILE%\OneDrive\REX ERP backups"
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
python manage.py backup_db
