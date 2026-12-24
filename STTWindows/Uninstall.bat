@echo off
rem Remove STT Dictation: stops it, removes the shortcuts, the Python environment and the model.
call "%~dp0Stop.bat" quiet
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\STT Dictation.lnk" >nul 2>&1
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\STT Dictation.lnk" >nul 2>&1
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\STT Dictation - Change hotkey.lnk" >nul 2>&1
rmdir /s /q "%~dp0.venv" >nul 2>&1
rmdir /s /q "%USERPROFILE%\.cache\huggingface\hub\models--mobiuslabsgmbh--faster-whisper-large-v3-turbo" >nul 2>&1
rmdir /s /q "%USERPROFILE%\.cache\huggingface\hub\models--Systran--faster-whisper-small" >nul 2>&1
rmdir /s /q "%LOCALAPPDATA%\STTDictation" >nul 2>&1
echo STT Dictation is removed. You can delete this folder now.
pause
