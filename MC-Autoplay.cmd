@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--test" (
    "C:\Program Files\Python311\python.exe" -B -m unittest test_general test_autoplay
    exit /b
)
if exist autoplay\STOP (
    echo Stopped. Run MC-Resume.cmd to clear the stop flag.
    exit /b 1
)
"C:\Program Files\Python311\python.exe" -B -u mc_player.py %*
exit /b %errorlevel%

