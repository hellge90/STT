<p align="center"><img src="docs/icon.png" width="96" alt=""></p>

<h1 align="center">STT Dictation</h1>

<p align="center"><b>Talk instead of typing, in any program.</b><br>
Press a key, say it, and your words appear where your cursor is.</p>

<p align="center">Free · Private: your voice never leaves your PC · Works offline · Windows, Mac and Linux</p>

<p align="center"><img src="docs/window.png" width="500" alt="The STT Dictation window on Windows: status, hotkey, languages, silence timer and wake phrase"></p>

## Why you'll like it

- **It works everywhere you can type:** browser, Discord, documents, code editor, game chat.
- **It's private.** Speech is recognized on your own PC with OpenAI's open Whisper model. No account,
  no subscription, and it works without internet once it's installed.
- **It's fast.** About half a second per sentence on an NVIDIA graphics card. No graphics card? It still
  works, with a smaller speech model.
- **It suits your PC.** On Windows and Linux it reads your PC's specs and picks a speech model to match.
  You can change it in the window.
- **It speaks your language.** Tick the ones you use, out of about 100, and it detects which one you're speaking.
- **It's made for gaming too.** In World of Warcraft it opens the chat box, types your message, and can send it.

## What it can do

|  | Windows | Mac | Linux |
| --- | :---: | :---: | :---: |
| Press a key, talk, get text | ✅ | ✅ | ✅ |
| Detects your language | ✅ | ✅ | ✅ |
| Starts by itself with the PC | ✅ | ✅ | ✅ |
| Stops by itself when you go quiet (2 seconds, adjustable) | ✅ | ✅ | ✅ |
| Hands-free: say "Hey dude", or your own phrase (optional) | ✅ | ✅ | ✅ |
| One window for all settings | ✅ | ✅ | ✅ |
| Picks a speech model that suits the PC | ✅ |  | ✅ |
| World of Warcraft chat | ✅ | ✅ | ✅ |

## Install

### Windows 10 and 11

