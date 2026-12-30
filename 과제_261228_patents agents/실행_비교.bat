@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" "%PY%" -c "import fastapi, langgraph, langchain_openai, dotenv" 2>nul && goto run
echo [setup] Creating .venv and installing packages. This happens only once (1-2 min)...
python -m venv .venv || goto fail
"%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt || goto fail
:run
if not exist "data\corpus.jsonl" "%PY%" build_corpus.py || goto fail
echo.
echo Runs the agent team and the single agent on 4 inputs x 2 times with the OpenAI API.
echo Estimated: about 1 hour and 10-30 USD of OpenAI usage. The small input runs first.
echo Results go to output\runs and output\compare.md. You can stop and resume with: compare.py --only ... --start N
echo Close this window to cancel, or
pause
"%PY%" compare.py --runs 2 %*
pause
exit /b
:fail
echo [error] Failed. Check that Python 3.11+ and the internet are available.
pause
