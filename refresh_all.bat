@echo off
rem Refreshes everything from the latest collected data. Safe while the collector runs:
rem it works on a copy and never changes data\raw or database\highway401.db.
rem Close the workbook in Excel first; your inputs (yellow cells) are carried over.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m src.refresh || goto :failed
".venv\Scripts\python.exe" -m src.workbook || goto :failed
echo.
echo Done. Analysis in outputs\analysis, figures in outputs\figures,
echo workbook in engineering\excel\ITS_Highway401_Asset_Management.xlsx
pause
exit /b 0
:failed
echo.
echo Refresh stopped with an error (see above). The collector was not affected.
pause
exit /b 1
