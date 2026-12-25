# STT Dictation for Mac

**Press Control+Option+D and talk. When you go quiet, your words appear where your cursor is.**

- **Free and private.** Whisper, OpenAI's open speech recognition model, runs on your own Mac. No account, and
  no internet needed once the speech model is downloaded.
- **Works everywhere you can type:** browser, Discord, documents, code editor, game chat.

You need a Mac with Apple Silicon (M1 or newer) and macOS 14 or later.

## Install

Open **Terminal** (press Command+Space, type `terminal`, press Return) and paste this:

```bash
mkdir -p ~/Applications && cd ~/Applications && curl -fL https://github.com/hellge90/STT/releases/latest/download/STT-Dictation-Mac.zip -o stt.zip && rm -rf "STT Dictation.app" && ditto -x -k stt.zip . && rm stt.zip && open "STT Dictation.app"
```

The app downloads its speech model (490 MB, once). Then macOS asks two questions:

1. **Accessibility:** click **Open System Settings** and turn on **STT Dictation**. This lets it paste the text for
   you. Until you do, the text is only copied, and Command+V pastes it.
2. **Microphone:** asked the first time you dictate. Click **Allow**, then try again.

<details>
<summary><b>Prefer to download the zip yourself?</b></summary>

Get `STT-Dictation-Mac.zip` from the [latest release](https://github.com/hellge90/STT/releases/latest), unzip it and
move **STT Dictation** to Applications. macOS blocks it the first time, because the app isn't registered with Apple
(that costs a yearly fee). Try to open it once, then go to **System Settings > Privacy & Security**, scroll down and
click **Open Anyway**.

</details>

## The window

<img src="../docs/window-mac.png" width="480" alt="The STT Dictation window on a Mac">

Open **STT Dictation** (Command+Space, type `stt`) to see if it's running and to change:

| Setting | What it does |
|---|---|
| **Hotkey** | Click **Change...** and press the key you want |
| **Languages** | Tick the ones you speak, out of about 100, or detect any language |
| **Stop by itself** | After 2 seconds of quiet by default. Turn it off to stop with the hotkey instead |
| **Also start when I say** | Hands-free, off by default. Say "Hey dude", or your own phrase, and then your message. Downloads a small extra model (150 MB) the first time |
| **World of Warcraft** | Opens the chat box for you, and can send the message right away |

Closing the window keeps dictation running in the background. Command+Q quits it. It starts by itself when you log
in; you can turn that off in the window.

With hands-free on, the microphone listens all the time, so macOS shows its orange dot. The sound is checked on your
Mac and thrown away; nothing is saved or sent anywhere.

## Problems?

- **The text isn't pasted:** check **System Settings > Privacy & Security > Accessibility**. After an update, remove
  STT Dictation from that list with the minus button and add it again.
- **"No sound from the microphone":** check **Privacy & Security > Microphone**, and **Sound > Input**.
- **See what it hears:** click **Open log**. It contains the sentences you dictated.
- **Remove it:** click **Uninstall...** in the window. It removes the app, your settings and the speech models.

To update, run the install command again after quitting the app (Command+Q). Your settings are kept.

## Build it yourself

`./build.sh` makes the app from [`stt_mac.py`](stt_mac.py); it needs Python 3.12. The published download is built and
tested on GitHub's Macs, with the steps in [`mac.yml`](../.github/workflows/mac.yml).
