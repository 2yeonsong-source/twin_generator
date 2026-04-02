@echo off
cd /d "%~dp0"
set "ROOT=%CD%"

echo.
echo Twin Generator - backend + frontend
echo.
echo IMPORTANT: Open the WEB APP at:
echo   http://127.0.0.1:5173
echo Do NOT use port 8000 for the UI (that is API only).
echo Do NOT open index.html as a file - Vite must be running.
echo.
echo Backend API: http://127.0.0.1:8000/docs
echo.

where py >nul 2>&1
if errorlevel 1 goto NO_PY

where npm >nul 2>&1
if errorlevel 1 goto NO_NPM

if not exist "%ROOT%\frontend\package.json" goto NO_FRONT

if not exist "%ROOT%\frontend\node_modules" (
    echo [First run] npm install in frontend ...
    cd /d "%ROOT%\frontend"
    call npm install
    if errorlevel 1 goto NPM_INSTALL_FAIL
    cd /d "%ROOT%"
)

REM 기본 py 연동(3.11 고정 제거) — 설치된 Python으로 uvicorn 실행
start "Twin-Backend" cmd /k "cd /d ""%ROOT%"" && py -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
timeout /t 2 /nobreak >nul
start "Twin-Frontend" cmd /k "cd /d ""%ROOT%\frontend"" && npm run dev"
echo Waiting for Vite to start (12 seconds)...
timeout /t 12 /nobreak >nul
start "" "http://127.0.0.1:5173/"

echo.
echo If the page fails to load: check the Twin-Frontend window for errors.
echo Then open manually: http://127.0.0.1:5173
echo.
pause
exit /b 0

:NO_PY
echo ERROR: py not found. Install Python 3.10+ or add py to PATH.
pause
exit /b 1

:NO_NPM
echo ERROR: npm not found. Install Node.js or add npm to PATH.
pause
exit /b 1

:NO_FRONT
echo ERROR: missing frontend\package.json
pause
exit /b 1

:NPM_INSTALL_FAIL
echo ERROR: npm install failed. Run manually: cd frontend ^&^& npm install
pause
exit /b 1
