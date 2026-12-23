@echo off
chcp 65001 >nul
rem 8023 포트를 쓰고 있는 서버(start.bat 로 켠 python)를 끕니다.
set FOUND=
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r /c:":8023 .*LISTENING"') do (
  set FOUND=1
  echo 서버 프로세스 %%p 를 끕니다.
  taskkill /PID %%p /F
)
if not defined FOUND echo 8023 포트에서 켜진 서버가 없습니다. 이미 꺼져 있습니다.
pause
