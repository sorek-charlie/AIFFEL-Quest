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
echo Runs the agent team and the single agent with the OpenAI API: 4 core inputs x 2 runs + 20 demo inputs x 1 run.
echo Estimated: about 2 hours and 20-60 USD of OpenAI usage. Small inputs run first; finished runs are skipped if restarted.
echo Results: output\runs, output\compare.md and the HTML pages in the submission folder.
echo Close this window to cancel, or
pause
"%PY%" compare.py --runs 2 --demo-runs 1 %*
pause
exit /b
:fail
echo [error] Failed. Check that Python 3.11+ and the internet are available.
pause
