@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Installazione di J.A.R.V.I.S.
rem In automatico (prove su GitHub) niente pause e niente Blocco note
set "PAUSA=pause"
if /i "%CI%"=="true" set "PAUSA=rem"
echo.
echo  ==================================================
echo      J.A.R.V.I.S. 1.0 Base  -  installazione
echo  ==================================================
echo.

rem ---- 1. Python: va bene dal 3.10 al 3.13, consigliato il 3.12 -----------------
set "PY="
call :trova_python
if defined PY goto python_ok
echo Python non trovato: provo a installare Python 3.12 con winget...
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :trova_python
if defined PY goto python_ok
echo.
echo [!] Non riesco a installare Python da solo.
echo     Scarica Python 3.12 da https://www.python.org/downloads/windows/
echo     e durante l'installazione spunta "Add python.exe to PATH". Poi rilancia installa.bat.
start "" https://www.python.org/downloads/windows/
%PAUSA%
exit /b 1

:python_ok
echo [1/5] Python trovato: %PY%

rem ---- 2. Ambiente di Jarvis e pacchetti -----------------------------------------
if exist ".venv\Scripts\python.exe" goto venv_ok
echo [2/5] Creo l'ambiente di Jarvis nella cartella .venv ...
"%PY%" -m venv .venv
if errorlevel 1 goto errore_venv
:venv_ok
set "VPY=%~dp0.venv\Scripts\python.exe"
echo [2/5] Installo i pacchetti di Jarvis: qualche minuto...
"%VPY%" -m pip install --upgrade pip --disable-pip-version-check -q
"%VPY%" -m pip install -r requirements.txt -r requirements-hud.txt --disable-pip-version-check
if errorlevel 1 goto errore_pip

rem ---- 3. Modelli: voce Kokoro e ascolto Vosk, circa 400 MB ---------------------
echo [3/5] Scarico la voce e l'orecchio di Jarvis, circa 400 MB, una volta sola...
"%VPY%" scarica_modelli.py
if errorlevel 1 goto errore_modelli

rem ---- 4. ffmpeg: facoltativo, serve per i vocali di Telegram e una voce piu' svelta
where ffmpeg >nul 2>&1
if not errorlevel 1 goto ffmpeg_ok
echo [4/5] Installo ffmpeg con winget, facoltativo: se non riesce Jarvis funziona lo stesso...
winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements >nul 2>&1
if errorlevel 1 echo       ffmpeg non installato: niente vocali di risposta su Telegram, il resto funziona.
:ffmpeg_ok

rem ---- 5. Impostazioni personali nel file .env -----------------------------------
if exist ".env" goto env_ok
copy ".env.example" ".env" >nul
if /i "%CI%"=="true" goto env_ok
echo.
echo [5/5] Ora si apre il file .env nel Blocco note.
echo       Inserisci almeno una chiave del cervello, GROQ_API_KEY o GEMINI_API_KEY,
echo       gratuite: vedi il README. Poi salva con Ctrl+S e chiudi il Blocco note.
pause
notepad ".env"
:env_ok

echo.
echo  Installazione completata!
echo  Per accendere Jarvis: doppio clic su avvia.bat
echo.
%PAUSA%
exit /b 0

:errore_venv
echo [!] Non riesco a creare l'ambiente .venv con %PY%
%PAUSA%
exit /b 1
:errore_pip
echo [!] Installazione dei pacchetti non riuscita: controlla la connessione e rilancia installa.bat
%PAUSA%
exit /b 1
:errore_modelli
echo [!] Scaricamento dei modelli non riuscito: rilancia installa.bat, riprende da dove si era fermato.
%PAUSA%
exit /b 1

rem ---- cerca un Python adatto e mette il percorso completo in PY -----------------
:trova_python
for %%v in (3.12 3.13 3.11 3.10) do (
  if not defined PY (
    for /f "delims=" %%i in ('py -%%v -c "import sys; print(sys.executable)" 2^>nul') do set "PY=%%i"
  )
)
for %%v in (312 313 311 310) do (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe"
)
if not defined PY (
  for /f "delims=" %%i in ('python -c "import sys; v = sys.version_info[:2]; (3, 10) <= v <= (3, 13) and print(sys.executable)" 2^>nul') do set "PY=%%i"
)
exit /b 0
