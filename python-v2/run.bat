@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if exist "%PY%" (
    start "" "%PY%" main.py
) else (
    start "" pythonw main.py
)
