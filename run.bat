@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" launch.py %*
  goto finish
)
for %%V in (3.14 3.13 3.12 3.11 3.10) do (
  py -%%V -c "import sys" >nul 2>nul
  if not errorlevel 1 (
    py -%%V launch.py %*
    goto finish
  )
)
python launch.py %*
:finish
if errorlevel 1 (
  echo 실행에 실패했습니다. logs 폴더를 확인하세요.
  pause
  exit /b 1
)
