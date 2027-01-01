@echo off
cd /d "%~dp0"
echo Panel local: http://127.0.0.1:8080
python backend\app.py
pause
