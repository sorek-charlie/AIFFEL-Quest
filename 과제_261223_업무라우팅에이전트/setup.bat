@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/3] 파이썬 확인
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo 파이썬 3.10 이상이 필요합니다. https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행해 주세요.
  pause
  exit /b 1
)
echo [2/3] 가상환경 .venv 만들기와 패키지 설치
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip -q
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo 패키지 설치에 실패했습니다. 인터넷 연결을 확인하고 다시 실행해 주세요.
  pause
  exit /b 1
)
echo [3/3] 설정 파일 .env
if not exist .env (
  copy .env.example .env >nul
  echo .env 파일을 만들었습니다. 메모장이 열리면 OPENAI_API_KEY= 뒤에 키를 붙여 넣고 저장해 주세요.
  notepad .env
) else (
  echo .env 파일이 이미 있습니다.
)
.venv\Scripts\python.exe tests\test_offline.py
echo 준비가 끝났습니다. start.bat 으로 화면을, evaluate.bat 으로 채점을 실행합니다.
pause
