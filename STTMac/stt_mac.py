"""STT Dictation for Mac: press a hotkey (or say "Hey dude") and talk. When you go quiet, the text is pasted
where your cursor is. Runs Whisper locally (free, offline). One app: this window plus the background work.
Closing the window keeps dictation running; Cmd+Q quits it. build.sh turns this file into STT Dictation.app."""
import configparser, ctypes, ctypes.util, difflib, math, os, plistlib, queue, re, shutil, struct, subprocess, sys
import multiprocessing, tempfile, threading, time, traceback, wave
from ctypes import c_bool, c_char_p, c_double, c_int32, c_long, c_uint16, c_uint32, c_uint64, c_void_p

# The speech engine starts a small helper process with this same app file. This line makes that one be the
# helper and nothing else; without it, the whole app would open again.
multiprocessing.freeze_support()

APP_ID = "io.github.hellge90.STTDictation"
TITLE = "STT Dictation"
HOME = os.path.expanduser("~")
DATA = os.path.join(HOME, "Library", "Application Support", TITLE)
LOGDIR = os.path.join(HOME, "Library", "Logs", TITLE)
INI, LOGFILE = os.path.join(DATA, "settings.ini"), os.path.join(LOGDIR, "stt.log")
AGENT = os.path.join(HOME, "Library", "LaunchAgents", APP_ID + ".plist")
# .../STT Dictation.app when running as an app, None when run as a plain script
BUNDLE = os.path.abspath(os.path.join(os.path.dirname(sys.executable), "..", "..")) if getattr(sys, "frozen", False) else None
RATE = 16000
NO_SPEECH_SEC = 10  # with the silence timer: give up when nobody says anything for this long
os.makedirs(DATA, exist_ok=True)
os.makedirs(LOGDIR, exist_ok=True)
LOG = open(LOGFILE, "a", encoding="utf-8", buffering=1)
if BUNDLE:  # an app has no console: send library output to the log
    sys.stdout = sys.stderr = LOG


def log(*a):
    LOG.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


# ---------- settings.ini (edited line by line, so the comments in it stay) ----------
DEFAULT_INI = """# Settings for STT Dictation. The easy way to change them is the STT Dictation window.
# If you edit this file yourself, quit the app (Cmd+Q) and open it again afterwards.
[general]
hotkey = ctrl+alt+d
# auto = small. Or name another Whisper model: base, medium, large-v3-turbo
model = auto
# language code (en, no, ...) or auto
language = auto
# with auto: only choose among these languages (empty = any language)
languages = en,no
# stop by itself after this many seconds of silence (0 = only when you press the hotkey again)
stop_after_silence = 2
beeps = yes
max_seconds = 120
start_at_login = yes

[wake]
# hands-free: also start when you say the phrase. The microphone then listens all the time; nothing is saved.
enabled = no
phrase = Hey dude

[wow]
# World of Warcraft: press Enter first to open the chat box, and send the message right away
open_chat = yes
send = no
"""


def with_setting(text, section, key, value):
    line = f"{key} = {value}".rstrip()
    m = re.search(rf"^\[{section}\][^\n]*\n?", text, re.M)
    if not m:
        return text.rstrip() + f"\n\n[{section}]\n{line}\n"
    end = re.search(r"^\[", text[m.end():], re.M)
    end = m.end() + end.start() if end else len(text)
    body, n = re.subn(rf"^{key}[ \t]*=[^\n]*", lambda _: line, text[m.end():end], count=1, flags=re.M)
    return text[:m.end()] + (body if n else f"{line}\n{body}") + text[end:]


def write_settings(values):
    text = open(INI, encoding="utf-8").read()
    for (section, key), value in values.items():
        text = with_setting(text, section, key, value)
    with open(INI + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(INI + ".new", INI)


class Settings:
    def __init__(self):
        if not os.path.exists(INI):
            with open(INI, "w", encoding="utf-8") as f:
                f.write(DEFAULT_INI)
        self.load()

    def load(self):
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(INI, encoding="utf-8")
        get = lambda s, k, d: cfg.get(s, k, fallback=d).strip()

        def yes(s, k, d):
            return get(s, k, "yes" if d else "no").lower() in ("yes", "true", "on", "1")

        def number(s, k, d):
            try:
                return max(0.0, float(get(s, k, str(d)).replace(",", ".")))
            except ValueError:
                return d

        self.hotkey = get("general", "hotkey", "ctrl+alt+d") or "ctrl+alt+d"
        self.model = get("general", "model", "auto") or "auto"
        self.lang = get("general", "language", "auto") or "auto"
        self.langs = [l.strip() for l in get("general", "languages", "en,no").split(",") if l.strip()]
        self.silence = number("general", "stop_after_silence", 2.0)
        self.beeps = yes("general", "beeps", True)
        self.max_sec = number("general", "max_seconds", 120.0) or 120.0
        self.login = yes("general", "start_at_login", True)
        self.wake_on = yes("wake", "enabled", False)
        self.phrase = get("wake", "phrase", "Hey dude") or "Hey dude"
        self.open_chat, self.send = yes("wow", "open_chat", True), yes("wow", "send", False)


# ---------- macOS: hotkey, paste key, permissions (plain C calls, no extra packages) ----------
Carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
AppServices = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
CF = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
objc = ctypes.CDLL(ctypes.util.find_library("objc"))

KEYCODES = {  # position on the keyboard -> name
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c", 9: "v", 11: "b", 12: "q", 13: "w",
    14: "e", 15: "r", 16: "y", 17: "t", 18: "1", 19: "2", 20: "3", 21: "4", 22: "6", 23: "5", 25: "9", 26: "7",
    28: "8", 29: "0", 31: "o", 32: "u", 34: "i", 35: "p", 37: "l", 38: "j", 40: "k", 45: "n", 46: "m",
    36: "enter", 48: "tab", 49: "space", 51: "delete", 115: "home", 116: "pageup", 119: "end", 121: "pagedown",
    122: "f1", 120: "f2", 99: "f3", 118: "f4", 96: "f5", 97: "f6", 98: "f7", 100: "f8", 101: "f9", 109: "f10",
    103: "f11", 111: "f12", 105: "f13", 107: "f14", 113: "f15", 106: "f16", 64: "f17", 79: "f18", 80: "f19"}
CODES = {v: k for k, v in KEYCODES.items()}
MODS = {"cmd": 0x100, "shift": 0x200, "alt": 0x800, "ctrl": 0x1000}
SYMBOLS = {"ctrl": "Control", "alt": "Option", "shift": "Shift", "cmd": "Command"}


def pretty(hk):
    return "+".join(SYMBOLS.get(p, p.upper() if len(p) < 4 else p.capitalize()) for p in hk.split("+"))


class EventTypeSpec(ctypes.Structure):
    _fields_ = [("cls", c_uint32), ("kind", c_uint32)]


class EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", c_uint32), ("id", c_uint32)]


HANDLER = ctypes.CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)
Carbon.GetApplicationEventTarget.restype = c_void_p
Carbon.InstallEventHandler.argtypes = [c_void_p, HANDLER, ctypes.c_ulong, ctypes.POINTER(EventTypeSpec), c_void_p, c_void_p]
Carbon.RegisterEventHotKey.argtypes = [c_uint32, c_uint32, EventHotKeyID, c_void_p, c_uint32, ctypes.POINTER(c_void_p)]
Carbon.UnregisterEventHotKey.argtypes = [c_void_p]


