@echo off
REM ============================================================
REM  Deja la demostracion lista (modelo de juguete, base limpia,
REM  cuenta de revisor de demo). Requiere instalar_windows.bat.
REM  Uso:  preparar_demo_windows.bat            (conserva datos previos)
REM        preparar_demo_windows.bat reiniciar  (empieza de cero)
REM ============================================================
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
if not exist ".venv\Scripts\activate.bat" (
  echo No existe el entorno. Ejecuta primero instalar_windows.bat
  exit /b 1
)
call ".venv\Scripts\activate.bat"
if /i "%~1"=="reiniciar" (
  python -m app.preparar_demo --reiniciar
) else (
  python -m app.preparar_demo
)
endlocal
