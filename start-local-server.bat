@echo off
rem Misha Oshkanov portfolio — rebuild the examples catalog, then serve locally.
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel%==0 (
  python parser.py
) else (
  py parser.py
)
if errorlevel 1 (
  echo.
  echo Parser failed - see the error above. The site will still try to open with the old catalog.
  echo.
)

start "" http://localhost:8000/
echo.
echo Serving at http://localhost:8000/  -  press Ctrl+C in this window to stop.
echo.
where python >nul 2>nul
if %errorlevel%==0 (
  python server.py 8000
  if errorlevel 1 python -m http.server 8000
) else (
  py server.py 8000
  if errorlevel 1 py -m http.server 8000
)
pause
