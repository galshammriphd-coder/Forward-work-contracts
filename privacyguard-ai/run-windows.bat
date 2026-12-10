@echo off
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is not installed. Install the LTS version from https://nodejs.org then run this file again.
  pause
  exit /b 1
)
if not exist dist\index.html (
  echo The dist folder is missing. Run: npm install ^&^& npm run build
  pause
  exit /b 1
)
start "" http://127.0.0.1:8080
node serve.mjs
pause
