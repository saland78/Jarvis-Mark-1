@echo off
chcp 65001 >nul
cd /d "%~dp0"
title J.A.R.V.I.S. - HUD
if not exist ".venv\Scripts\python.exe" (
  echo Jarvis non e' ancora installato: prima fai doppio clic su installa.bat
  pause
  exit /b 1
)
set PYTHONUTF8=1
".venv\Scripts\python.exe" avvia.py --hud %*
pause
