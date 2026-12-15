@echo off
chcp 65001 >nul
setlocal
rem (가) 이 PC를 터널로 공개 - 먼저 .env 에 STUDIO_PASSWORD 와 STUDIO_ACCOUNT 를 적어 두세요 (.env.example 참고)
cd /d "%~dp0.."
where cloudflared >nul 2>nul || (echo [X] cloudflared 가 없습니다. 설치: winget install Cloudflare.cloudflared & exit /b 1)
if not exist .env (echo [X] .env 파일이 없습니다. .env.example 을 복사해 .env 로 만들고 암호를 적으세요. & exit /b 1)
echo 켜져 있는 소렉스튜디오 서버가 있으면 먼저 끄세요. (같은 포트를 씁니다)
start "SorexStudio tunnel-mode server" cmd /k node server.js --mode tunnel
timeout /t 3 >nul
echo 아래에 나오는 https://....trycloudflare.com 주소가 공개 주소입니다. 이 창을 닫으면 공개가 끝납니다.
cloudflared tunnel --url http://127.0.0.1:4545
endlocal
