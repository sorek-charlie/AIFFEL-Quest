@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo 먼저 setup.bat 을 실행해 주세요.
  pause
  exit /b 1
)
echo 조정용(tune) 평가셋을 채점합니다. 3~6분쯤 걸리고, OpenAI 사용료가 조금 듭니다.
.venv\Scripts\python.exe evaluate.py %*
pause
