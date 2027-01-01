#!/usr/bin/env python3
"""STT Dictation for Linux: keeps Whisper loaded, records when told to, and pastes the text into the
focused window. Recording ends after a few seconds of silence, or on the next toggle.

Control it through the Unix socket with `stt-toggle` (toggle | start | stop | cancel).
Settings (environment variables; the STT Dictation window writes them to ~/.config/stt-dictation/stt.env):
  STT_MODEL        auto (picked from this PC's specs, see presets.py), light, balanced, high, or a Whisper model
  STT_LANG         language code or "auto" (default auto)
  STT_LANGS        with auto: only pick among these (default en,no; empty = any language)
  STT_SILENCE      stop after this many seconds of silence (default 2, 0 = off)
  STT_WAKE         yes = also start when you say the wake phrase (default no)
  STT_WAKE_PHRASE  the wake phrase (default Hey dude)
  STT_BEEPS        yes | no (default yes)
  STT_WOW_KEY      enter | space | none: in World of Warcraft, press this first to open the chat (default none = off)
  STT_PASTE        shift-insert | ctrl-v | ctrl-shift-v | none   (default shift-insert)
  STT_DEVICE       auto | cuda | cpu       (default auto: GPU if it works, else CPU)
  STT_MAX_SEC      auto-stop after this many seconds (default 120)
"""
import difflib, fcntl, os, queue, re, shutil, socket, struct, subprocess, threading, time, traceback, wave
import numpy as np
import presets, report

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
SOCK = os.path.join(RUNTIME, "stt.sock")
STATEFILE = os.path.join(RUNTIME, "stt.state")
LASTFILE = os.path.join(RUNTIME, "stt-last.txt")  # the last sentence, for a problem report; in memory only, gone when you log out


def env(name, default):
    return os.environ.get(name, default).strip()


MODEL = env("STT_MODEL", "auto") or "auto"
LANG = env("STT_LANG", "auto") or "auto"
LANGS = [l.strip() for l in env("STT_LANGS", "en,no").split(",") if l.strip()]
PASTE = env("STT_PASTE", "shift-insert")
WOW_KEY = env("STT_WOW_KEY", "none").lower()
DEVICE = env("STT_DEVICE", "auto")
MAX_SEC = float(env("STT_MAX_SEC", "120"))
try:  # seconds of silence that end the recording; 0 = only the hotkey does
    SILENCE = max(0.0, float(env("STT_SILENCE", "2").replace(",", ".")))
except ValueError:
    SILENCE = 2.0
YES = ("yes", "true", "on", "1")
WAKE = env("STT_WAKE_PHRASE", "Hey dude") if env("STT_WAKE", "no").lower() in YES else ""  # "" = off
BEEPS = env("STT_BEEPS", "yes").lower() in YES
RATE = 16000
NO_SPEECH_SEC = 10  # with STT_SILENCE: give up when nobody says anything for this long


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def set_state(s):
    """Tell the STT Dictation window (settings_window.py) how it is going."""
    try:
        with open(STATEFILE, "w") as f:
            f.write(s)
    except OSError:
        pass


# ---------- virtual keyboard (raw /dev/uinput, no root needed with the logind ACL) ----------
EV_SYN, EV_KEY = 0, 1
KEYS = {"shift": 42, "ctrl": 29, "insert": 110, "v": 47, "enter": 28, "space": 57}
COMBOS = {"shift-insert": ["shift", "insert"], "ctrl-v": ["ctrl", "v"],
          "ctrl-shift-v": ["ctrl", "shift", "v"]}


