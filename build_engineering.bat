@echo off
rem Regenerates the technology matrices, schedule, drawing and architecture diagram.
rem Does not read the database or raw data, so it is safe while the collector runs.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python -m src.technology && python -m src.schedule && python -m src.drawing --preview && python -m src.architecture
pause
