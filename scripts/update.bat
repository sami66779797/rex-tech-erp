@echo off
REM After unzipping a new version over the old folder, double-click this once.
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_chart
python manage.py setup_roles
echo Update done. Start the ERP again with scripts\start.bat
pause
