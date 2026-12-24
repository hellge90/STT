@echo off
setlocal
rem Remove STT Dictation from this PC. Also run by Settings -> Apps -> STT Dictation -> Uninstall.
rem It stops it and removes the shortcuts, the Settings -> Apps entry, the Python environment,
rem the speech model, the log, and its own files. Other files in this folder are left alone.
set "DIR=%~dp0"
set "DIR=%DIR:~0,-1%"
cd /d "%TEMP%"

echo This removes STT Dictation from this PC.
choice /c YN /m "Remove it now"
if errorlevel 2 exit /b 0

call "%DIR%\Stop.bat" quiet
set "PROGS=%APPDATA%\Microsoft\Windows\Start Menu\Programs"
del "%PROGS%\Startup\STT Dictation.lnk" >nul 2>&1
del "%PROGS%\STT Dictation.lnk" >nul 2>&1
del "%PROGS%\STT Dictation - Change hotkey.lnk" >nul 2>&1
del "%PROGS%\STT Dictation - Uninstall.lnk" >nul 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\STTDictation" /f >nul 2>&1
rmdir /s /q "%DIR%\.venv" >nul 2>&1
rmdir /s /q "%DIR%\__pycache__" >nul 2>&1
rmdir /s /q "%USERPROFILE%\.cache\huggingface\hub\models--mobiuslabsgmbh--faster-whisper-large-v3-turbo" >nul 2>&1
rmdir /s /q "%USERPROFILE%\.cache\huggingface\hub\models--Systran--faster-whisper-small" >nul 2>&1
rmdir /s /q "%LOCALAPPDATA%\STTDictation" >nul 2>&1

rem A running .bat can't delete itself, so a small helper removes the program files
rem (and the folder, if nothing else is in it) a moment after this window closes.
set "CLEAN=%TEMP%\stt-dictation-cleanup.bat"
> "%CLEAN%" (
  echo @echo off
  echo timeout /t 2 /nobreak ^>nul
  for %%f in ("Change hotkey.bat" "Install.bat" "install.ps1" "Restart.bat" "Stop.bat" "settings.ini" "stt_windows.py" "change_hotkey.py" "README.md" "how-it-works.png" "how-it-works.svg" "Uninstall.bat") do echo del /f /q "%DIR%\%%~f" ^>nul 2^>^&1
  echo rmdir "%DIR%" ^>nul 2^>^&1
  echo del "%%~f0" ^>nul 2^>^&1 ^& exit
)

echo.
echo STT Dictation is removed. Python 3.12 stays installed; remove it in Settings -^> Apps if
echo nothing else uses it.
pause
start "" /min cmd /c "%CLEAN%"
exit /b 0
