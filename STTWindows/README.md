# STT Dictation for Windows (works great in World of Warcraft)

> 🧪 **Test version.** Tested on a fresh Windows 10 without a graphics card (about 3 seconds per
> sentence there). NVIDIA cards, Windows 11 and the real World of Warcraft still need testing. If something doesn't work, or works well, please tell us
> with **Report a problem** in the STT Dictation window.

![How it works](how-it-works.png)

Press **F11** and talk. When you stop talking, your words are typed for you.
In World of Warcraft it opens the chat box and puts the text in it by itself.

It is free and runs entirely on your own PC (OpenAI's Whisper speech recognition).
Nothing is sent to the internet, and there is no account or subscription.

## Install (once)

1. Unzip the download. Don't run it from inside the zip file.
2. Double-click **Install.bat**.
   - If Windows says "Windows protected your PC", click **More info** → **Run anyway**.
   - It installs Python if needed (with winget, or from python.org if winget is missing), downloads the speech model (up to 1.6 GB) and takes a
     few minutes. No admin password is needed.
3. The **STT Dictation** window opens. When it says **Ready**, press F11 and talk.

It starts by itself with Windows from now on. After you log in it can take up to a minute before the
double beep; the hotkey does nothing until then. You can delete the folder you unzipped.

Best with an NVIDIA graphics card (about half a second per sentence). Without one it still
works, using a smaller model.

## Use

| You do | You hear | What happens |
|---|---|---|
| Press **F11** | rising beep | It listens |
| Talk | | |
| Go quiet for 2 seconds, or press **F11** again | falling beep | Text appears where you are typing |

**In World of Warcraft:** just press F11 while playing. *Don't* open the chat box yourself:
it presses Enter for you, pastes the text, and leaves it in the chat box so you can check it.
Press Enter to send. A chat message holds at most 255 characters, so keep it short.

Want it to send right away? Turn on **Send the message right away** in the STT Dictation window.
Long dictation is then split into several messages.

Want it to paste into an open whisper or guild chat line? Open that chat line yourself first, and
turn off **Open the chat box for me**.

Everywhere else (Discord, browser, Notepad) it simply pastes where the cursor is.
Your clipboard is put back the way it was afterwards.

## The STT Dictation window

Press the **Windows key**, type **`stt`** and open **STT Dictation**. Everything is in that one window:

- **Status:** whether it is ready, starting, or needs something from you, and a **Start/Stop** button
- **Hotkey:** click **Change...**, press the key or combination you want (like F9 or Ctrl+Alt+Space)
- **Languages:** tick the ones you speak (about 100 to pick from). With several ticked it detects which
  one you use each time. English by default
- **Stop by itself when I have been quiet for ... seconds:** 2 by default. Set it higher if you like
  to think in the middle of a sentence, or turn it off to always end with the hotkey
- **Also start when I say ...:** hands-free, off by default. See below
- **Speech model:** **Automatic** picks Light, Balanced or High accuracy from your PC's memory and graphics card.
  Pick one yourself to override it. The line below shows what it picked and why, and **Detect again** looks again
- **Sounds** and **World of Warcraft** options
- **Open log**, **Report a problem...** and **Uninstall...**

Click **Save** after a change. You can close the window; dictation keeps running in the background.

### Hands-free: "Hey dude"

Turn on **Also start when I say**, and pick your own phrase if you like. Then say "Hey dude", talk, and
go quiet: the text is typed without the "Hey dude" part. You don't have to wait for the beep.

- The microphone listens all the time while this is on. The sound is checked on your own PC, kept
  for a few seconds in memory at most, and never saved or sent anywhere.
- It uses some processor time whenever someone talks. On a PC without an NVIDIA card it also
  downloads one more small speech model (about 150 MB) the first time.
- It can start by accident if something on your speakers sounds like the phrase. Two or more clear
  words work best. With **Send the message right away** on, that could post something in chat.

## Uninstall

Click **Uninstall...** in the STT Dictation window, or use **Settings → Apps → Installed apps**
(Windows 10: **Apps & features**).

It removes the program, its settings, the shortcuts, the speech models and the log. Python 3.12 stays
installed in case something else uses it; remove it in Settings → Apps if not.

## Files

| File | What it does |
|---|---|
| `Install.bat` | Installs everything and starts it. Run a newer one to update; your settings are kept |
| `Uninstall.bat` | Removes it completely |
| `stt_windows.py` | The program that runs in the background |
| `settings_window.py` | The STT Dictation window |
| `report.py` | Puts together the problem report, without anything private |
| `presets.py` | Reads the PC's specs and picks the speech model. The limits are at the top |
| `settings.ini` | The settings (installed in `%LOCALAPPDATA%\Programs\STTDictation`) |

## Problems?

- **The installer shows a red error:** it says which step failed. Fix that and run `Install.bat`
  again; it continues with what is already installed.
- **Low single beep / nothing happens:** another program uses that key. Pick another in the STT Dictation window.
- **Beeps, but no text:** check the microphone in Windows Settings → System → Sound → Input.
- **It stops while I'm still thinking:** raise the seconds of silence in the STT Dictation window.
- **Too slow, or too many mistakes:** pick another **Speech model** in the STT Dictation window. Light is the fastest,
  High accuracy makes the fewest mistakes.
- **Look at the log:** click **Open log** in the STT Dictation window. It shows the language, the number
  of words and how long each sentence took, but not what you said.
- **Tell us:** click **Report a problem...**. It shows the whole report first, without what you dictated.
- **WoW chat opens but stays empty:** turn on **Open the chat box for me**, and don't have chat open
  before you press F11.

Is this allowed in WoW? It only types chat text for you, one message each time you dictate, much like
Windows' own voice typing (Win+H). It does not play the game for you.
