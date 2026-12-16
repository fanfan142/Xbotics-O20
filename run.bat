@echo off
chcp 65001 >nul
setlocal EnableExtensions
set "EXIT_CODE=1"

where py >nul 2>nul
if not errorlevel 1 (
    for %%V in (3.13 3.12 3.11 3.10) do (
        call :select_py %%V
        if not errorlevel 1 goto launch_py
    )
)

where python >nul 2>nul
if errorlevel 1 goto no_python
python "%~dp0run_console.py"
set "EXIT_CODE=%errorlevel%"
goto finish

:launch_py
py -%PY_VERSION% "%~dp0run_console.py"
set "EXIT_CODE=%errorlevel%"
goto finish

:no_python
echo 启动失败：未找到 64 位 Python 3.10 至 3.13。
pause >nul
exit /b 1

:finish
if not "%EXIT_CODE%"=="0" (
    echo.
    echo 启动未完成，错误码 %EXIT_CODE%。
    pause >nul
)
exit /b %EXIT_CODE%

:select_py
py -%1 -c "import struct; raise SystemExit(struct.calcsize('P') != 8)" >nul 2>nul
if errorlevel 1 exit /b 1
set "PY_VERSION=%1"
exit /b 0
