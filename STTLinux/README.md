# STT Dictation for Linux

![How it works](how-it-works.png)

**Press F11, talk, press F11 again, and your words appear where your cursor is.**
That's the whole thing.

## What it is, and why you'll like it

This is voice typing that runs entirely on your own PC. It uses Whisper, OpenAI's open speech
recognition model, on your graphics card, so:

- **It's free.** No account, no subscription, no API key, no "free tier".
- **It's private.** Nothing leaves your computer. It even works with the internet unplugged.
- **It's fast.** The model stays loaded in the background, so about half a second after you
  press the key, the text is there.
- **It's accurate.** It's the same large Whisper model the paid services use. It handles normal
  speech, punctuation, English and Norwegian (it picks the language by itself), and æøå.
- **It works everywhere.** Browser, Discord, terminal, code editor, game chat: anywhere you can
  type, you can talk instead.
- **It stays out of your way.** No window and no tray icon, just a beep when it starts
  listening and another when it's done.

Why bother? Talking is about three times faster than typing. Long messages, notes, search
queries, replying to friends while your hands are busy: press, talk, done. Once you're used to
it, typing long things by hand feels slow.

I built it for my own Linux PC and use it all the time. This is the same thing, packed up so
one script sets it all up for you.

## Set it up

You need a Linux PC with:
- a microphone
- PipeWire audio (the default on current Ubuntu, Fedora, Arch, Mint, Pop!_OS, ...)
- ideally an NVIDIA graphics card with its driver installed. It still works without one,
  just slower: put `STT_MODEL=small` in `stt.env`.

Unzip the folder somewhere it can stay, then:

```bash
cd STTDictation
./setup.sh
```

It asks for your password once (to install a few small packages), downloads the speech model
(about 1.6 GB, only once), and starts it. When it says **Ready**, press F11 and talk.

- **GNOME** (Ubuntu, Fedora Workstation): the F11 shortcut is set up for you.
  For another key: `STT_KEY="<Ctrl><Alt>space" ./setup.sh`
- **KDE, Xfce, Cinnamon and others:** the script prints the one shortcut to add by hand. In your
  keyboard settings, add a custom shortcut that runs `stt-toggle` from this folder.

It starts by itself every time you log in. You can run `./setup.sh` again at any time; it skips
what's already done.

## Use

| You do | You hear | What happens |
|---|---|---|
| Press **F11** | rising beep | It listens |
| Talk | | |
| Press **F11** again | falling beep | The text is pasted where your cursor is |

The text is pasted through the clipboard, so it also replaces what you had copied.

## Settings (`stt.env`)

Edit the file, then run `systemctl --user restart stt.service`.

| Setting | Default | Meaning |
|---|---|---|
| `STT_LANG` | `auto` | Always one language: `en`, `no`, `de`, ... |
| `STT_LANGS` | `en,no` | With `auto`: only choose among these |
| `STT_PASTE` | `shift-insert` | `ctrl-v` if an app ignores Shift+Insert, `none` for clipboard only |
| `STT_MODEL` | `large-v3-turbo` | `small` or `base` for PCs without an NVIDIA card (then run `./setup.sh` again) |
| `STT_DEVICE` | `auto` | `cuda` (GPU), `cpu`, or `auto` |
| `STT_MAX_SEC` | `120` | Stop listening on its own after this long |

## Problems?

- **See what it hears:** `journalctl --user -u stt.service -f` shows each sentence, the language
  and how long it took.
- **No beep:** check the shortcut, and that it runs: `systemctl --user status stt.service`
- **Beeps, but nothing is pasted:** the text is still on your clipboard, so try Ctrl+V. Set
  `STT_PASTE=ctrl-v`, or log out and back in once (so the paste-key permission takes effect).
- **Empty results:** check your microphone in the sound settings.
- **Remove it:** `./uninstall.sh` (add `--all` to also delete the model and Python files).

## How it works (for the curious)

```
 F11 (desktop shortcut) → stt-toggle → tiny message over a Unix socket
                                        ↓
   stt_daemon.py  (systemd user service, Whisper kept loaded on the GPU)
     1st press: records the mic with pw-record, beeps
     2nd press: Whisper turns the audio into text
                → clipboard (wl-copy on Wayland, xclip on X11)
                → a virtual keyboard (/dev/uinput) presses Shift+Insert to paste
```

Pasting instead of typing key by key is what makes it work on Wayland and with any keyboard
layout. The daemon also filters out the words Whisper tends to invent from silence.

| File | Purpose |
|---|---|
| `setup.sh` / `uninstall.sh` | Install and remove |
| `stt_daemon.py` | The background program |
| `stt-toggle` | What the shortcut runs (`toggle`, `start`, `stop`, `cancel`) |
| `stt.env` | Settings |

Built with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), PipeWire, and systemd.