class Hotkey:
    """A system-wide hotkey. Needs no permission, and macOS keeps the key away from other apps."""

    def __init__(self, on_press):
        self.ref = None
        self.handler = HANDLER(lambda *_: (on_press(), 0)[1])  # kept here so it isn't garbage collected
        spec = EventTypeSpec(int.from_bytes(b"keyb", "big"), 5)  # kEventHotKeyPressed
        Carbon.InstallEventHandler(Carbon.GetApplicationEventTarget(), self.handler, 1, ctypes.byref(spec), None, None)

    def set(self, hk):
        self.clear()
        parts = hk.lower().replace(" ", "").replace("option", "alt").replace("control", "ctrl").replace("command", "cmd").split("+")
        if parts[-1] not in CODES or any(p not in MODS for p in parts[:-1]):
            return False
        ref = c_void_p()
        err = Carbon.RegisterEventHotKey(CODES[parts[-1]], sum(MODS[p] for p in set(parts[:-1])),
                                         EventHotKeyID(int.from_bytes(b"STTd", "big"), 1),
                                         Carbon.GetApplicationEventTarget(), 0, ctypes.byref(ref))
        self.ref = None if err else ref
        return not err

    def clear(self):
        if self.ref:
            Carbon.UnregisterEventHotKey(self.ref)
            self.ref = None


AppServices.CGEventCreateKeyboardEvent.restype = c_void_p
AppServices.CGEventCreateKeyboardEvent.argtypes = [c_void_p, c_uint16, c_bool]
AppServices.CGEventSetFlags.argtypes = [c_void_p, c_uint64]
AppServices.CGEventPost.argtypes = [c_uint32, c_void_p]
AppServices.AXIsProcessTrusted.restype = c_bool
AppServices.AXIsProcessTrustedWithOptions.restype = c_bool
AppServices.AXIsProcessTrustedWithOptions.argtypes = [c_void_p]
CF.CFRelease.argtypes = [c_void_p]
CF.CFDictionaryCreate.restype = c_void_p
CF.CFDictionaryCreate.argtypes = [c_void_p, c_void_p, c_void_p, c_long, c_void_p, c_void_p]


def press(name, cmd=False):
    for down in (True, False):
        e = AppServices.CGEventCreateKeyboardEvent(None, CODES[name], down)
        AppServices.CGEventSetFlags(e, 0x100000 if cmd else 0)  # only Command, even if the hotkey is still held
        AppServices.CGEventPost(0, e)
        CF.CFRelease(e)
        time.sleep(0.02)


def may_paste():
    return AppServices.AXIsProcessTrusted()


def ask_to_paste():
    """Shows the macOS question about Accessibility, which is what lets an app press keys."""
    key = c_void_p.in_dll(AppServices, "kAXTrustedCheckOptionPrompt")
    true = c_void_p.in_dll(CF, "kCFBooleanTrue")
    d = CF.CFDictionaryCreate(None, ctypes.byref(key), ctypes.byref(true), 1, None, None)
    AppServices.AXIsProcessTrustedWithOptions(d)
    CF.CFRelease(d)


objc.objc_getClass.restype = objc.sel_registerName.restype = c_void_p
objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [c_char_p]
ctypes.CDLL("/System/Library/Frameworks/AVFoundation.framework/AVFoundation")
CF.CFStringCreateWithCString.restype = c_void_p
CF.CFStringCreateWithCString.argtypes = [c_void_p, c_char_p, c_uint32]
AUDIO = CF.CFStringCreateWithCString(None, b"soun", 0x08000100)  # AVMediaTypeAudio


def mic_denied():
    """True if the microphone was refused in System Settings. macOS then sends pure silence, without an error."""
    status = ctypes.CFUNCTYPE(c_long, c_void_p, c_void_p, c_void_p)(("objc_msgSend", objc))
    return status(objc.objc_getClass(b"AVCaptureDevice"), objc.sel_registerName(b"authorizationStatusForMediaType:"),
                  AUDIO) in (1, 2)  # restricted, denied


