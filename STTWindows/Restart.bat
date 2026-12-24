@echo off
rem Restart STT Dictation, e.g. after changing settings.ini.
call "%~dp0Stop.bat" quiet
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0stt_windows.py"
echo STT Dictation restarted. Wait for the double beep.
timeout /t 3 >nul
