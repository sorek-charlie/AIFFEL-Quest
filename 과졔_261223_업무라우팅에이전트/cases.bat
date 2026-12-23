@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo 먼저 setup.bat 을 실행해 주세요.
  pause
  exit /b 1
)
echo 항목별 케이스 20개씩 100건을 실제로 돌려 지난 기록에 쌓습니다. 서버 창은 켜 둔 채로 괜찮습니다.
.venv\Scripts\python.exe run_cases.py %*
pause
