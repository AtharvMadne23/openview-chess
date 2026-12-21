@echo off
rem Start OpenView Chess without a console window.
cd /d "%~dp0"
if not exist "%~dp0.pythonw" goto fallback
set /p PYW=<"%~dp0.pythonw"
start "" "%PYW%" "%~dp0OpenView.py"
exit /b
:fallback
where pythonw >nul 2>nul && (start "" pythonw "%~dp0OpenView.py" & exit /b)
where pyw >nul 2>nul && (start "" pyw -3 "%~dp0OpenView.py" & exit /b)
echo Python was not found. Run setup.bat first.
pause
