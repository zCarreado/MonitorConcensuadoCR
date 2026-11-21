@echo off
REM ============================================================
REM  Fase 2 completa con TUS datos ya particionados (datos\splits)
REM  Requisitos: haber corrido instalar_windows.bat (opcion C o G)
REM  y haber generado las particiones:
REM     python -m src.data_utils --entrada datos\dataset.csv
REM  Para afinar BETO/RoBERTa se recomienda GPU NVIDIA.
REM ============================================================
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul

if not exist ".venv\Scripts\activate.bat" (
  echo No existe el entorno. Ejecuta primero instalar_windows.bat
  exit /b 1
)
if not exist "datos\splits\train.csv" (
  echo No se encontraron las particiones en datos\splits.
  echo Genera antes:  python -m src.data_utils --entrada datos\dataset.csv
  exit /b 1
)
call ".venv\Scripts\activate.bat"

echo === Linea base ===
python -m src.baseline_tfidf || goto :error

echo === Afinando BETO ===
python -m src.finetune_encoder --nombre beto --modelo dccuchile/bert-base-spanish-wwm-cased || goto :error

echo === Afinando RoBERTa-BNE ===
python -m src.finetune_encoder --nombre roberta --modelo PlanTL-GOB-ES/roberta-base-bne || goto :error

for %%M in (baseline beto roberta) do (
  echo === Calibracion y umbrales: %%M ===
  python -m src.calibrate --modelo %%M || goto :error
  python -m src.thresholds --modelo %%M || goto :error
)

python -m src.evaluate --modelos baseline beto roberta || goto :error

echo.
echo Terminado. Revisa la carpeta "reportes".
endlocal
exit /b 0

:error
echo.
echo Algo fallo. Revisa el mensaje anterior.
endlocal
exit /b 1
