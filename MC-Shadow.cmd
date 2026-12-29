@echo off
cd /d "%~dp0"
"C:\Program Files\Python311\python.exe" -B mc_learn.py watch %*
if errorlevel 1 pause
