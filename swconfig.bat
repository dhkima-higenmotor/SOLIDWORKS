@echo off
setlocal
title SW Config - SOLIDWORKS Standard Environment
cd /d "%~dp0"

rem ------------------------------------------------------------------
rem  SolidWorks settings GUI launcher
rem  Uses .venv when present, otherwise falls back to uv.
rem ------------------------------------------------------------------

set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" goto use_venv

where uv >nul 2>nul
if not errorlevel 1 goto use_uv
goto no_runtime

:use_venv
echo [SW Config] Starting with the virtual environment (.venv)...
"%PY%" -m Solidworks
goto check

:use_uv
echo [SW Config] Starting with uv. The first run may take a while to prepare the environment...
uv run --quiet swconfig gui
goto check

:check
if errorlevel 1 goto failed
endlocal
exit /b 0

:no_runtime
echo.
echo [SW Config] Python runtime not found.
echo   1) Install uv: https://docs.astral.sh/uv/
echo   2) Or run  uv sync  once in this folder.
echo.
pause
exit /b 1

:failed
echo.
echo [SW Config] The program exited with an error. Check the messages above.
pause
exit /b 1
