@echo off
rem Double-click to start the Ontario 511 collector. Keep this window open.
rem To stop: click in this window and press Ctrl+C, then answer Y.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The .venv folder is missing. Follow step 2 in docs\phase_0_collector.md first.
  pause
  exit /b
)
:loop
".venv\Scripts\python.exe" -m src.ingestion.collector run
rem 0 = stopped with Ctrl+C. 2 = setup problem, such as a missing key. Do not restart for either.
if %errorlevel%==2 goto end
if %errorlevel%==0 goto end
echo Collector stopped unexpectedly. Restarting in 60 seconds. Press Ctrl+C to cancel.
timeout /t 60
goto loop
:end
pause
