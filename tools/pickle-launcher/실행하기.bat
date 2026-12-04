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

rem ══════════════════════════════════════════════════════════════
rem  파이썬 자동 찾기 — 아래 순서로 확인합니다
rem    [1] PATH 의 python          (Microsoft Store 껍데기 python.exe 는 건너뜀)
rem    [2] py 런처                  (3.12 → 3.11 → 3.10 → 기본 3.x → 기본)
rem    [3] 윈도우 표준 설치 경로    (python.org 설치 파일의 기본 위치)
rem  어떤 후보를 확인했고 왜 안 됐는지는 화면과 로그 파일에 남깁니다.
rem  (파일이 LF 로 바뀌면 call :레이블 이 깨지므로 줄바꿈은 CRLF 로 유지하세요)
rem ══════════════════════════════════════════════════════════════
if not defined TEMP set "TEMP=%~dp0"
set "PYLOG=%TEMP%\pickle_launcher_python_detect.log"
set "TMPOUT=%TEMP%\pickle_launcher_python_out.txt"
set "PYCMD="
set "PYEXE="
set "PYHOW="
set "PYOLD="
set "PYSTORE="
set "TKOK="
> "%PYLOG%" echo [%DATE% %TIME%] 파이썬 탐색 시작

call :detect_python
if not defined PYCMD call :explain_no_python
if not defined PYCMD exit /b 1
call :check_tkinter
if not defined TKOK call :explain_no_tkinter
if not defined TKOK exit /b 1
call :launch_gui
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  파이썬 후보를 순서대로 확인 (찾으면 PYCMD·PYEXE 가 채워집니다)
rem ──────────────────────────────────────────────────────────────
:detect_python
echo  [1/3] PATH 에 등록된 파이썬을 확인합니다...
call :log "[1] PATH 의 python"
where python > "%TMPOUT%" 2>nul
set "HAVEPY=%ERRORLEVEL%"
if "%HAVEPY%"=="0" call :path_found
if not "%HAVEPY%"=="0" call :path_missing
call :try "python" "PATH 의 python"

if not defined PYCMD echo  [2/3] py 런처로 설치된 파이썬을 확인합니다...
if not defined PYCMD call :log "[2] py 런처"
if not defined PYCMD call :try "py -3.12" "py 런처 3.12"
if not defined PYCMD call :try "py -3.11" "py 런처 3.11"
if not defined PYCMD call :try "py -3.10" "py 런처 3.10"
if not defined PYCMD call :try "py -3" "py 런처 기본 3.x"
if not defined PYCMD call :try "py" "py 런처 기본"

if not defined PYCMD echo  [3/3] 윈도우 표준 설치 경로를 확인합니다...
if not defined PYCMD call :log "[3] 표준 설치 경로"
if not defined PYCMD call :try "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "사용자 설치 경로 Python313"
if not defined PYCMD call :try "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "사용자 설치 경로 Python312"
if not defined PYCMD call :try "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "사용자 설치 경로 Python311"
if not defined PYCMD call :try "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" "사용자 설치 경로 Python310"
if not defined PYCMD call :try "C:\Python313\python.exe" "C:\Python313"
if not defined PYCMD call :try "C:\Python312\python.exe" "C:\Python312"
if not defined PYCMD call :try "C:\Python311\python.exe" "C:\Python311"
if not defined PYCMD call :try "C:\Python310\python.exe" "C:\Python310"
if not defined PYCMD call :try "%ProgramFiles%\Python313\python.exe" "Program Files Python313"
if not defined PYCMD call :try "%ProgramFiles%\Python312\python.exe" "Program Files Python312"
if not defined PYCMD call :try "%ProgramFiles%\Python311\python.exe" "Program Files Python311"
if not defined PYCMD call :try "%ProgramFiles%\Python310\python.exe" "Program Files Python310"
if not defined PYCMD call :try "%ProgramFiles(x86)%\Python313\python.exe" "Program Files (x86) Python313"
if not defined PYCMD call :try "%ProgramFiles(x86)%\Python312\python.exe" "Program Files (x86) Python312"
if not defined PYCMD call :try "%ProgramFiles(x86)%\Python311\python.exe" "Program Files (x86) Python311"
if not defined PYCMD call :try "%ProgramFiles(x86)%\Python310\python.exe" "Program Files (x86) Python310"
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  탐색 기록 한 줄을 로그 파일에 남긴다
rem ──────────────────────────────────────────────────────────────
:log
>> "%PYLOG%" echo %~1
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  PATH 에 python 이 있는지 기록 (Store 껍데기면 미리 표시해 둔다)
rem ──────────────────────────────────────────────────────────────
:path_missing
echo         PATH 에 python 이 없습니다.
call :log "    - PATH 에 python 없음"
exit /b 0


