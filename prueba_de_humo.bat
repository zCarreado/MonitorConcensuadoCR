@echo off
REM ============================================================
REM  Prueba de punta a punta con datos sinteticos (solo CPU)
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

python -m src.make_synthetic || goto :error
python -m src.data_utils --entrada datos\dataset.csv || goto :error
python -m src.baseline_tfidf || goto :error
python -m src.calibrate --modelo baseline || goto :error
python -m src.thresholds --modelo baseline || goto :error
python -m src.evaluate --modelos baseline || goto :error

echo.
echo Prueba de humo terminada. Reportes en la carpeta "reportes".
echo Recuerda: estas cifras son de datos sinteticos y no miden nada real.
endlocal
exit /b 0

:error
echo.
echo Algo fallo. Revisa el mensaje anterior.
endlocal
exit /b 1
