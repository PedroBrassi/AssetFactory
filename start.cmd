@echo off
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo Execute .\setup primeiro.
  exit /b 1
)
cd /d "%~dp0"
start "AssetFactory" "%~dp0.venv\Scripts\pythonw.exe" -B -m scripts.desktop_app
