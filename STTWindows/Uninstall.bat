@echo off
setlocal
rem Remove STT Dictation from this PC. Run by the STT Dictation window and by Settings -> Apps.
rem Removes the program folder (made by Install.bat), shortcuts, Settings -> Apps entry, speech models and log.
set "DIR=%LOCALAPPDATA%\Programs\STTDictation"
set "DATA=%LOCALAPPDATA%\STTDictation"
cd /d "%TEMP%"
title Uninstall STT Dictation

echo This removes STT Dictation from this PC, including your settings.
choice /c YN /m "Remove it now"
if errorlevel 2 exit /b 0

rem Stop it. The name check is there because the number could belong to another program by now.
set "STTPID="
if exist "%DATA%\stt.pid" set /p STTPID=<"%DATA%\stt.pid"
if defined STTPID taskkill /f /fi "PID eq %STTPID%" /fi "IMAGENAME eq pythonw.exe" >nul 2>&1
taskkill /f /fi "WINDOWTITLE eq STT Dictation" /fi "IMAGENAME eq pythonw.exe" >nul 2>&1
timeout /t 1 /nobreak >nul

set "PROGS=%APPDATA%\Microsoft\Windows\Start Menu\Programs"
del "%PROGS%\Startup\STT Dictation.lnk" >nul 2>&1
del "%PROGS%\STT Dictation.lnk" >nul 2>&1
del "%PROGS%\STT Dictation - Change hotkey.lnk" >nul 2>&1
del "%PROGS%\STT Dictation - Uninstall.lnk" >nul 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\STTDictation" /f >nul 2>&1
set "HUB=%USERPROFILE%\.cache\huggingface\hub"
for %%m in (mobiuslabsgmbh--faster-whisper-large-v3-turbo Systran--faster-whisper-small Systran--faster-whisper-base Systran--faster-whisper-base.en) do rmdir /s /q "%HUB%\models--%%m" >nul 2>&1
rmdir /s /q "%DATA%" >nul 2>&1

echo.
echo STT Dictation is removed. Python 3.12 stays installed; remove it in Settings -^> Apps if
echo nothing else uses it.
pause
rem A running .bat can't delete itself, so a small helper removes the program folder a moment later.
set "CLEAN=%TEMP%\stt-dictation-cleanup.bat"
> "%CLEAN%" (
  echo @echo off
  echo timeout /t 2 /nobreak ^>nul
  echo rmdir /s /q "%DIR%" ^>nul 2^>^&1
  echo del "%%~f0" ^>nul 2^>^&1 ^& exit
)
start "" /min cmd /c "%CLEAN%"
exit /b 0
