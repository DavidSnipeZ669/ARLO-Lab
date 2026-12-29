@echo off
setlocal
cd /d "%~dp0"
"C:\Program Files\Python311\python.exe" -B -u mc_actor.py --smoke
if errorlevel 1 goto end
"C:\Program Files\Python311\python.exe" -B -u mc_actor.py --train %*
:end
pause
