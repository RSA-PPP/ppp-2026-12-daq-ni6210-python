@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo No se encontro el entorno .venv.
    echo Ejecute primero: powershell -ExecutionPolicy Bypass -File .\instalar_entorno.ps1
    pause
    exit /b 1
)
if /i "%~1"=="--debug" (
    ".venv\Scripts\python.exe" "python\scripts\lanzar_gui.py"
    pause
) else (
    start "" ".venv\Scripts\pythonw.exe" "python\scripts\lanzar_gui.py"
)
endlocal
