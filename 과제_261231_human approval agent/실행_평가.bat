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
echo.
echo [1/5] Structure tests without the LLM
"%PY%" -m pytest -q tests || goto fail
echo.
"%PY%" -c "import config;print('LLM:', 'MOCK - no API key found, results will not count' if config.MOCK else config.PLAN_MODEL, '/ key:', config.KEY_SOURCE)"
echo [2/5] Stop-criteria evaluation with the OpenAI API: 34 requests x 2 runs (about 70 calls, under 1 USD)
"%PY%" evaluate.py --runs 2 || goto fail
echo.
echo [3/5] Demo run: put 11 requests in (stopped ones wait in data\checkpoints.sqlite)
"%PY%" run_demo.py start || goto fail
echo.
echo [4/5] Restart and answer the waiting requests
"%PY%" run_demo.py answer || goto fail
echo.
echo [5/5] REPORT.md and README.md
"%PY%" make_report.py || goto fail
echo.
echo Done. Results: output\eval.md, output\run_log.json, README.md
pause
exit /b
:fail
echo [error] Failed. Check that Python 3.11+ and the internet are available.
pause