def show_in_dock(show):
    """With the window closed, the app works in the background without a Dock icon."""
    send = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p)(("objc_msgSend", objc))
    policy = ctypes.CFUNCTYPE(c_bool, c_void_p, c_void_p, c_long)(("objc_msgSend", objc))
    app = send(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
    policy(app, objc.sel_registerName(b"setActivationPolicy:"), 0 if show else 1)


def frontmost_app():
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
        out = subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True, timeout=2).stdout
        return out.split("=")[-1].strip().strip('"')
    except (OSError, subprocess.SubprocessError):
        return ""


UTF8 = dict(os.environ, LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8")


def get_clipboard():
    return subprocess.run(["pbpaste"], capture_output=True, env=UTF8).stdout


def set_clipboard(data):
    subprocess.run(["pbcopy"], input=data, env=UTF8)


WOW_LIMIT = 255  # WoW's chat box holds at most 255 characters


def split_words(text, limit):
    parts, cur = [], ""
    for w in text.split():
        while len(w) > limit:
            if cur:
                parts.append(cur); cur = ""
            parts.append(w[:limit]); w = w[limit:]
        if len(cur) + len(w) + (1 if cur else 0) > limit:
            parts.append(cur); cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        parts.append(cur)
    return parts


def paste(text, cfg):
    if not may_paste():
        set_clipboard((text + " ").encode())
        return "copied only: not allowed to paste yet"
    old, app = get_clipboard(), frontmost_app()
    if "World of Warcraft" in app:
        parts = split_words(text, WOW_LIMIT)
        if not cfg.send:
            parts = parts[:1]  # one chat box can only hold the first 255 characters
        for part in parts:
            set_clipboard(part.encode())
            if cfg.open_chat:
                press("enter"); time.sleep(0.12)  # open the chat box; WoW needs a frame
            press("v", cmd=True)
            if cfg.send:
                time.sleep(0.12); press("enter"); time.sleep(0.25)
    else:
        set_clipboard((text + " ").encode())
        time.sleep(0.05)
        press("v", cmd=True)
    time.sleep(0.5)
    if old:
        set_clipboard(old)  # give back what was on the clipboard before
    return f"pasted into {app}"


# ---------- short beeps so you know when it listens ----------
SOUNDS = tempfile.mkdtemp(prefix="stt-")


def make_beep(name, freqs, dur=0.07):
    path, n = os.path.join(SOUNDS, name + ".wav"), int(44100 * dur)
    with wave.open(path, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(44100)
        for q in freqs:
            f.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * q * i / 44100)
                                                         * math.sin(math.pi * i / n))) for i in range(n)))
    return path


BEEP = {"start": make_beep("start", [660, 990]), "stop": make_beep("stop", [990, 660])}


# ---------- Whisper ----------
def whisper(name, on_download, **options):
    """Load a model from this Mac; only go online if it has not been downloaded yet."""
    from faster_whisper import WhisperModel
    from huggingface_hub.errors import LocalEntryNotFoundError
    try:
        return WhisperModel(name, local_files_only=True, **options)
    except (LocalEntryNotFoundError, FileNotFoundError):
        log(f"downloading model {name}")
        on_download()
        return WhisperModel(name, **options)


def after_wake(text, wake):
    """If text starts with the wake phrase (or something that sounds nearly like it), return what
    comes after it, which can be "". Otherwise None."""
    norm = lambda s: re.sub(r"[\W_]+", "", s.lower())
    phrase, words = norm(wake), list(re.finditer(r"\S+", text))
    best, end, n = 0.0, 0, len(wake.split())
    for k in range(max(1, n - 1), min(len(words), n + 1) + 1):
        score = difflib.SequenceMatcher(None, phrase, norm(text[:words[k - 1].end()])).ratio()
        if score > best:
            best, end = score, words[k - 1].end()
    if not phrase or best < 0.8:
        return None
    rest = text[end:].lstrip(" ,.!?:;-")
    return rest[:1].upper() + rest[1:]


