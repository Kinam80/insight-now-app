@echo off
chcp 65001 >nul
setlocal enableextensions
cd /d "%~dp0"

rem ── 한글 출력·파이썬 입출력 인코딩 고정 ─────────────────────
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

echo.
echo  피클 원클릭 설치·실행기를 시작합니다...
echo.

rem ── 쓸 수 있는 파이썬 찾기 (py 런처 우선, 없으면 python) ───
set "PYCMD="
where py >nul 2>nul
if not errorlevel 1 set "PYCMD=py -3"
if not defined PYCMD (
  where python >nul 2>nul
  if not errorlevel 1 set "PYCMD=python"
)
if not defined PYCMD goto nopython

rem ── 파이썬 3.10 이상인지 확인 ───────────────────────────────
%PYCMD% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto oldpython

rem ── 화면 라이브러리(tkinter)가 있는지 확인 ──────────────────
%PYCMD% -c "import tkinter" >nul 2>nul
if errorlevel 1 goto notk

rem ── 콘솔 창 없이 실행 (pyw / pythonw). 없으면 콘솔 모드 ─────
set "RUNNER="
where pyw >nul 2>nul
if not errorlevel 1 set "RUNNER=pyw -3"
if not defined RUNNER (
  where pythonw >nul 2>nul
  if not errorlevel 1 set "RUNNER=pythonw"
)
if not defined RUNNER set "RUNNER=%PYCMD%"

start "" %RUNNER% "%~dp0pickle_launcher.py"
if errorlevel 1 (
  echo  화면 실행에 실패해 콘솔 모드로 다시 시작합니다.
  echo.
  %PYCMD% "%~dp0pickle_launcher.py"
  echo.
  pause
)
exit /b 0

:nopython
echo  [안내] 이 실행기에는 파이썬 3.10 이상이 필요합니다. (pip install 은 필요 없습니다)
echo.
echo   1) https://www.python.org/downloads/windows/ 에서 최신 3.x 를 받아 설치하세요.
echo   2) 설치 첫 화면의 "Add python.exe to PATH" 를 꼭 체크하세요.
echo   3) 설치가 끝나면 이 파일(실행하기.bat)을 다시 더블클릭하세요.
echo.
pause
exit /b 1

:oldpython
echo  [안내] 설치된 파이썬 버전이 낮습니다. 3.10 이상이 필요합니다.
echo.
echo   설치된 버전 확인 : py --version
echo   새 버전 설치     : https://www.python.org/downloads/windows/
echo.
pause
exit /b 1

:notk
echo  [안내] 이 파이썬에는 화면 라이브러리(tkinter)가 없습니다.
echo.
echo   python.org 에서 받은 정식 파이썬을 설치하면 tkinter가 함께 설치됩니다.
echo   (Microsoft Store 판 파이썬은 tkinter가 빠져 있을 수 있습니다)
echo   설치 주소: https://www.python.org/downloads/windows/
echo.
pause
exit /b 1
