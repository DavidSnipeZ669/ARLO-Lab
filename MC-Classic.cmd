@echo off
setlocal
cd /d "%~dp0"
"C:\Program Files\Python311\python.exe" -B -u mc_autoplay.py %*
exit /b %errorlevel%