1. [**Download the zip**](https://github.com/hellge90/STT/releases/latest/download/STT-Dictation-Windows.zip) and unzip it.
2. Open the `STTWindows` folder and double-click **Install.bat**. No admin password needed.
   If Windows says "Windows protected your PC", click **More info** → **Run anyway**.
3. When the STT Dictation window says **Ready**, press **F11** and talk.

To change anything later, press the Windows key, type `stt` and press Enter. [More about the Windows version](STTWindows/README.md)

### Mac (Apple Silicon, macOS 14 or later)

Open **Terminal** and paste this:

```bash
mkdir -p ~/Applications && cd ~/Applications && curl -fL https://github.com/hellge90/STT/releases/latest/download/STT-Dictation-Mac.zip -o stt.zip && rm -rf "STT Dictation.app" && ditto -x -k stt.zip . && rm stt.zip && open "STT Dictation.app"
```

Allow the two things macOS asks about (Accessibility and Microphone), then press **Control+Option+D** and talk.
[More about the Mac version](STTMac/README.md)

### Linux

```bash
wget -qO- https://github.com/hellge90/STT/releases/latest/download/STT-Dictation-Linux.tar.gz | tar xz
cd STT-main/STTLinux
./setup.sh
```

When it says **Ready**, press **F11** and talk. To change anything later, open **STT Dictation** from your apps.
[More about the Linux version](STTLinux/README.md)

## How it works

![How it works](STTLinux/how-it-works.png)

## It picks a speech model for your PC

A bigger speech model makes fewer mistakes but needs a stronger PC. On Windows and Linux, STT Dictation reads
how much memory, how many processor threads and which NVIDIA graphics card your PC has, and picks one of three
settings. It only reads the specs: there is no speed test, and nothing is sent anywhere.

| Setting | Picked when | Speech model | Runs on |
|---|---|---|---|
| **Light** | No usable NVIDIA card, less than 3 GB of graphics memory, less than 8 GB of memory, or something can't be read | `base.en` (150 MB), which only knows English. `base` if you tick another language | Processor |
| **Balanced** | NVIDIA card with 3 to 6 GB | `small` (490 MB) | Graphics card |
| **High accuracy** | NVIDIA card with 6 GB or more | `large-v3-turbo` (1.6 GB) | Graphics card |

- **AMD Radeon and Intel graphics cards can't be used.** The speech engine, faster-whisper, only supports NVIDIA
  cards, so those PCs get Light, on the processor.
- **Change it yourself:** under **Speech model** in the STT Dictation window, pick another setting and click
  **Save**. If you pick Balanced or High accuracy without an NVIDIA card, it runs on the processor, which is slower.
- **See what it picked:** the window shows the setting and the specs it is based on. Click **Detect again** after
  changing your PC. For a new NVIDIA card, run the installer again, because it also adds the files the card needs.
- **Your own choice is kept.** A model you picked yourself is never replaced, also when you update.
- **Updating from an older version** with the model on automatic can change your model. Without an NVIDIA card it
  was `small`, which is **Balanced** now: more accurate, but slower than Light.

On a Mac it always uses `small`, unless you name another one in the settings file.

## What gets installed, and from where

The installer is a readable script: [`install.ps1`](STTWindows/install.ps1) on Windows,
[`setup.sh`](STTLinux/setup.sh) on Linux. The Mac app has everything inside except the speech model, and
is built by GitHub with [`build.sh`](STTMac/build.sh). The installers only download from these places:

| What | Why | From | Size |
|---|---|---|---|
| **Python 3.12** (Windows only, if missing) | Runs the program | winget, or [python.org](https://www.python.org/downloads/release/python-31210/) with the signature checked | about 120 MB |
| **[faster-whisper](https://pypi.org/project/faster-whisper/)** | Turns speech into text | [PyPI](https://pypi.org), the standard Python package site | about 300 MB with everything it needs |
| **[numpy](https://pypi.org/project/numpy/)**, **[sounddevice](https://pypi.org/project/sounddevice/)** (Windows) | Handle sound and the microphone | PyPI | included above |
| **[msvc-runtime](https://pypi.org/project/msvc-runtime/)** (Windows only) | Microsoft's own Visual C++ files, which a fresh Windows lacks | PyPI | included above |
| **[nvidia-cublas](https://pypi.org/project/nvidia-cublas-cu12/)**, **[nvidia-cudnn](https://pypi.org/project/nvidia-cudnn-cu12/)** (only with an NVIDIA card) | Let it run on the graphics card | PyPI | about 2 GB |
| **A Whisper speech model** | Knows the languages | [Hugging Face](https://huggingface.co) | see below |

**There are no separate language packs.** One Whisper model knows all the languages, so ticking another
language downloads nothing (except with Light, which starts with an English-only model). Which model you get [depends on your PC](#it-picks-a-speech-model-for-your-pc):

| Model | Used for | Size |
|---|---|---|
| [`large-v3-turbo`](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) | High accuracy | 1.6 GB |
| [`small`](https://huggingface.co/Systran/faster-whisper-small) | Balanced, and Macs | 490 MB |
| [`base.en`](https://huggingface.co/Systran/faster-whisper-base.en) | Light, with only English ticked | 150 MB |
| [`base`](https://huggingface.co/Systran/faster-whisper-base) | Light with other languages, and to listen for the wake phrase when it runs on the processor | 150 MB |

**Where it ends up on Windows:** the program in `%LOCALAPPDATA%\Programs\STTDictation`, the log in
`%LOCALAPPDATA%\STTDictation`, and the speech models in `%USERPROFILE%\.cache\huggingface`. It also adds one
Start menu entry and one startup shortcut. Uninstalling removes all of it except Python.

**On Linux** the program and its Python packages stay in the folder you run it from, and your settings are in
`~/.config/stt-dictation`. `setup.sh` also adds a systemd user service, an app menu entry, the F11 shortcut
(GNOME), and a few small system packages if they're missing, such as `wl-clipboard`. It asks for your password for those, and for a rule that lets it press the paste key.

**On a Mac** everything is in `~/Applications/STT Dictation.app`. Your settings are in
`~/Library/Application Support/STT Dictation`, the log in `~/Library/Logs/STT Dictation`, and the speech models in
`~/.cache/huggingface`. **Uninstall...** in the window removes all of it.

After the install, the program itself needs no internet. On a Mac, the speech model is downloaded the first time you
open the app, and a small one (150 MB) the first time you turn on the wake phrase.

<details>
<summary><b>Set it up by hand instead</b> (copy and paste)</summary>

**Windows**, in PowerShell, with [Python 3.12](https://www.python.org/downloads/release/python-31210/) installed:

```powershell
cd STT-main\STTWindows
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install faster-whisper sounddevice numpy msvc-runtime
# only with an NVIDIA card:
.venv\Scripts\python -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
# opens the window and starts dictation (downloads the speech model the first time)
.venv\Scripts\pythonw settings_window.py
```

**Linux**, on Ubuntu:

```bash
sudo apt install pipewire-bin wl-clipboard python3-venv
cd STT-main/STTLinux
python3 -m venv .venv
.venv/bin/pip install faster-whisper numpy
# downloads the speech model the first time
.venv/bin/python stt_daemon.py
```

Leave that running, and set a keyboard shortcut to run `stt-toggle` in the same folder. To paste the text for
you it needs access to `/dev/uinput`; `setup.sh` step 2 shows the rule for that. Without it, start it with
`STT_PASTE=none` and paste with Ctrl+V.

</details>

## Has it been tested?

| | Tested | Not tested yet |
|---|---|---|
| **Windows** | A fresh Windows 10 in a virtual machine, without a graphics card: install, dictation, silence timer, wake phrase, settings, start with Windows, uninstall | NVIDIA graphics cards, Windows 11, the real World of Warcraft (tried with a stand-in window) |
| **Mac** | Automatically, on GitHub's Macs with macOS 15 and 26: install, dictation, silence timer, wake phrase, changing the hotkey, uninstall, with a computer voice through a virtual microphone | By a person on their own Mac: the permission questions, a real microphone, start at login, the real World of Warcraft |
| **Linux** | A fresh Ubuntu 26.04 in a virtual machine, without a graphics card: install, update from the old version, dictation, silence timer, wake phrase, settings, start at login, uninstall. The previous version is used every day with an NVIDIA card | Other distributions and desktops, the chat box option in the real World of Warcraft (tried with a stand-in window) |

**New: picking the speech model from the PC's specs.** Tested in the Windows 10 and Ubuntu virtual machines without a
graphics card: Light and Balanced, hands-free, **Detect again**, updating and uninstalling. Light was 3 to 4.5 times faster
than Balanced there. On a real NVIDIA card (RTX 3060, Linux) it picks High accuracy, and a 5-second
sentence takes 0.3 seconds with High accuracy and 0.1 with Balanced. Not tested yet: an NVIDIA card on Windows, and smaller
NVIDIA cards.

## Something wrong?

On Windows and Linux, click **Report a problem** in the STT Dictation window. It shows the whole report before you send it:
your system and graphics card, the settings, the speech model, and the last lines of the log.

- **What you dictate is not in it, and not in the log either.** The log only says how long a sentence took and how many
  words it had. Tick **Include the last sentence it typed** if it heard you wrong and you want to show that.
  For that, only the newest sentence is kept on your PC, apart from the log, until you dictate again or it restarts.
- **Send** copies the report and opens GitHub. Press Ctrl+V there, then **Submit**. You need a free GitHub account, and
  everyone can read what is posted there. **Copy** only copies it, so you can send it some other way.

On a Mac, and for anything else, [open an issue](https://github.com/hellge90/STT/issues). Tell us which system and graphics
card you have, what worked and what didn't. The Mac log does contain the sentences you dictated, so remove anything private
before you attach it.

## License

[MIT](LICENSE): free to use, change and share. Built with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [Whisper](https://github.com/openai/whisper).
