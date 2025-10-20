@echo off
setlocal enabledelayedexpansion

REM need to install PyInstaller first:  pip install pyinstaller

set ROOT=%~dp0
pushd "%ROOT%src"

REM clean rebuild
if exist dist rmdir /s /q dist
if exist build rmdir /s /q build

pyinstaller --onefile --noconsole ^
  --name "FASTQ_Merger_BGZF" ^
  --add-binary "bin;bin" ^
  tool.py

popd

copy /y "%ROOT%src\\dist\\FASTQ_Merger_BGZF.exe" "%ROOT%"
echo.
echo Finish packaging: %ROOT%FASTQ_Merger_BGZF.exe
pause
