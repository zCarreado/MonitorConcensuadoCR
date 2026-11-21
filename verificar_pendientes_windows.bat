@echo off
REM Lista todo lo que el equipo aun debe completar ([COMPLETAR ...])
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
call ".venv\Scripts\activate.bat"
python -m src.verificar_pendientes --solo-informar
endlocal
