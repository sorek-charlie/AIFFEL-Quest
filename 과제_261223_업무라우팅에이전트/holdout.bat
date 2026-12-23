@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo 먼저 setup.bat 을 실행해 주세요.
  pause
  exit /b 1
)
echo holdout 을 채점합니다. 고치는 일을 모두 마친 뒤 마지막에 한 번만 실행합니다.
choice /c YN /m "지금 holdout 을 열어 채점할까요"
if errorlevel 2 exit /b 0
.venv\Scripts\python.exe evaluate.py --holdout
pause
