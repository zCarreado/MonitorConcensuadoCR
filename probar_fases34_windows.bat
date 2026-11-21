@echo off
REM Ejecuta las pruebas automaticas de las fases 3 y 4 (no requieren GPU ni FastAPI)
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
if not exist ".venv\Scripts\activate.bat" (
  echo No existe el entorno. Ejecuta primero instalar_windows.bat
  exit /b 1
)
call ".venv\Scripts\activate.bat"
python -m unittest discover tests -v
if errorlevel 1 (
  echo.
  echo Alguna prueba fallo. Revisa el mensaje anterior.
  exit /b 1
)
echo.
echo Todas las pruebas pasaron.
endlocal
