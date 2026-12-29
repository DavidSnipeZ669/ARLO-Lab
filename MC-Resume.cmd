@echo off
cd /d "%~dp0"
if exist autoplay\STOP del autoplay\STOP
call MC-Autoplay.cmd %*
