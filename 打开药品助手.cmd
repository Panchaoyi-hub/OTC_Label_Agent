@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
python -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 goto use_python
py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 goto use_py
echo 未找到可用的 Python 3.10 或更新版本。
pause
exit /b 1

:use_python
python -X utf8 otc_agent.py
goto done

:use_py
py -3 -X utf8 otc_agent.py

:done
set "agent_exit=%errorlevel%"
if not "%agent_exit%"=="0" pause
exit /b %agent_exit%

