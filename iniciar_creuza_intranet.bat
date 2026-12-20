@echo off
chcp 65001 >nul
title Creuza — Servidor Intranet de Assistente por Voz
echo ===============================================================
echo   CREUZA — ASSISTENTE INTELIGENTE POR VOZ (INTRANET)
echo ===============================================================
echo.
cd /d "%~dp0backend"
if not exist "..\frontend\dist\index.html" (
    echo [1/2] Gerando build do painel web...
    pushd "..\frontend"
    call npm.cmd run build
    popd
)
echo [Servidor] Iniciando HTTP (8000) e HTTPS (8443) na intranet...
echo            PC Local:        http://localhost:8000
echo            Celular (HTTPS): https://SEU_IP_LOCAL:8443
echo.
".venv\Scripts\python.exe" run_intranet.py
pause