class Engine:
    """Records, recognizes and pastes. Commands go in through tell(); state says how it is going."""

    def __init__(self, cfg):
        self.cfg, self.state, self.on = cfg, "loading", True
        self.commands, self.jobs = queue.Queue(), queue.Queue()
        # chunks: the recording. heard: what the microphone picks up between recordings (only with a wake
        # phrase, a few seconds at most, never saved). heard_at: position of heard[0], counted in samples.
        self.lock, self.chunks, self.heard, self.heard_at = threading.Lock(), [], [], 0
        self.rec, self.stream, self.started, self.session = False, None, 0.0, 0
        self.strip, self.wake, self.alive = False, None, 0.0
        self.model = self.wake_model = self.model_name = None
        threading.Thread(target=self.run, daemon=True).start()

    def tell(self, *cmd):
        self.commands.put(cmd)

    # ----- the main loop: everything that starts or stops a recording happens on this one thread -----
    def run(self):
        try:
            global np, sd, get_speech_timestamps
            import numpy as np
            import sounddevice as sd
            from faster_whisper.vad import VadOptions, get_speech_timestamps
            self.vad = VadOptions(min_speech_duration_ms=150, min_silence_duration_ms=100, speech_pad_ms=0)
            t = time.time()
            name = "small" if self.cfg.model == "auto" else self.cfg.model
            while self.model is None:
                try:
                    self.model = whisper(name, lambda: setattr(self, "state", "downloading"), device="cpu", compute_type="int8")
                except Exception as e:
                    if self.state != "downloading" and self.state != "offline":
                        raise
                    log("the download failed, trying again in 30 seconds:", e)
                    self.state = "offline"
                    time.sleep(30)
            self.model_name = name
            log(f"model {name} ready in {time.time() - t:.1f}s, hotkey {self.cfg.hotkey}")
        except Exception:
            log(traceback.format_exc())
            self.state = "error"
            return
        self.state = "ready"
        threading.Thread(target=self.worker, daemon=True).start()
        threading.Thread(target=self.listen_for_wake, daemon=True).start()
        while True:
            try:
                cmd = self.commands.get(timeout=1)
            except queue.Empty:
                cmd = ("tick",)
            try:
                self.handle(*cmd)
            except Exception:
                log(traceback.format_exc())
                self.rec, self.state = False, "nomic"

    def handle(self, cmd, arg=None):
        if cmd == "toggle" and self.on:
            self.stop() if self.rec else self.start()
        elif cmd == "wake" and self.wake and self.on:
            wake, self.wake = self.wake, None
            if not self.rec:
                self.start(wake)
        elif cmd == "silence" and self.rec and arg == self.session:
            log("silence: stopped by itself"); self.stop()
        elif cmd == "settings":  # changed in the window
            if not self.cfg.wake_on and not self.rec:
                self.close_stream()
        elif cmd == "on":
            self.on = arg
            if not arg:
                self.rec = False
                self.close_stream()
        elif self.rec and time.time() - self.started > self.cfg.max_sec:
            log("max length reached"); self.stop()

    def beep(self, kind):
        if self.cfg.beeps:
            subprocess.Popen(["afplay", BEEP[kind]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ----- microphone -----
    def on_audio(self, indata, frames, t, status):
        c = indata[:, 0].copy()
        with self.lock:
            self.alive = time.time()
            if self.rec:
                self.chunks.append(c)
            elif self.cfg.wake_on:
                self.heard.append(c)

    def open_stream(self):
        if self.stream and self.stream.active:
            return
        self.close_stream()
        sd._terminate(); sd._initialize()  # look for microphones again
        s = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=self.on_audio, blocksize=0)
        s.start()
        self.alive, self.stream = time.time(), s

    def close_stream(self):
        s, self.stream = self.stream, None
        if s:
            s.stop(); s.close()

    # ----- recording -----
    def start(self, wake=None):
        """wake: None for the hotkey, or (position to record from, whether the phrase must be cut from the text)"""
        with self.lock:
            self.chunks.clear()
            if wake and self.heard:
                self.chunks.append(np.concatenate(self.heard)[max(0, wake[0] - self.heard_at):])
            self.heard_at += sum(map(len, self.heard))
            self.heard.clear()
            self.strip = bool(wake and wake[1])
            self.session += 1
            self.rec, self.started = True, time.time()
        self.open_stream()
        self.beep("start")
        log("recording" + (" (wake phrase)" if wake else ""))
        if self.cfg.silence or wake:
            threading.Thread(target=self.watch_silence, args=(self.session, self.cfg.silence or 2.0), daemon=True).start()

    def stop(self):
        time.sleep(0.12)  # catch the tail of the last word
        with self.lock:
            self.rec = False
            audio = np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.float32)
        if not self.cfg.wake_on:
            self.close_stream()
        self.beep("stop")
        self.state = "ready" if audio.any() else "nomic"
        self.jobs.put((audio, self.strip))

    def watch_silence(self, session, silence):
        """End the recording once this many seconds have passed since the last speech. Uses the speech
        detector that comes with faster-whisper, so background noise doesn't count as talking."""
        try:
            last, begun = None, time.time()  # last: where the last speech ended, in samples
            while True:
                time.sleep(0.2)
                with self.lock:
                    if self.session != session or not self.rec:
                        return
                    total, tail, n = sum(map(len, self.chunks)), [], 0
                    for c in reversed(self.chunks):
                        tail.append(c); n += len(c)
                        if n >= (silence + 1.5) * RATE:
                            break
                if n < RATE * 0.3:
                    if time.time() - begun > NO_SPEECH_SEC:
                        return self.tell("silence", session)
                    continue
                speech = get_speech_timestamps(np.concatenate(tail[::-1]), self.vad)
                if speech:
                    last = max(last or 0, total - n + speech[-1]["end"])
                quiet, limit = (total - last, silence) if last is not None else (total, max(NO_SPEECH_SEC, silence))
                if quiet >= limit * RATE:
                    return self.tell("silence", session)
        except Exception:  # the hotkey still ends the recording
            log(traceback.format_exc())

    # ----- wake phrase -----
    def is_wake(self, audio):
        """What was said after the wake phrase, or None if the audio doesn't start with it."""
        for lang in ([self.cfg.lang] if self.cfg.lang != "auto" else self.cfg.langs[:2] or ["en"]):
            segs, _ = self.wake_model.transcribe(audio, beam_size=1, language=lang, condition_on_previous_text=False,
                                                 without_timestamps=True, max_new_tokens=24)
            rest = after_wake(" ".join(s.text.strip() for s in segs), self.cfg.phrase)
            if rest is not None:
                return rest
        return None

    def listen_for_wake(self):
        """Wait for someone to start talking, and check only the first words of each sentence."""
        begin, checked, silent = None, False, False  # begin: where the current sentence began
        while True:
            time.sleep(0.2)
            try:
                if self.rec or not self.on or not self.cfg.wake_on:
                    begin = None
                    continue
                if self.wake_model is None:  # a small, quick model, so listening all the time stays light
                    try:
                        self.wake_model = self.model if self.model_name in ("tiny", "base") else \
                            whisper("base", lambda: None, device="cpu", compute_type="int8", cpu_threads=2)
                        log(f"listening for {self.cfg.phrase!r}")
                    except Exception as e:  # the hotkey works meanwhile
                        log("the download for the wake phrase failed, trying again in 30 seconds:", e)
                        time.sleep(30)
                    continue
                try:
                    self.open_stream()  # does nothing while it is running
                except Exception as e:
                    log("no microphone:", e); self.state = "nomic"; time.sleep(5)
                    continue
                if (time.time() - self.alive > 5 or mic_denied()) != silent:
                    silent = not silent
                    self.state = "nomic" if silent else "ready"
                    log("no sound from the microphone" if silent else "the microphone works again")
                with self.lock:
                    audio, at = (np.concatenate(self.heard) if self.heard else np.zeros(0, np.float32)), self.heard_at
                if len(audio) < RATE * 0.5:
                    continue
                end = at + len(audio)
                speech = get_speech_timestamps(audio[-int(3 * RATE):], self.vad)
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
                    with self.lock:  # forget what isn't needed
                        while self.heard and end - self.heard_at - len(self.heard[0]) > 2 * RATE and not self.rec:
                            self.heard_at += len(self.heard.pop(0))
                    continue
                if quiet < 0.4 * RATE and end - begin < 2.5 * RATE:
                    continue  # still saying the first words
                rest = self.is_wake(audio[begin - at:][:int(3 * RATE)])
                if rest is None:
                    checked = True
                elif not self.rec:
                    # only the phrase so far: record from where it ended. More already: keep all, cut it from the text
                    self.wake = (begin, True) if rest else (end - quiet, False)
                    self.tell("wake")
                    time.sleep(0.5)
                    begin = None
            except Exception:
                log(traceback.format_exc()); begin = None; time.sleep(2)

    # ----- speech to text -----
    def worker(self):
        while True:
            audio, strip = self.jobs.get()
            try:
                if len(audio) < RATE * 0.3 or not audio.any():
                    log("no sound from the microphone" if not audio.any() else "too short"); continue
                t0, cfg = time.time(), self.cfg
                lang = None if cfg.lang == "auto" else cfg.lang
                if lang is None and cfg.langs:
                    # the wake phrase may be in another language than the message: skip it here
                    _, _, probs = self.model.detect_language(audio[RATE:] if strip and len(audio) > 2 * RATE else audio)
                    probs = dict(probs)
                    lang = max(cfg.langs, key=lambda l: probs.get(l, 0.0))
                segs, info = self.model.transcribe(audio, beam_size=1, vad_filter=True, language=lang,
                                                   condition_on_previous_text=False)
                text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.6).strip()
                if strip:
                    rest = after_wake(text, cfg.phrase)
                    text = text if rest is None else rest
                log(f"{len(audio)/RATE:.1f}s audio -> {time.time()-t0:.2f}s [{info.language}] {text!r}")
                if any(c.isalnum() for c in text):
                    log(paste(text, cfg))
            except Exception:
                log(traceback.format_exc())


