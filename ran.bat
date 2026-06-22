@echo off
title RecycleAI — CV Project
echo.
echo  ====================================================
echo    RECYCLE SORTING — Starting up...
echo  ====================================================
echo.

:: Install dependencies
echo [*] Installing Python dependencies...
pip install -r requirements.txt --quiet

echo [*] Launching server + ngrok...
echo.

python app.py

pause
