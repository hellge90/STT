# STT Dictation

Press a hotkey, talk, press it again, and your words appear where your cursor is.
Voice typing that runs entirely on your own PC with OpenAI's Whisper speech recognition:
free, private (nothing leaves the computer) and fast on an NVIDIA graphics card.

![How it works](STTLinux/how-it-works.png)

## Status

| Version | Folder | Status |
|---|---|---|
| **Linux** | [`STTLinux/`](STTLinux/) | ✅ **Well tested and working nicely.** Very fast and snappy: about half a second from pressing the key to the text appearing. |
| **Windows** | [`STTWindows/`](STTWindows/) | 🧪 **Tested on a fresh Windows 10** (virtual machine, no graphics card): install, dictation, changing the hotkey and uninstall work. Not tested yet: NVIDIA graphics cards, Windows 11 and the real World of Warcraft. Feedback is welcome. |

### Windows testers: feedback wanted

If you try the Windows version, please open an issue and include:

- Windows version (10 or 11) and graphics card (NVIDIA or not)
- whether `Install.bat` finished without errors
- whether the hotkey worked, and in which apps or games
- how long it takes from releasing the hotkey to the text appearing
- the log file, `%LOCALAPPDATA%\STTDictation\stt.log`, if something went wrong

To remove the Windows version: Settings → Apps → Installed apps (Windows 10: Apps & features) → STT Dictation → Uninstall.

## Install

- **Linux:** see [`STTLinux/README.md`](STTLinux/README.md) (`./setup.sh`)
- **Windows:** see [`STTWindows/README.md`](STTWindows/README.md) (double-click `Install.bat`)
  - To change the hotkey afterwards: press the Windows key, type `change hotkey`, press Enter.

## License

[MIT](LICENSE): free to use, change and share.