# ---------- start at login ----------
def set_login(on):
    if on and BUNDLE:
        os.makedirs(os.path.dirname(AGENT), exist_ok=True)
        with open(AGENT, "wb") as f:
            plistlib.dump({"Label": APP_ID, "RunAtLoad": True,
                           "ProgramArguments": ["/usr/bin/open", "-g", "-a", BUNDLE, "--args", "--background"]}, f)
    elif os.path.exists(AGENT):
        os.remove(AGENT)


def uninstall():
    from huggingface_hub import scan_cache_dir
    ours = {"Systran/faster-whisper-small", "Systran/faster-whisper-base"}
    try:  # Hugging Face shares its folder with other programs, so let it delete only ours
        cache = scan_cache_dir()
        found = [rev.commit_hash for repo in cache.repos if repo.repo_id in ours for rev in repo.revisions]
        if found:
            cache.delete_revisions(*found).execute()
    except Exception:
        log(traceback.format_exc())
    set_login(False)
    for service in ("Accessibility", "Microphone"):  # take back the permissions
        subprocess.run(["tccutil", "reset", service, APP_ID], capture_output=True)
    for d in (DATA, LOGDIR, SOUNDS):
        shutil.rmtree(d, ignore_errors=True)
    if BUNDLE and BUNDLE.endswith(TITLE + ".app"):
        shutil.rmtree(BUNDLE, ignore_errors=True)


