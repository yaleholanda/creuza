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
echo [Servidor] Iniciando na porta 8000 (acessivel em toda a intranet)...
echo            Local:    http://localhost:8000
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
