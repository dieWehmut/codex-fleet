@echo off
setlocal
python -B "%~dp0qodercn-fleet" %*
exit /b %errorlevel%
