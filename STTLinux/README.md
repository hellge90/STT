# STT Dictation for Linux

![How it works](how-it-works.png)

**Press F11 and talk. When you go quiet, your words appear where your cursor is.**

- **Free and private.** Whisper, OpenAI's open speech recognition model, runs on your own PC. No account, and
  no internet needed once it's installed.
- **Works everywhere you can type:** browser, Discord, terminal, code editor, game chat.
- **Fast.** About half a second per sentence on an NVIDIA graphics card. It picks a speech model that suits
  your PC, and a smaller one without such a card.

## Set it up

You need a microphone and PipeWire audio (the default on current Ubuntu, Fedora, Arch, Mint, Pop!_OS, ...).

```bash
wget -qO- https://github.com/hellge90/STT/releases/latest/download/STT-Dictation-Linux.tar.gz | tar xz
cd STT-main/STTLinux
./setup.sh
```

Run them somewhere the folder can stay, such as your home folder: the program runs from there. Setup asks for your password for a few small
system packages and the right to press the paste key, then downloads the speech model. When it says **Ready**,
press F11 and talk. It starts by itself every time you log in.

- **GNOME** (Ubuntu, Fedora Workstation): the F11 shortcut is set up for you.
- **KDE, Xfce, Cinnamon and others:** add one shortcut in your desktop's keyboard settings that runs `stt-toggle`
  from this folder. Setup prints the exact command.

To update, run the same three commands again. Your settings are kept.

## The window

<img src="../docs/window-linux.png" width="420" alt="The STT Dictation window on Ubuntu">

Open **STT Dictation** from your apps (press the Super key and type `stt`). It shows whether dictation is running,
and lets you change:

| Setting | What it does |
|---|---|
| **Hotkey** | Click **Change…** and press the key you want (GNOME) |
| **Languages** | Tick the ones you speak, out of about 100, or detect any language |
| **Stop by itself when I go quiet** | 2 seconds by default. Turn it off to stop with the hotkey instead |
| **Beep** | A rising beep when it starts listening, a falling one when it's done |
| **Also start when I say** | Hands-free, off by default. Say "Hey dude", or your own phrase, and then your message |
| **Speech model** | **Automatic** picks Light, Balanced or High accuracy from your PC's specs ([how](../README.md#it-picks-a-speech-model-for-your-pc)). Pick one yourself to override it, or click **Detect again** |
| **World of Warcraft** | **Open the chat box for me**, off by default. Pick the key that opens chat in your game, Enter or Space |

With hands-free on, the microphone listens all the time. The sound is checked on your PC and thrown away; nothing
is saved or sent anywhere.

**In World of Warcraft** (through Wine or Proton), turn on **Open the chat box for me**. Then press F11 while playing, without
opening the chat yourself: it opens the chat box and pastes the text. Check it and press Enter to send. A chat message holds
at most 255 characters, so keep it short.

The text is pasted through the clipboard, so it replaces what you had copied.

## Problems?

- **Tell us:** click **Report a problem** in the window. It shows the whole report first, without what you dictated.
- **Look at the log:** click **Open log** in the window. It shows the language, the number of words and how long each
  sentence took, but not what you said.
- **No beep:** check the hotkey in the window, and that the status says **Ready**.
- **Beeps, but nothing is pasted:** the text is still on your clipboard, so try Ctrl+V. Log out and back in once
  (so the paste-key permission takes effect), or set `STT_PASTE=ctrl-v` (see below).
- **"No sound from the microphone":** pick the right microphone in your sound settings.
- **Remove it:** click **Uninstall…** in the window, or run `./uninstall.sh --all`. Then delete the folder.

## More settings

These are in `~/.config/stt-dictation/stt.env`. Edit it, then run `systemctl --user restart stt.service`.

| Setting | Default | Meaning |
|---|---|---|
| `STT_PASTE` | `shift-insert` | `ctrl-v` if an app ignores Shift+Insert, `none` for clipboard only |
| `STT_WOW_KEY` | `none` | In World of Warcraft, press `enter` or `space` first to open the chat box |
| `STT_MODEL` | `auto` | Picked from your PC's specs. Or `light`, `balanced`, `high`, or the name of a Whisper model |
| `STT_DEVICE` | `auto` | `cuda` (GPU), `cpu`, or `auto` |
| `STT_MAX_SEC` | `120` | Always stop listening after this long |

## How it works (for the curious)

```
 F11 (desktop shortcut) → stt-toggle → tiny message over a Unix socket
                                        ↓
   stt_daemon.py  (systemd user service, keeps Whisper loaded)
     records the mic with pw-record until you go quiet or press again
     → Whisper turns the audio into text
     → clipboard (wl-copy on Wayland, xclip on X11)
     → a virtual keyboard (/dev/uinput) presses Shift+Insert to paste
```

Pasting instead of typing key by key is what makes it work on Wayland and with any keyboard layout.

| File | Purpose |
|---|---|
| `setup.sh` / `uninstall.sh` | Install and remove |
| `settings_window.py` | The STT Dictation window |
| `stt_daemon.py` | The background program |
| `report.py` | Puts together the problem report, without anything private |
| `presets.py` | Reads the PC's specs and picks the speech model. The limits are at the top |
| `stt-toggle` | What the shortcut runs (`toggle`, `start`, `stop`, `cancel`) |
| `stt.env` | Default settings |

Built with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), PipeWire, GTK and systemd.
