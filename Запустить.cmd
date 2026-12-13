@echo off
cd /d "%~dp0"
if exist "dist\1.2.1\FunTimeFinance\FunTimeFinance.exe" (
    start "" "dist\1.2.1\FunTimeFinance\FunTimeFinance.exe"
    exit /b
)
if exist "dist\1.1.1\FunTimeFinance\FunTimeFinance.exe" (
    start "" "dist\1.1.1\FunTimeFinance\FunTimeFinance.exe"
    exit /b
)
if exist "dist\1.1.0\FunTimeFinance\FunTimeFinance.exe" (
    start "" "dist\1.1.0\FunTimeFinance\FunTimeFinance.exe"
    exit /b
)
if exist "dist\1.0.2\FunTimeFinance\FunTimeFinance.exe" (
    start "" "dist\1.0.2\FunTimeFinance\FunTimeFinance.exe"
    exit /b
)
if exist "dist\1.0.1\FunTimeFinance\FunTimeFinance.exe" (
    start "" "dist\1.0.1\FunTimeFinance\FunTimeFinance.exe"
    exit /b
)
if exist "dist\FunTimeFinance\FunTimeFinance.exe" (
    start "" "dist\FunTimeFinance\FunTimeFinance.exe"
    exit /b
)
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "run.py"
    exit /b
)
echo Build not found. See README.md.
pause
