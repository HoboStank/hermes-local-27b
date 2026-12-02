@echo off
rem One-click install of Mirai (local) + Kintsugi (local) for the Hermes desktop app. Read README.md first.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
