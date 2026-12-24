# STT Dictation for Windows (works great in World of Warcraft)

> 🧪 **Test version.** Tested on a fresh Windows 10 without a graphics card (about 3 seconds per
> sentence there). NVIDIA cards, Windows 11 and the real World of Warcraft still need testing. If something doesn't work, or works well, please tell us
> (Windows version, graphics card, what happened, and the log file
> `%LOCALAPPDATA%\STTDictation\stt.log`).

![How it works](how-it-works.png)

Press **F11**, say something, press **F11** again: your words are typed for you.
In World of Warcraft it opens the chat box and puts the text in it by itself.

It is free and runs entirely on your own PC (OpenAI's Whisper speech recognition).
Nothing is sent to the internet, and there is no account or subscription.

## Install (once)

1. Unzip this folder somewhere it can stay, for example `Documents\STTDictation`.
   Don't run it from inside the zip file.
2. Double-click **Install.bat**.
   - If Windows says "Windows protected your PC", click **More info** → **Run anyway**.
   - It installs Python if needed (with winget, or from python.org if winget is missing), downloads the speech model (up to 1.6 GB) and takes a
     few minutes. No admin password is needed.
3. When you hear a **double beep**, it is ready. From now on it starts by itself with Windows.
   After you log in it can take up to a minute before the double beep; the hotkey does nothing until then.

Best with an NVIDIA graphics card (about half a second per sentence). Without one it still
works, just slower, using a smaller model.

## Use

| You do | You hear | What happens |
|---|---|---|
| Press **F11** | rising beep | It listens |
| Talk | | |
| Press **F11** again | falling beep | Text appears where you are typing |

**In World of Warcraft:** just press F11 while playing. *Don't* open the chat box yourself:
it presses Enter for you, pastes the text, and leaves it in the chat box so you can check it.
Press Enter to send. A chat message holds at most 255 characters, so keep it short.

Want it to send right away? Open `settings.ini`, set `send = yes`, then run **Restart.bat**.
With `send = yes`, long dictation is split into several messages.

Want it to paste into an open whisper or guild chat line? Open that chat line yourself first,
set `open_chat = no` in `settings.ini`, and restart.

Everywhere else (Discord, browser, Notepad) it simply pastes where the cursor is.
Your clipboard is put back the way it was afterwards.

## Find it in the Start menu

STT Dictation has no window of its own: it runs in the background and listens for the hotkey.
Press the **Windows key**, type **`stt`**, and you get:

| Start menu entry | What it does |
|---|---|
| **STT Dictation** | Starts it (only needed if you stopped it) |
| **STT Dictation - Change hotkey** | Opens the window where you pick another key |

Typing **`change hotkey`** finds the hotkey window too. Windows leaves **STT Dictation - Uninstall**
out of the search; it is in the Start menu's list of all apps, under S.

## Change the hotkey

F11 is the default. To use another key, open the Start menu, run
**STT Dictation - Change hotkey** (or double-click **Change hotkey.bat**), press the key or
combination you want (like F9 or Ctrl+Alt+Space), and click **Save**. It switches over right away.

## Settings (`settings.ini`)

Open with Notepad, change, save, then double-click **Restart.bat**.

- `hotkey`: e.g. `F9`, `ctrl+alt+space`, `num0` (easier: use Change hotkey). The chosen key no
  longer reaches other programs while this runs.
- `language`: `auto` picks between the languages in `languages` (English and Norwegian by default).
  Set e.g. `language = en` to always use English.
- `beeps = no` turns the sounds off.

## Uninstall

Open **Settings → Apps → Installed apps** (Windows 10: **Apps & features**), find **STT Dictation**, click **⋯ → Uninstall**.
You can also use **STT Dictation - Uninstall** in the Start menu, or double-click **Uninstall.bat**.

It stops the program and removes the shortcuts, the speech model, the Python environment, the
log and the program's files. The folder goes too, unless you put other files of your own in it.
Python 3.12 stays installed in case something else uses it; remove it in Settings → Apps if not.

## Files

| File | What it does |
|---|---|
| `Install.bat` | Installs everything and starts it |
| `Change hotkey.bat` | Pick a new hotkey by pressing it |
| `Restart.bat` | Restart after changing settings |
| `Stop.bat` | Stop until next Windows start |
| `Uninstall.bat` | Removes it completely (same as Settings → Apps → Uninstall) |
| `stt_windows.py` | The program |
| `change_hotkey.py` | The Change hotkey window |
| `settings.ini` | Your settings |

## Problems?

- **The installer shows a red error:** it says which step failed. Fix that and run `Install.bat`
  again; it continues with what is already installed.
- **Low single beep / nothing happens:** another program uses that key. Use Change hotkey to pick another.
- **Beeps, but no text:** check the microphone in Windows Settings → System → Sound → Input.
- **Look at the log:** press Win+R, type `%LOCALAPPDATA%\STTDictation`, open `stt.log`. It shows
  each sentence it heard and how long it took.
- **WoW chat opens but stays empty:** set `send = no` and `open_chat = yes`, and don't have chat open
  before you press F11.

Is this allowed in WoW? It only types chat text for you, one message per key press, much like
Windows' own voice typing (Win+H). It does not play the game for you.
