@echo off
title Al Shifa Medical Company - Real Medical Management System v2.3
cd /d "%~dp0"

rem ---- One-time setup: virtual environment + Desktop shortcut ----
rem Later launches detect .venv and .setup-done and skip straight to the app.
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating virtual environment ^(one time only^)...
  where python >nul 2>nul
  if %errorlevel%==0 (
    python -m venv .venv
  ) else (
    py -3 -m venv .venv
  )
  if not exist ".venv\Scripts\python.exe" (
    echo.
    echo ERROR: Could not create the virtual environment.
    echo Install Python 3 from python.org and tick "Add Python to PATH", then run this again.
    pause
    exit /b 1
  )
)

if not exist ".setup-done" (
  echo First run: creating Desktop shortcut ^(one time only^)...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Al Shifa Medical System v2.lnk'); $s.TargetPath='%~dp0RUN-Al-Shifa.bat'; $s.WorkingDirectory='%~dp0'; $s.Description='Al Shifa Medical Company - Real Medical Management System v2.3'; $s.Save()"
  echo setup complete> ".setup-done"
)

rem ---- Launch at the LOGIN screen (real session; Logout ends it) ----
rem Demo view with sample sales (no login):  .venv\Scripts\python.exe app.py --demo
".venv\Scripts\python.exe" app.py
if %errorlevel% neq 0 pause
