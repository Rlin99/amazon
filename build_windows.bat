@echo off
setlocal

cd /d "%~dp0"
set "VENV_DIR=.venv"

if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo Creating Windows virtual environment...
    py -3 -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo Failed to create the virtual environment. Install Python 3.11+ first.
        exit /b 1
    )
)

call "%VENV_DIR%\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller

python -m PyInstaller --noconfirm --clean --windowed --name AmazonStockTool --paths "%CD%" run_app.py

if errorlevel 1 (
    echo Build failed.
    exit /b 1
)

echo.
echo Build complete: dist\AmazonStockTool\AmazonStockTool.exe
endlocal
