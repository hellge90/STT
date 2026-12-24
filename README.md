# STT Dictation

Press a hotkey, talk, press it again, and your words appear where your cursor is.
Voice typing that runs entirely on your own PC with OpenAI's Whisper speech recognition:
free, private (nothing leaves the computer) and fast on an NVIDIA graphics card.

![How it works](STTLinux/how-it-works.png)

## Status

| Version | Folder | Status |
|---|---|---|
| **Linux** | [`STTLinux/`](STTLinux/) | ✅ **Well tested and working nicely.** Very fast and snappy: about half a second from pressing the key to the text appearing. |
| **Windows** | [`STTWindows/`](STTWindows/) | 🧪 **Needs testing.** It works, but it hasn't been tested much on real Windows PCs yet. Test feedback is needed to improve it. |

### Windows testers: feedback wanted

If you try the Windows version, please open an issue and include:

- Windows version (10 or 11) and graphics card (NVIDIA or not)
- whether `Install.bat` finished without errors
- whether the hotkey worked, and in which apps or games
- how long it takes from releasing the hotkey to the text appearing
- the log file, `%LOCALAPPDATA%\STTDictation\stt.log`, if something went wrong

Known gap: the Windows version doesn't show up in Settings → Apps yet. To remove it, run
`Uninstall.bat` in the install folder, then delete the folder.

## Install

- **Linux:** see [`STTLinux/README.md`](STTLinux/README.md) (`./setup.sh`)
- **Windows:** see [`STTWindows/README.md`](STTWindows/README.md) (double-click `Install.bat`)