# ---------- the window ----------
# Every language Whisper knows, except Cantonese (only its largest model knows that)
LANGUAGES = {
    "en": "English", "no": "Norwegian", "sv": "Swedish", "da": "Danish", "de": "German", "fr": "French",
    "es": "Spanish", "pl": "Polish", "af": "Afrikaans", "sq": "Albanian", "am": "Amharic", "ar": "Arabic",
    "hy": "Armenian", "as": "Assamese", "az": "Azerbaijani", "ba": "Bashkir", "eu": "Basque",
    "be": "Belarusian", "bn": "Bengali", "bs": "Bosnian", "br": "Breton", "bg": "Bulgarian",
    "my": "Burmese", "ca": "Catalan", "zh": "Chinese", "hr": "Croatian", "cs": "Czech", "nl": "Dutch",
    "et": "Estonian", "fo": "Faroese", "fi": "Finnish", "gl": "Galician", "ka": "Georgian", "el": "Greek",
    "gu": "Gujarati", "ht": "Haitian Creole", "ha": "Hausa", "haw": "Hawaiian", "he": "Hebrew",
    "hi": "Hindi", "hu": "Hungarian", "is": "Icelandic", "id": "Indonesian", "it": "Italian",
    "ja": "Japanese", "jw": "Javanese", "kn": "Kannada", "kk": "Kazakh", "km": "Khmer", "ko": "Korean",
    "lo": "Lao", "la": "Latin", "lv": "Latvian", "ln": "Lingala", "lt": "Lithuanian", "lb": "Luxembourgish",
    "mk": "Macedonian", "mg": "Malagasy", "ms": "Malay", "ml": "Malayalam", "mt": "Maltese", "mi": "Maori",
    "mr": "Marathi", "mn": "Mongolian", "ne": "Nepali", "nn": "Norwegian Nynorsk", "oc": "Occitan",
    "ps": "Pashto", "fa": "Persian", "pt": "Portuguese", "pa": "Punjabi", "ro": "Romanian", "ru": "Russian",
    "sa": "Sanskrit", "sr": "Serbian", "sn": "Shona", "sd": "Sindhi", "si": "Sinhala", "sk": "Slovak",
    "sl": "Slovenian", "so": "Somali", "su": "Sundanese", "sw": "Swahili", "tl": "Tagalog", "tg": "Tajik",
    "ta": "Tamil", "tt": "Tatar", "te": "Telugu", "th": "Thai", "bo": "Tibetan", "tr": "Turkish",
    "tk": "Turkmen", "uk": "Ukrainian", "ur": "Urdu", "uz": "Uzbek", "vi": "Vietnamese", "cy": "Welsh",
    "yi": "Yiddish", "yo": "Yoruba",
}