:path_found
echo         PATH 에 python 이 있으니 실제로 실행되는지 확인합니다...
type "%TMPOUT%" >> "%PYLOG%"
findstr /i /c:"WindowsApps" "%TMPOUT%" >nul
if not errorlevel 1 set "PYSTORE=1"
if not errorlevel 1 call :log "    - PATH 의 python 은 Microsoft Store 껍데기로 보입니다"
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  후보 하나를 확인한다
rem    %~1 = 실행 명령 또는 설치 경로,  %~2 = 화면에 보여 줄 이름
rem  성공하면 PYCMD(실행 명령)·PYEXE(실행 파일 경로)·PYHOW(찾은 곳)를 채운다.
rem ──────────────────────────────────────────────────────────────
:try
set "CANDQ=%~1"
set "RC="
set "TRYEXE="
set "TRYWHY="
rem 설치 경로 후보인데 파일이 없으면 실행해 보지 않고 건너뛴다
echo %~1 | findstr /i /c:".exe" >nul
if not errorlevel 1 if not exist "%~1" set "TRYWHY=설치돼 있지 않음"
if defined TRYWHY echo        - 건너뜀: %TRYWHY%
if defined TRYWHY call :log "    X %~1 : %TRYWHY%"
if defined TRYWHY exit /b 0
rem 경로에 공백이 있으면(파일이 실제로 있으면) 따옴표로 감싸 실행한다
if exist "%~1" set "CANDQ="%~1""echo        - 확인: %~1
%CANDQ% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 7)" >nul 2>nul
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" call :try_exec
if "%RC%"=="7" set "TRYWHY=파이썬 3.10 미만"
if "%RC%"=="7" set "PYOLD=1"
if not "%RC%"=="0" if not "%RC%"=="7" set "TRYWHY=실행되지 않음 (Microsoft Store 껍데기일 수 있음)"
if not defined TRYEXE if not defined TRYWHY set "TRYWHY=실행 파일 경로를 확인하지 못함"
if defined TRYEXE set "PYCMD=%CANDQ%"
if defined TRYEXE set "PYEXE=%TRYEXE%"
if defined TRYEXE set "PYHOW=%~2"
if defined TRYEXE echo        - 찾았습니다: %TRYEXE%
if defined TRYEXE call :log "    O %~1 : %TRYEXE%"
if not defined TRYEXE echo        - 건너뜀: %TRYWHY%
if not defined TRYEXE call :log "    X %~1 : %TRYWHY%"
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  실제 실행되는 파이썬인지 확인한다
rem  (Microsoft Store 의 껍데기 python.exe 는 WindowsApps 폴더에 있습니다)
rem ──────────────────────────────────────────────────────────────
:try_exec
set "OUT="
%CANDQ% -c "import sys; print(sys.executable)" > "%TMPOUT%" 2>nul
if not "%ERRORLEVEL%"=="0" exit /b 0
set /p OUT=<"%TMPOUT%"
if not defined OUT exit /b 0
echo %OUT% | findstr /i /c:"WindowsApps" >nul
if not errorlevel 1 set "PYSTORE=1"
if not errorlevel 1 exit /b 0
set "TRYEXE=%OUT%"
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  화면 라이브러리(tkinter) 확인
rem ──────────────────────────────────────────────────────────────
:check_tkinter
%PYCMD% -c "import tkinter" >nul 2>nul
if not "%ERRORLEVEL%"=="0" exit /b 0
set "TKOK=1"
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  찾은 파이썬으로 실행기 화면을 띄운다
rem ──────────────────────────────────────────────────────────────
:launch_gui
set "PYVERLINE="
%PYCMD% -c "import sys; print('Python ' + '.'.join(map(str, sys.version_info[:3])))" > "%TMPOUT%" 2>nul
set /p PYVERLINE=<"%TMPOUT%"
echo.
echo  [완료] %PYHOW% 에서 파이썬을 찾았습니다.
echo         %PYVERLINE%
echo         %PYEXE%
>> "%PYLOG%" echo    =^> 사용: %PYVERLINE%  %PYEXE%
echo.

rem ── 콘솔 창 없이 실행 (pythonw). 없으면 콘솔 모드 ─────
set "PYW="
set "RUNNER="
set "RUNCMD=%PYCMD%"
if defined PYEXE set "PYW=%PYEXE:python.exe=pythonw.exe%"
if defined PYW if not "%PYW%"=="%PYEXE%" if exist "%PYW%" set "RUNNER=1"
if defined RUNNER set "RUNCMD="%PYW%""

start "" %RUNCMD% "%~dp0pickle_launcher.py"
if not errorlevel 1 exit /b 0
echo  화면 실행에 실패해 콘솔 모드로 다시 시작합니다.
echo.
%PYCMD% "%~dp0pickle_launcher.py"
echo.
pause
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  모든 후보가 실패했을 때만 설치 안내를 보여 준다
rem ──────────────────────────────────────────────────────────────
:explain_no_python
echo.
echo  [안내] 이 실행기에는 파이썬 3.10 이상이 필요합니다. (pip install 은 필요 없습니다)
echo.
echo   확인한 후보와 결과입니다.
type "%PYLOG%"
echo.
if defined PYOLD echo   - 파이썬은 있지만 3.10 보다 낮은 버전이었습니다. 새 버전을 설치해 주세요.
if defined PYSTORE echo   - Microsoft Store 판 파이썬은 실행되지 않아 건너뛰었습니다. python.org 판을 설치해 주세요.
echo   1) https://www.python.org/downloads/windows/ 에서 최신 3.x 를 받아 설치하세요.
echo   2) 설치 첫 화면의 "Add python.exe to PATH" 를 꼭 체크하세요.
echo   3) 설치가 끝나면 실행하기.bat 을 다시 더블클릭하세요.
echo.
echo   위 목록을 그대로 보내 주시면 원인을 찾기 쉽습니다.
echo   기록 파일: %PYLOG%
echo.
pause
exit /b 0


rem ──────────────────────────────────────────────────────────────
rem  파이썬은 찾았지만 tkinter 가 없을 때
rem ──────────────────────────────────────────────────────────────
:explain_no_tkinter
echo.
echo  [안내] 이 파이썬에는 화면 라이브러리(tkinter)가 없습니다.
echo         %PYEXE%
echo.
echo   python.org 에서 받은 정식 파이썬을 설치하면 tkinter 가 함께 설치됩니다.
echo   (Microsoft Store 판 파이썬은 tkinter 가 빠져 있을 수 있습니다)
echo   설치 주소: https://www.python.org/downloads/windows/
echo.
pause
exit /b 0
