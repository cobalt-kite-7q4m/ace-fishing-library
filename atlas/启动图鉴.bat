@echo off
cd /d "%~dp0"
set NO_PROXY=*
set no_proxy=*
set PORT=8800
echo.
echo  Ace Fishing Model Archive
echo  Serving: %CD%
echo  URL    : http://127.0.0.1:%PORT%/index.html
echo.
echo  Keep this window open while browsing. Close it to stop.
echo.
start "" "http://127.0.0.1:%PORT%/index.html"
rem serve.py sends Cache-Control: no-store, so a rebuilt page always shows up.
py -3 serve.py %PORT%
if errorlevel 1 python serve.py %PORT%
if errorlevel 1 py serve.py %PORT%
rem last resort: plain http.server (may be served from browser cache)
if errorlevel 1 py -3 -m http.server %PORT%
echo.
echo  Server stopped. Press any key to close.
pause >nul
