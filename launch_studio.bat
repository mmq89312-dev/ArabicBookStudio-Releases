@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

:: 1) إذا كان بايثون المدمج موجوداً بجانب البرنامج
if exist "%~dp0..\python\python.exe" (
    set "PYTHONNOUSERSITE=1"
    "%~dp0..\python\python.exe" "%~dp0heritage_book_converter.py"
    if errorlevel 1 pause
    exit /b
)

:: 2) البحث عن بايثون المثبّت في الجهاز
set "PY_EXE="
where python >nul 2>&1 && set "PY_EXE=python"
if not defined PY_EXE (
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    )
)

:: 3) إذا لم يوجد بايثون، تثبيته تلقائياً عبر winget
if not defined PY_EXE (
    echo ========================================================
    echo Python is not installed. Installing Python 3.12 automatically...
    echo Please wait a few minutes...
    echo ========================================================
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    ) else (
        echo.
        echo Could not install Python automatically.
        echo Please install Python from https://www.python.org/downloads/
        echo and make sure to check "Add Python to PATH".
        pause
        exit /b 1
    )
)

:: 4) فحص المكتبات وتثبيتها تلقائياً عند أول تشغيل فقط
"%PY_EXE%" -c "import pymupdf, docx, PIL, ebooklib, arabic_reshaper, bidi, pytesseract" 2>nul
if errorlevel 1 (
    echo ========================================================
    echo First-time setup: Installing required libraries...
    echo Please wait...
    echo ========================================================
    "%PY_EXE%" -m pip install --upgrade pip
    "%PY_EXE%" -m pip install pymupdf python-docx pillow ebooklib arabic-reshaper python-bidi pytesseract
)

:: 5) تشغيل البرنامج
"%PY_EXE%" "%~dp0heritage_book_converter.py"
if errorlevel 1 pause
