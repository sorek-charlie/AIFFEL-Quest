@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo 먼저 setup.bat 을 실행해 주세요.
  pause
  exit /b 1
)
if not exist .env (
  echo .env 파일이 없습니다. setup.bat 을 실행하고 키를 넣어 주세요.
  pause
  exit /b 1
)
echo 업무 메시지 라우터 서버를 켭니다: http://127.0.0.1:8023   (끄려면 이 창에서 Ctrl+C)
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8023"
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8023
pause