class VirtualKeyboard:
    UI_SET_EVBIT, UI_SET_KEYBIT, UI_DEV_SETUP, UI_DEV_CREATE = 0x40045564, 0x40045565, 0x405C5503, 0x5501

    def __init__(self):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(self.fd, self.UI_SET_EVBIT, EV_KEY)
        for code in KEYS.values():
            fcntl.ioctl(self.fd, self.UI_SET_KEYBIT, code)
        setup = struct.pack("HHHH80sI", 0x06, 0x1234, 0x5678, 1, b"stt-virtual-keyboard", 0)
        fcntl.ioctl(self.fd, self.UI_DEV_SETUP, setup)
        fcntl.ioctl(self.fd, self.UI_DEV_CREATE)

    def _ev(self, typ, code, val):
        os.write(self.fd, struct.pack("llHHi", 0, 0, typ, code, val))

    def combo(self, names):
        for n in names:
            self._ev(EV_KEY, KEYS[n], 1); self._ev(EV_SYN, 0, 0)
            time.sleep(0.008)
        for n in reversed(names):
            self._ev(EV_KEY, KEYS[n], 0); self._ev(EV_SYN, 0, 0)
            time.sleep(0.008)


# ---------- short beeps so you know when it listens ----------
def make_beep(path, freqs, dur=0.07):
    t = np.linspace(0, dur, int(44100 * dur), False)
    sig = np.concatenate([np.sin(2 * np.pi * f * t) * np.hanning(len(t)) for f in freqs])
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes((sig * 0.25 * 32767).astype(np.int16).tobytes())


SND = {k: os.path.join(RUNTIME, f"stt-{k}.wav") for k in ("start", "stop", "cancel")}
make_beep(SND["start"], [660, 990]); make_beep(SND["stop"], [990, 660]); make_beep(SND["cancel"], [300])


