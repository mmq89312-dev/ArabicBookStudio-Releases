@echo off
cd /d "%~dp0"
if "%~1"=="" (set /p F=Drag or paste DOCX path: ) else (set "F=%~1")
python "%~dp0docx_to_epub.py" "%F%"
pause
