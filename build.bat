@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
call ".venv\Scripts\activate.bat"
pyinstaller --noconfirm --clean --onefile --windowed --name SelectionTranslator main.py
echo.
echo Build complete: dist\SelectionTranslator.exe
pause