def beep(kind):
    if not BEEPS:
        return
    subprocess.Popen(["pw-play", SND[kind]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- clipboard: Wayland (wl-copy) or X11 (xclip) ----------
def copy_text(text):
    """Put text on the clipboard and the primary selection, so both Ctrl+V and Shift+Insert paste it."""
    data = text.encode()
    q = dict(input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        subprocess.run(["wl-copy"], **q)
        subprocess.run(["wl-copy", "--primary"], **q)
    elif shutil.which("xclip"):
        subprocess.run(["xclip", "-selection", "clipboard"], **q)
        subprocess.run(["xclip", "-selection", "primary"], **q)
    else:
        log("no clipboard tool found (install wl-clipboard or xclip)")


# ---------- World of Warcraft ----------
def in_wow():
    """Whether World of Warcraft is the window in use. It runs through Wine, so X11 knows its title, on Wayland too."""
    def xprop(*args):
        return subprocess.run(["xprop", *args], capture_output=True, text=True, timeout=1).stdout
    try:
        window = re.search(r"0x[0-9a-f]+", xprop("-root", "_NET_ACTIVE_WINDOW"))
        return bool(window) and bool(re.search(r'= "World of Warcraft"$', xprop("-id", window[0], "WM_NAME"), re.M))
    except (OSError, subprocess.SubprocessError):  # no xprop, or no X11
        return False


# ---------- microphone ----------
class Mic:
    """Reads the default microphone with pw-record and hands every piece of sound to on_audio."""

    def __init__(self, on_audio):
        self.on_audio, self.proc, self.reader, self.alive = on_audio, None, None, 0.0

    def open(self):
        if self.proc and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen(["pw-record", "--rate", str(RATE), "--channels", "1",
                                      "--format", "f32", "--latency", "20ms", "--raw", "-"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.alive = time.time()
        self.reader = threading.Thread(target=self._read, args=(self.proc,), daemon=True)
        self.reader.start()

    def _read(self, p):
        left = b""
        while chunk := p.stdout.read1(8192):
            data = left + chunk
            n = len(data) // 4 * 4
            left = data[n:]
            self.alive = time.time()
            if n:
                self.on_audio(np.frombuffer(data[:n], dtype=np.float32))

    def close(self):
        p, self.proc = self.proc, None
        if p:
            p.terminate(); p.wait(); self.reader.join(1)


# ---------- Whisper ----------
def whisper(name, **options):
    """Load a model from this PC; only go online if it has not been downloaded yet."""
    from faster_whisper import WhisperModel
    from huggingface_hub.errors import LocalEntryNotFoundError
    try:
        return WhisperModel(name, local_files_only=True, **options)
    except (LocalEntryNotFoundError, FileNotFoundError):
        log(f"downloading model {name}")
        return WhisperModel(name, **options)


def load_model():
    import ctranslate2
    found = presets.saved()
    if not found:  # the first launch, or "Detect again" in the window
        found = presets.detect()
        log("this PC:", found["specs"], "-> picked", found["setting"])
    name, gpu, cpu_name = presets.choose(MODEL, DEVICE, found["setting"], presets.only_english(LANG, LANGS))
    # look for an NVIDIA GPU first: trying the GPU model would download all of it (1.6 GB)
    if gpu and (DEVICE == "cuda" or ctranslate2.get_cuda_device_count() > 0):
        try:
            m = whisper(name, device="cuda", compute_type=presets.COMPUTE["cuda"])
            m.transcribe(np.zeros(RATE, np.float32), beam_size=1)  # warm up CUDA kernels
            presets.card_used(found, True)
            return m, name, "GPU"
        except Exception as e:
            if DEVICE == "cuda":
                raise
            log(f"GPU not used ({e}); running on CPU")
    if gpu:
        presets.card_used(found, False)
    return whisper(cpu_name, device="cpu", compute_type=presets.COMPUTE["cpu"]), cpu_name, "CPU"


# ---------- wake phrase ----------
def after_wake(text):
    """If text starts with the wake phrase (or something that sounds nearly like it), return what
    comes after it, which can be "". Otherwise None."""
    norm = lambda s: re.sub(r"[\W_]+", "", s.lower())
    phrase, words = norm(WAKE), list(re.finditer(r"\S+", text))
    best, end, n = 0.0, 0, len(WAKE.split())
    for k in range(max(1, n - 1), min(len(words), n + 1) + 1):
        score = difflib.SequenceMatcher(None, phrase, norm(text[:words[k - 1].end()])).ratio()
        if score > best:
            best, end = score, words[k - 1].end()
    if not phrase or best < 0.8:
        return None
    rest = text[end:].lstrip(" ,.!?:;-")
    return rest[:1].upper() + rest[1:]


# ---------- main ----------
def main():
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    set_state("loading")
    report.remember(LASTFILE, "")
    t = time.time()
    model, name, where = load_model()
    wake_model = model
    if WAKE and where == "CPU" and not name.startswith(("tiny", "base")):
        # a small, quick model, so listening all the time stays light
        wake_model = whisper("base", device="cpu", compute_type="int8", cpu_threads=2)
    log(f"model {name} on {where} ready in {time.time() - t:.1f}s" + (", wake phrase on" if WAKE else ""))
    kb = None
    if PASTE in COMBOS:
        try:
            kb = VirtualKeyboard()
        except OSError as e:
            log(f"can't press the paste key ({e}): the text is only copied. Log out and back in, or run setup.sh again.")

    # chunks: the recording. heard: what the microphone picks up between recordings (only with a wake
    # phrase, a few seconds at most, never saved). heard_at: position of heard[0], counted in samples.
    lock, chunks, heard, heard_at = threading.Lock(), [], [], [0]
    state = {"rec": False, "started": 0.0, "session": 0, "strip": False, "wake": None}
    jobs = queue.Queue()
    vad = VadOptions(min_speech_duration_ms=150, min_silence_duration_ms=100, speech_pad_ms=0)

    def on_audio(c):
        with lock:
            if state["rec"]:
                chunks.append(c)
            elif WAKE:
                heard.append(c)

    mic = Mic(on_audio)

    if os.path.exists(SOCK):
        os.unlink(SOCK)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    srv.bind(SOCK); os.chmod(SOCK, 0o600)
    srv.settimeout(1)  # wake up every second for the length limit

    def tell(cmd):
        """Send a command to the main loop below, from another thread."""
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(cmd.encode(), SOCK)

    def start(wake=None):
        """wake: None for the hotkey, or (position to record from, whether the phrase must be cut from the text)"""
        with lock:
            chunks.clear()
            if wake:
                skip = max(0, wake[0] - heard_at[0])
                chunks.append(np.concatenate(heard)[skip:] if heard else np.zeros(0, np.float32))
            heard_at[0] += sum(map(len, heard))
            heard.clear()
            state.update(rec=True, strip=bool(wake and wake[1]), session=state["session"] + 1, started=time.time())
        mic.open()
        beep("start")
        log("recording" + (" (wake phrase)" if wake else ""))
        if SILENCE or wake:
            threading.Thread(target=watch_silence, args=(state["session"], SILENCE or 2.0), daemon=True).start()

    def stop(cancel=False):
        if not cancel:
            time.sleep(0.12)  # catch the tail of the last word
        if not WAKE:
            mic.close()
        with lock:
            state["rec"] = False
            audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        if cancel:
            beep("cancel"); log("cancelled"); return
        beep("stop")
        set_state("ready" if len(audio) else "nomic")
        jobs.put((audio, state["strip"]))

    def watch_silence(session, silence):
        """End the recording once this many seconds have passed since the last speech. Uses the speech
        detector that comes with faster-whisper, so background noise doesn't count as talking."""
        try:
            last, begun = None, time.time()  # last: where the last speech ended, in samples
            while True:
                time.sleep(0.2)
                with lock:
                    if state["session"] != session or not state["rec"]:
                        return
                    total, tail, n = sum(map(len, chunks)), [], 0
                    for c in reversed(chunks):
                        tail.append(c); n += len(c)
                        if n >= (silence + 1.5) * RATE:
                            break
                if n < RATE * 0.3:
                    if time.time() - begun > NO_SPEECH_SEC:  # no sound at all: no microphone
                        return tell(f"silence {session}")
                    continue
                speech = get_speech_timestamps(np.concatenate(tail[::-1]), vad)
                if speech:
                    last = max(last or 0, total - n + speech[-1]["end"])
                quiet, limit = (total - last, silence) if last is not None else (total, max(NO_SPEECH_SEC, silence))
                if quiet >= limit * RATE:
                    return tell(f"silence {session}")
        except Exception:  # the hotkey still ends the recording
            log(traceback.format_exc())

    def is_wake(audio):
        """What was said after the wake phrase, or None if the audio doesn't start with it."""
        for lang in ([LANG] if LANG != "auto" else LANGS[:2] or ["en"]):
            segs, _ = wake_model.transcribe(audio, beam_size=1, language=lang, condition_on_previous_text=False,
                                            without_timestamps=True, max_new_tokens=24)
            rest = after_wake(" ".join(s.text.strip() for s in segs))
            if rest is not None:
                return rest
        return None

    def listen_for_wake():
        """Wait for someone to start talking, and check only the first words of each sentence."""
        begin, checked, silent = None, False, False  # begin: where the current sentence began
        while True:
            time.sleep(0.2)
            try:
                if state["rec"]:
                    begin = None
                    continue
                mic.open()  # does nothing while it is running
                if (time.time() - mic.alive > 5) != silent:  # no sound arrives at all: no microphone
                    silent = not silent
                    set_state("nomic" if silent else "ready")
                    log("no microphone" if silent else "microphone is back")
                with lock:
                    audio, at = (np.concatenate(heard) if heard else np.zeros(0, np.float32)), heard_at[0]
                if silent or len(audio) < RATE * 0.5:
                    continue
                end = at + len(audio)
                speech = get_speech_timestamps(audio[-int(3 * RATE):], vad)
                off = max(0, len(audio) - int(3 * RATE))
                quiet = len(audio) - off - speech[-1]["end"] if speech else len(audio)
                if begin is None and speech and quiet < 0.4 * RATE:
                    begin, checked = max(at, at + off + speech[-1]["start"] - int(0.3 * RATE)), False
                    for s in speech[::-1]:  # words with only a short pause between them belong together
                        if at + off + s["end"] > begin - 0.1 * RATE:
                            begin = max(at, min(begin, at + off + s["start"] - int(0.3 * RATE)))
                if begin is None or checked:
                    if quiet >= 0.4 * RATE:
                        begin = None
                    with lock:  # forget what isn't needed
                        while heard and end - heard_at[0] - len(heard[0]) > 2 * RATE and not state["rec"]:
                            heard_at[0] += len(heard.pop(0))
                    continue
                if quiet < 0.4 * RATE and end - begin < 2.5 * RATE:
                    continue  # still saying the first words
                rest = is_wake(audio[begin - at:][:int(3 * RATE)])
                if rest is None:
                    checked = True
                elif not state["rec"]:
                    # only the phrase so far: record from where it ended. More already: keep all, cut it from the text
                    state["wake"] = (begin, True) if rest else (end - quiet, False)
                    tell("wake")
                    time.sleep(0.5)
                    begin = None
            except Exception:
                log(traceback.format_exc()); begin = None; time.sleep(2)

    def worker():
        while True:
            audio, strip = jobs.get()
            try:
                if len(audio) < RATE * 0.3:
                    log("too short" if len(audio) else "no sound from the microphone"); continue
                t0 = time.time()
                lang = None if LANG == "auto" else LANG
                if lang is None and len(LANGS) == 1:
                    lang = LANGS[0]  # nothing to detect, and English-only models can't
                elif lang is None and LANGS:
                    # the wake phrase may be in another language than the message: skip it here
                    _, _, probs = model.detect_language(audio[RATE:] if strip and len(audio) > 2 * RATE else audio)
                    probs = dict(probs)
                    lang = max(LANGS, key=lambda l: probs.get(l, 0.0))
                segs, info = model.transcribe(audio, beam_size=1, vad_filter=True, language=lang,
                                              condition_on_previous_text=False)
                text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.6).strip()
                if strip:
                    rest = after_wake(text)
                    text = text if rest is None else rest
                log(report.heard(len(audio) / RATE, time.time() - t0, info.language, text))
                report.remember(LASTFILE, text)
                if not any(c.isalnum() for c in text):
                    continue  # silence/noise hallucinations like "!!!!" or "..."
                copy_text(text + " ")
                if kb:
                    time.sleep(0.05)
                    if WOW_KEY in ("enter", "space") and in_wow():
                        log(f"World of Warcraft: pressing {WOW_KEY} first")
                        kb.combo([WOW_KEY])
                        time.sleep(0.15)  # the game needs a moment to open the chat box
                    kb.combo(COMBOS[PASTE])
            except Exception:
                log(traceback.format_exc())

    threading.Thread(target=worker, daemon=True).start()
    if WAKE:
        threading.Thread(target=listen_for_wake, daemon=True).start()
    log("listening on", SOCK)
    set_state("ready")

    while True:
        try:
            cmd, _, arg = srv.recv(64).decode().strip().partition(" ")
        except socket.timeout:
            cmd = arg = ""
        try:
            if cmd == "toggle":
                cmd = "stop" if state["rec"] else "start"
            if cmd == "start" and not state["rec"]:
                start()
            elif cmd == "wake" and state["wake"]:
                wake, state["wake"] = state["wake"], None
                if not state["rec"]:
                    start(wake)
            elif cmd == "silence" and state["rec"] and arg == str(state["session"]):
                log("silence: stopped by itself"); stop()
            elif cmd in ("stop", "cancel") and state["rec"]:
                stop(cancel=cmd == "cancel")
            elif state["rec"] and time.time() - state["started"] > MAX_SEC:
                log("max length reached"); stop()
        except Exception:
            log(traceback.format_exc())
            state["rec"] = False


if __name__ == "__main__":
    try:
        main()
    except Exception:
        set_state("error")
        raise
