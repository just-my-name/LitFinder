@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m litfinder %*
if errorlevel 1 pause
