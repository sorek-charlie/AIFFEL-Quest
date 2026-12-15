@echo off
chcp 65001 >nul
setlocal
rem SorexStudio.exe 만들기 - 이 PC에 설치된 Node(20 이상)를 그대로 담는다. 스튜디오웹앱 폴더에서 실행: npm run build:exe
cd /d "%~dp0.."
where node >nul 2>nul || (echo [X] Node.js 가 없습니다. https://nodejs.org 에서 설치하세요. & exit /b 1)
if not exist build mkdir build
echo [1/3] 시작 코드를 묶는 중...
node --experimental-sea-config tools\sea-config.json || exit /b 1
echo [2/3] Node 실행 파일을 복사하는 중...
node -e "require('fs').copyFileSync(process.execPath, 'SorexStudio.exe')" || exit /b 1
echo [3/3] 시작 코드를 넣는 중... (처음에는 postject 를 내려받습니다)
call npx --yes postject SorexStudio.exe NODE_SEA_BLOB build\sea-prep.blob --sentinel-fuse NODE_SEA_FUSE_fce680ab2cc467b6e072b8b5df1996b2 --overwrite || exit /b 1
echo.
echo [OK] SorexStudio.exe 를 만들었습니다. 더블클릭하면 서버가 켜지고 브라우저가 열립니다.
echo      (서명이 없는 파일이라 처음 실행할 때 Windows 가 경고를 보여 줄 수 있습니다)
endlocal
