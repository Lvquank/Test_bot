@echo off
set PYTHON=C:\Users\ADMIN\AppData\Local\Python\pythoncore-3.14-64\python.exe
set UVICORN=%PYTHON% -m uvicorn

echo.
echo  Starting OptiBot UI server...
echo  Open: http://localhost:8000
echo  Press Ctrl+C to stop.
echo.

cd /d %~dp0
%UVICORN% server:app --host 0.0.0.0 --port 8000 --reload
