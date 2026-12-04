@echo off
setlocal
set "PY=python"
where python >nul 2>nul || set "PY=D:\ComfyUI\venv\Scripts\python.exe"
"%PY%" "%~dp0kai_gong.py" %*
exit /b %errorlevel%
