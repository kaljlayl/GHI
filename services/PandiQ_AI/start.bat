@echo off
REM PandemIQ AI Service Startup Script for Windows

echo Starting PandemIQ AI Service...

REM Check if virtual environment exists
if not exist "venv\" (
    echo Creating virtual environment...
    python -m venv venv
)

REM Activate virtual environment
echo Activating virtual environment...
call venv\Scripts\activate.bat

REM Install dependencies if needed
if not exist "venv\.dependencies_installed" (
    echo Installing dependencies...
    pip install -r requirements.txt
    echo. > venv\.dependencies_installed
)

REM Load environment variables if .env exists
if exist ".env" (
    echo Loading environment variables from .env...
    for /f "usebackq tokens=*" %%a in (".env") do (
        set %%a
    )
)

REM Start the server
echo Starting FastAPI server...
python server.py
