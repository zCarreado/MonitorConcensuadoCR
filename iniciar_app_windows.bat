@echo off
REM ============================================================
REM  Inicia la aplicacion web en http://127.0.0.1:8000
REM  Requiere haber corrido antes prueba_de_humo.bat (deja un modelo en salidas\baseline)
REM  o haber completado la fase 2 con tus datos.
REM  Con MODO_DEMO=1 (valor por defecto del .env) NO usar con personas reales.
REM ============================================================
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
if not exist ".venv\Scripts\activate.bat" (
  echo No existe el entorno. Ejecuta primero instalar_windows.bat
  exit /b 1
)
if not exist ".env" python -m app.generar_env
call ".venv\Scripts\activate.bat"
echo Abre http://127.0.0.1:8000 en el navegador. Para detener: Ctrl+C
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
endlocal
