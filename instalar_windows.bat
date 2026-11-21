@echo off
REM ============================================================
REM  Crea el entorno virtual e instala las dependencias (Windows)
REM  Doble clic o, desde CMD:  instalar_windows.bat
REM ============================================================
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1

REM Si usas GPU NVIDIA, confirma el indice de torch para tu CUDA en https://pytorch.org
set TORCH_INDEX=https://download.pytorch.org/whl/cu124

REM --- 1. Buscar Python (3.10 o superior) ---
set PY=
where py >nul 2>&1 && set PY=py -3
if "%PY%"=="" (
  where python >nul 2>&1 && set PY=python
)
if "%PY%"=="" (
  echo No se encontro Python. Instalalo desde https://www.python.org/downloads/
  echo y marca la casilla "Add python.exe to PATH" durante la instalacion.
  goto :error
)
%PY% --version
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo Se necesita Python 3.10 o superior.
  goto :error
)

REM --- 2. Crear el entorno virtual ---
if not exist ".venv\Scripts\activate.bat" (
  echo Creando entorno virtual en .venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :error
)
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto :error

REM --- 3. Dependencias base (prueba de humo, linea base, calibracion, evaluacion) ---
pip install pandas numpy scikit-learn scipy matplotlib joblib cryptography itsdangerous jinja2
if errorlevel 1 goto :error
pip install fastapi "uvicorn[standard]" python-multipart
if errorlevel 1 goto :error

REM --- 4. Dependencias para afinar BETO / RoBERTa (opcional) ---
echo.
echo Instalar tambien torch y transformers para afinar BETO/RoBERTa?
echo   [N] No, solo lo basico (por defecto)
echo   [C] Si, torch en version CPU (lento, solo para probar)
echo   [G] Si, torch con GPU NVIDIA (CUDA)
set /p OPCION="Elige N, C o G: "
if /i "%OPCION%"=="C" (
  pip install torch
  if errorlevel 1 goto :error
  pip install "transformers>=4.41" accelerate peft
  if errorlevel 1 goto :error
)
if /i "%OPCION%"=="G" (
  pip install torch --index-url %TORCH_INDEX%
  if errorlevel 1 goto :error
  pip install "transformers>=4.41" accelerate peft
  if errorlevel 1 goto :error
  python -c "import torch; print('GPU disponible:', torch.cuda.is_available())"
)

python -m app.generar_env

echo.
echo Listo. Ahora ejecuta:  prueba_de_humo.bat  y luego  probar_fases34_windows.bat
endlocal
exit /b 0

:error
echo.
echo La instalacion fallo. Revisa el mensaje anterior.
endlocal
exit /b 1
