@echo off
REM First-time setup on the office PC. Double-click it from the scripts folder.
cd /d "%~dp0.."
if exist scripts\.venv rmdir /s /q scripts\.venv
python -m venv .venv || goto :err
call .venv\Scripts\activate.bat
pip install -r requirements.txt || goto :err
python manage.py migrate || goto :err
python manage.py seed_chart || goto :err
python manage.py setup_roles || goto :err
echo.
echo Now create your own login:
python manage.py createsuperuser
echo Setup done. Start the ERP with scripts\start.bat
pause
goto :eof
:err
echo Something failed above. Send a screenshot of this window.
pause
