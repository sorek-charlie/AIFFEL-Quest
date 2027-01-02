@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" "%PY%" -c "import fastapi, langgraph, langgraph.checkpoint.sqlite, langchain_openai, dotenv" 2>nul && goto run
echo [setup] Creating .venv and installing packages. This happens only once (1-2 min)...
python -m venv .venv || goto fail
"%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt || goto fail
:run
if not exist output mkdir output
echo Approval screen: http://127.0.0.1:8796  (close this window to stop)
echo The browser opens in 5 seconds. If it says "can't connect", wait a moment and refresh.
start "" /min cmd /c "timeout /t 5 /nobreak >nul & start http://127.0.0.1:8796"
"%PY%" app.py
echo.
echo [stopped] The server stopped. If there is an error above, it is also in output\app_log.txt
pause
exit /b
:fail
echo [error] Failed. Check that Python 3.11+ and the internet are available.
pause
