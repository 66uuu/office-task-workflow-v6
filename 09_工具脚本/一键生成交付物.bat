@echo off
chcp 65001 >nul
setlocal
set "HERE=%~dp0"
if "%~1"=="" (
  echo 用法: 一键生成交付物.bat 交付稿.md docx^|xlsx^|pptx [输出文件]
  echo 例:   一键生成交付物.bat ..\交付稿.md docx ..\产出\Q3复盘.docx
  exit /b 1
)
if "%~2"=="" (
  echo 缺少目标格式: docx / xlsx / pptx
  exit /b 1
)
set "PY=python"
where python >nul 2>nul || set "PY=D:\ComfyUI\venv\Scripts\python.exe"
set "OUT=%~3"
if "%OUT%"=="" set "OUT=%~dpn1.%~2"
"%PY%" "%HERE%build.py" "%~1" --to %~2 -o "%OUT%"
if errorlevel 1 (
  echo 生成失败
  exit /b 1
)
echo.
echo 验收:
"%PY%" "%HERE%check_deliverable.py" "%OUT%"
endlocal
