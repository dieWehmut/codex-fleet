@echo off
setlocal
python -B "%~dp0codex-fleet" %*
exit /b %errorlevel%
