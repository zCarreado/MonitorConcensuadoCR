@echo off
REM Crea una cuenta del equipo revisor.   Uso:  crear_revisor_windows.bat nombre_de_usuario
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if "%~1"=="" (
  echo Uso: crear_revisor_windows.bat nombre_de_usuario
  exit /b 1
)
call ".venv\Scripts\activate.bat"
python -m app.crear_revisor %1
endlocal
