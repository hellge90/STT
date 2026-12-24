@echo off
rem Stop STT Dictation until the next restart of Windows (or Restart.bat).
set "PIDFILE=%LOCALAPPDATA%\STTDictation\stt.pid"
if not exist "%PIDFILE%" goto done
set /p STTPID=<"%PIDFILE%"
taskkill /pid %STTPID% /f >nul 2>&1
del "%PIDFILE%" >nul 2>&1
:done
if "%1"=="quiet" goto :eof
echo STT Dictation stopped.
timeout /t 3 >nul