class Window:
    def __init__(self, root, cfg, engine, background):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk, self.root, self.cfg, self.engine = tk, ttk, root, cfg, engine
        self.capturing, self.presses = False, queue.SimpleQueue()
        root.title(TITLE)
        root.resizable(False, False)
        self.langs = [c for c in (cfg.langs if cfg.lang == "auto" else [cfg.lang]) if c in LANGUAGES]
        self.auto_stop = tk.BooleanVar(value=cfg.silence > 0)
        self.silence = tk.StringVar(value=f"{cfg.silence or 2:g}")
        self.wake, self.phrase = tk.BooleanVar(value=cfg.wake_on), tk.StringVar(value=cfg.phrase)
        self.beeps, self.login = tk.BooleanVar(value=cfg.beeps), tk.BooleanVar(value=cfg.login)
        self.open_chat, self.send = tk.BooleanVar(value=cfg.open_chat), tk.BooleanVar(value=cfg.send)

        style = ttk.Style()
        style.configure("Status.TLabel", font=("TkDefaultFont", 17, "bold"))
        style.configure("Key.TLabel", font=("TkDefaultFont", 17, "bold"))
        style.configure("Hint.TLabel", font=("TkDefaultFont", 11), foreground="gray")
        main = ttk.Frame(root, padding=20)
        main.pack()
        top = ttk.Frame(main)
        top.pack(fill="x")
        self.status = ttk.Label(top, style="Status.TLabel", width=42)
        self.status.pack(side="left")
        self.toggle = ttk.Button(top, width=8, command=self.on_toggle)
        self.toggle.pack(side="right")
        help_box = ttk.Frame(main, height=34)  # a fixed height, so the window doesn't jump when the text changes
        help_box.pack(fill="x", pady=(2, 10))
        help_box.pack_propagate(False)
        self.help = ttk.Label(help_box, style="Hint.TLabel", wraplength=500, justify="left")
        self.help.pack(anchor="nw")

        self.perm = ttk.Frame(main)  # only shown until pasting is allowed
        ttk.Label(self.perm, text="To type for you, it needs your OK in System Settings > Privacy & Security > "
                  "Accessibility. Until then the text is only copied (Cmd+V pastes it).", wraplength=380,
                  foreground="#c04000").pack(side="left")
        ttk.Button(self.perm, text="Allow...", command=self.on_allow).pack(side="right")

        self.first = box = ttk.LabelFrame(main, text="Hotkey", padding=10)
        box.pack(fill="x")
        self.key = ttk.Label(box, text=pretty(cfg.hotkey), style="Key.TLabel")
        self.key.pack(side="left")
        self.change = ttk.Button(box, text="Change...", command=self.on_change)
        self.change.pack(side="right")

        box = ttk.LabelFrame(main, text="Dictation", padding=10)
        box.pack(fill="x", pady=(12, 0))
        row = ttk.Frame(box)
        row.pack(fill="x")
        ttk.Label(row, text="Languages:").pack(side="left")
        self.lang_text = ttk.Label(row)
        self.lang_text.pack(side="left", padx=6)
        ttk.Button(row, text="Choose...", command=self.on_languages).pack(side="right")
        self.show_languages()
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(row, text="Stop by itself when I have been quiet for", variable=self.auto_stop,
                        command=self.changed).pack(side="left")
        ttk.Spinbox(row, textvariable=self.silence, from_=0.5, to=30, increment=0.5, width=5,
                    format="%.1f").pack(side="left", padx=4)
        ttk.Label(row, text="seconds").pack(side="left")
        ttk.Checkbutton(box, text="Beep when it starts and stops listening", variable=self.beeps,
                        command=self.changed).pack(anchor="w", pady=(8, 0))
        ttk.Checkbutton(box, text="Start when I log in", variable=self.login,
                        command=self.changed).pack(anchor="w", pady=(8, 0))
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(row, text="Also start when I say", variable=self.wake, command=self.changed).pack(side="left")
        ttk.Entry(row, textvariable=self.phrase, width=20).pack(side="left", padx=4)
        ttk.Label(box, text="The microphone then listens all the time. Nothing is saved or leaves this Mac.",
                  style="Hint.TLabel").pack(anchor="w", padx=(22, 0))

        box = ttk.LabelFrame(main, text="World of Warcraft", padding=10)
        box.pack(fill="x", pady=(12, 0))
        ttk.Checkbutton(box, text="Open the chat box for me", variable=self.open_chat, command=self.changed).pack(anchor="w")
        ttk.Checkbutton(box, text="Send the message right away", variable=self.send,
                        command=self.changed).pack(anchor="w", pady=(4, 0))

        self.hint = ttk.Label(main, style="Hint.TLabel")
        self.hint.pack(fill="x", pady=(10, 0))
        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=(6, 0))
        ttk.Button(bottom, text="Uninstall...", command=self.on_uninstall).pack(side="left")
        ttk.Button(bottom, text="Open log", command=lambda: subprocess.Popen(["open", "-t", LOGFILE])).pack(side="left", padx=6)
        ttk.Button(bottom, text="Close", command=self.close).pack(side="right")
        self.save_btn = ttk.Button(bottom, text="Save", state="disabled", command=self.on_save)
        self.save_btn.pack(side="right", padx=6)
        self.silence.trace_add("write", lambda *a: self.changed())
        self.phrase.trace_add("write", lambda *a: self.changed())

        root.bind("<KeyPress>", self.on_key)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.createcommand("::tk::mac::ReopenApplication", self.open)
        root.createcommand("::tk::mac::Quit", self.quit)
        self.hotkey = Hotkey(lambda: self.presses.put(1))  # only noted here; poll() acts on it
        self.hotkey_ok = self.hotkey.set(cfg.hotkey)
        if not self.hotkey_ok:
            log(f"could not register hotkey {cfg.hotkey}")
        root.update_idletasks()
        x, y = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2, (root.winfo_screenheight() - root.winfo_reqheight()) // 3
        root.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.close() if background else self.open()
        self.poll()
        self.refresh()

    # ----- open, close, quit -----
    def open(self, *_):
        show_in_dock(True)
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def close(self):
        if self.capturing:
            self.end_capture()
        self.root.withdraw()
        show_in_dock(False)

    def quit(self, *_):
        self.hotkey.clear()
        shutil.rmtree(SOUNDS, ignore_errors=True)
        LOG.flush()
        os._exit(0)  # don't wait for the background threads

    # ----- status -----
    def poll(self):
        while not self.presses.empty():
            self.presses.get()
            self.engine.tell("toggle")
        self.root.after(30, self.poll)

    def refresh(self):
        e, cfg, hk = self.engine, self.cfg, pretty(self.cfg.hotkey)
        green, red, orange = "#1a8a3a", "#d03030", "#c07000"
        if self.capturing:
            text, color, tip = "Press the key you want", orange, "For example F6 or Control+Option+Space. Esc cancels."
        elif e.state == "error":
            text, color, tip = "It stopped because of an error", red, "Click Open log to see what happened."
        elif e.state == "loading":
            text, color, tip = "Starting...", orange, "Loading the speech model. This can take up to a minute."
        elif e.state == "downloading":
            text, color, tip = "Downloading the speech model...", orange, "Only the first time. It is up to 490 MB."
        elif e.state == "offline":
            text, color, tip = "Couldn't download the speech model", red, "Check your internet connection. It tries again by itself every 30 seconds."
        elif not e.on:
            text, color, tip = "Stopped", "gray", "Click Start to use it again."
        elif not self.hotkey_ok:
            text, color, tip = f"{hk} can't be used", red, "Another program has it. Pick another hotkey below."
        elif e.state == "nomic":
            text, color, tip = "No sound from the microphone", red, "Allow STT Dictation in System Settings > Privacy & Security > Microphone, and check System Settings > Sound > Input."
        else:
            text = f"Ready: press {hk}" + (f" or say \u201c{cfg.phrase}\u201d" if cfg.wake_on and e.wake_model else " and talk")
            color, tip = green, (f"It stops after {cfg.silence:g} seconds of silence, or when you press {hk} again." if cfg.silence
                                 else f"Press {hk} again when you are done.") + " You can close this window."
            if cfg.wake_on and not e.wake_model:
                tip = f"\u201c{cfg.phrase}\u201d will work in a moment: it is getting its speech model (150 MB, only once)."
        self.status.config(text=text, foreground=color)
        self.help.config(text=tip)
        self.toggle.config(text="Stop" if e.on else "Start")
        if may_paste():
            self.perm.pack_forget()
        elif not self.perm.winfo_ismapped():
            self.perm.pack(fill="x", pady=(0, 10), before=self.first)
        self.root.after(500, self.refresh)

    def on_toggle(self):
        on = not self.engine.on
        self.engine.on = on
        self.engine.tell("on", on)
        self.hotkey_ok = self.hotkey.set(self.cfg.hotkey) if on else True
        if not on:
            self.hotkey.clear()

    def on_allow(self):
        ask_to_paste()
        subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])

    # ----- hotkey -----
    def on_change(self):
        if self.capturing:
            return self.end_capture()
        self.hotkey.clear()  # otherwise the current hotkey never reaches this window
        self.capturing = True
        self.key.config(text="Press a key...")
        self.change.config(text="Cancel")
        self.root.focus_force()

    def end_capture(self):
        self.capturing = False
        self.key.config(text=pretty(self.cfg.hotkey))
        self.change.config(text="Change...")
        self.hotkey_ok = self.hotkey.set(self.cfg.hotkey) if self.engine.on else True

    def on_key(self, e):
        if not self.capturing or e.widget.winfo_toplevel() != self.root:
            return None
        if e.keysym == "Escape":
            self.end_capture()
            return "break"
        name = KEYCODES.get((e.keycode >> 24) & 0xFF)  # Tk on Mac puts the key's position in the top byte
        # 0xF8FE is Tk's mark for only Control, Option, Shift or Command so far: wait for the key itself
        if not name or e.keycode & 0x3FFFFF == 0xF8FE:
            return "break"
        mods = [m for m, bit in (("ctrl", 4), ("alt", 16), ("shift", 1), ("cmd", 8)) if e.state & bit]
        if not re.fullmatch(r"f\d+", name) and not set(mods) - {"shift"}:
            self.say("That key alone would stop you typing it. Add Control or Option.", bad=True)
            return "break"
        hk = "+".join(mods + [name])
        if not self.hotkey.set(hk):
            self.say(f"{pretty(hk)} is used by another program. Try another one.", bad=True)
            return "break"
        write_settings({("general", "hotkey"): hk})
        self.cfg.load()
        self.end_capture()
        self.say("Hotkey changed.")
        return "break"

    def say(self, text, bad=False):
        self.hint.config(text=text, foreground="#d03030" if bad else "gray")

    # ----- languages -----
    def show_languages(self):
        names = [LANGUAGES[c] for c in self.langs]
        self.lang_text.config(text="any (detected automatically)" if not names else " + ".join(names) if len(names) < 3
                              else f"{names[0]} + {len(names) - 1} more")

    def on_languages(self):
        tk, ttk = self.tk, self.ttk
        win = tk.Toplevel(self.root)
        win.title("Languages")
        win.resizable(False, False)
        win.transient(self.root)
        win.geometry(f"+{self.root.winfo_rootx() + 80}+{self.root.winfo_rooty() + 40}")
        box = ttk.Frame(win, padding=16)
        box.pack()
        ttk.Label(box, text="Tick the languages you speak. With more than one ticked, it detects which one "
                  "you are using each time.", wraplength=300).pack(anchor="w")
        ticked, detect_any = list(self.langs), tk.BooleanVar(value=not self.langs)
        order = ticked + [c for c in LANGUAGES if c not in ticked]  # yours first
        frame = ttk.Frame(box)
        frame.pack(fill="both", pady=10)
        lst = tk.Listbox(frame, height=14, width=34, activestyle="none", exportselection=False)
        bar = ttk.Scrollbar(frame, command=lst.yview)
        lst.config(yscrollcommand=bar.set)
        lst.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")

        def draw():
            top = lst.yview()[0]
            lst.delete(0, "end")
            for c in order:
                lst.insert("end", f"  {chr(0x2611) if c in ticked else chr(0x2610)}  {LANGUAGES[c]}")
            lst.yview_moveto(top)

        def click(e):
            i = lst.nearest(e.y)
            if i >= 0:
                (ticked.remove if order[i] in ticked else ticked.append)(order[i])
                detect_any.set(not ticked)
                draw()
            return "break"

        def any_language():
            if detect_any.get():
                ticked.clear()
            draw()

        def ok():
            self.langs = [c for c in LANGUAGES if c in ticked]
            self.show_languages()
            self.changed()
            win.destroy()

        lst.bind("<Button-1>", click)
        ttk.Checkbutton(box, text="Detect any language automatically", variable=detect_any, command=any_language).pack(anchor="w")
        ttk.Label(box, text="Few ticks work best: short sentences are easily mistaken for another language.",
                  style="Hint.TLabel", wraplength=300).pack(anchor="w", pady=(2, 12))
        ttk.Button(box, text="OK", command=ok).pack(side="right")
        ttk.Button(box, text="Cancel", command=win.destroy).pack(side="right", padx=6)
        draw()
        win.grab_set()
        win.focus_force()

    # ----- saving -----
    def changed(self):
        self.save_btn.config(state="normal")
        self.say("Click Save to use your changes.")

    def on_save(self):
        try:
            silence = float(self.silence.get().replace(",", "."))
            if not 0.5 <= silence <= 30:
                raise ValueError
        except ValueError:
            return self.say("Seconds of silence must be a number from 0.5 to 30.", bad=True)
        phrase = " ".join(self.phrase.get().split())
        if self.wake.get() and len(re.sub(r"[\W_]", "", phrase)) < 5:
            return self.say("Pick a longer phrase, two words or more, so it doesn't start by accident.", bad=True)
        yn = lambda v: "yes" if v.get() else "no"
        try:
            write_settings({("general", "language"): self.langs[0] if len(self.langs) == 1 else "auto",
                            ("general", "languages"): ",".join(self.langs),
                            ("general", "stop_after_silence"): f"{silence:g}" if self.auto_stop.get() else "0",
                            ("general", "beeps"): yn(self.beeps), ("general", "start_at_login"): yn(self.login),
                            ("wake", "enabled"): yn(self.wake), ("wake", "phrase"): phrase or "Hey dude",
                            ("wow", "open_chat"): yn(self.open_chat), ("wow", "send"): yn(self.send)})
            set_login(self.login.get())
        except OSError as e:
            return self.say(f"Could not save: {e}", bad=True)
        self.cfg.load()
        self.engine.tell("settings")
        self.save_btn.config(state="disabled")
        self.say("Saved.")

    def on_uninstall(self):
        from tkinter import messagebox
        if messagebox.askokcancel("Uninstall STT Dictation?", "This removes the app, your settings and the speech models.",
                                  icon="warning", parent=self.root):
            uninstall()
            os._exit(0)


def main():
    import tkinter as tk
    log("starting", BUNDLE or "as a script")
    cfg = Settings()
    try:
        set_login(cfg.login)
    except OSError as e:
        log("could not set start at login:", e)
    root = tk.Tk()
    root.withdraw()
    background = "--background" in sys.argv
    if not may_paste() and not background:
        ask_to_paste()
    Window(root, cfg, Engine(cfg), background)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        raise
