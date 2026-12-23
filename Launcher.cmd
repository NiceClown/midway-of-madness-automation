@echo off
setlocal
pushd "%~dp0"
where pythonw.exe >nul 2>nul
if errorlevel 1 (
    python.exe -B -X utf8 launcher.py
    if errorlevel 1 pause
) else (
    start "" pythonw.exe -B -X utf8 "%~dp0launcher.py"
)
popd
endlocal
