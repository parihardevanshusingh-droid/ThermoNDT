@echo off
title ThermoNDT - Infrared Thermography Inspection System
color 0B

echo ===============================================================================
echo                ThermoNDT: AI-Powered Thermal NDT Platform
echo ===============================================================================
echo.

:: Set paths
set "APP_DIR=C:\NDT Thermography\ThermoNDT"
set "CONDA_PYTHON=C:\Users\devan\anaconda3\python.exe"

:: Check if Anaconda Python exists
if exist "%CONDA_PYTHON%" (
    set "PYTHON_EXEC=%CONDA_PYTHON%"
) else (
    echo [WARNING] Anaconda Python not found at %CONDA_PYTHON%.
    echo Searching for system Python in PATH...
    where python >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] No Python executable found!
        echo Please ensure Python or Anaconda is installed.
        pause
        exit /b 1
    )
    set "PYTHON_EXEC=python"
)

:: Navigate to application directory
cd /d "%APP_DIR%"
if errorlevel 1 (
    echo [ERROR] Could not navigate to directory: %APP_DIR%
    pause
    exit /b 1
)

:: Ensure synthetic demo data is generated if not already present
if not exist "data\raw\synthetic_cfrp_pulsed_thermography.mat" (
    echo [INFO] Preparing demonstration dataset...
    "%PYTHON_EXEC%" "data\generate_demo_data.py"
    echo [INFO] Demonstration dataset ready.
)

echo [INFO] Python executable: %PYTHON_EXEC%
echo [INFO] Starting ThermoNDT Streamlit application...
echo [INFO] URL: http://localhost:8501
echo [INFO] Close this command window or press Ctrl+C to stop the server.
echo.

:: Launch Streamlit app with 1 GB (1024 MB) upload limit
"%PYTHON_EXEC%" -m streamlit run app.py --server.maxUploadSize 1024 --browser.gatherUsageStats false

if errorlevel 1 (
    echo.
    echo [ERROR] Application terminated with error code %errorlevel%.
    pause
)
