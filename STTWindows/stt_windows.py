"""STT Dictation for Windows: press a hotkey and talk. When you stop talking (or press it again) the
text is pasted into the focused window. In World of Warcraft it opens the chat box first, pastes, and can
send the message. Runs Whisper locally (free, offline). Settings: settings.ini next to this file.
"""
import configparser, ctypes, difflib, os, queue, re, sys, threading, time, traceback
from ctypes import wintypes

import presets, report

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "STTDictation")
os.makedirs(DATA, exist_ok=True)
LOGFILE = os.path.join(DATA, "stt.log")
LASTFILE = os.path.join(DATA, "stt-last.txt")  # the last sentence, for a problem report; emptied at every start
LOG = open(LOGFILE, "a", encoding="utf-8", buffering=1)


if sys.stdout is None or sys.stderr is None:  # pythonw has no console: send library output to the log
    sys.stdout = sys.stderr = LOG


def log(*a):
    LOG.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


def set_state(s):
    """Tell the STT Dictation window (settings_window.py) how it is going."""
    try:
        with open(os.path.join(DATA, "stt.state"), "w", encoding="utf-8") as f:
            f.write(s)
    except OSError:
        pass


# ---------- settings ----------
cfg = configparser.ConfigParser()
cfg.read(os.path.join(HERE, "settings.ini"), encoding="utf-8-sig")
get = lambda sec, key, default: cfg.get(sec, key, fallback=default).strip()
getb = lambda sec, key, default: cfg.getboolean(sec, key, fallback=default)

HOTKEY = get("general", "hotkey", "F11")
MODEL = get("general", "model", "auto")
LANG = get("general", "language", "auto")
LANGS = [l.strip() for l in get("general", "languages", "en,no").split(",") if l.strip()]
DEVICE = get("general", "device", "auto")
MAX_SEC = float(get("general", "max_seconds", "120"))
try:  # seconds of silence that end the recording; 0 = only the hotkey does
    SILENCE = max(0.0, float(get("general", "stop_after_silence", "2").replace(",", ".")))
except ValueError:
    SILENCE = 2.0
WAKE = get("wake", "phrase", "Hey dude") if getb("wake", "enabled", False) else ""  # "" = off
BEEPS = getb("general", "beeps", True)
WOW_OPEN_CHAT = getb("wow", "open_chat", True)
WOW_SEND = getb("wow", "send", False)
RATE = 16000
NO_SPEECH_SEC = 10  # with stop_after_silence: give up when nobody says anything for this long

user32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)

# ---------- one copy only ----------
kernel32.CreateMutexW.restype = wintypes.HANDLE
_mutex = kernel32.CreateMutexW(None, False, "Local\\STTDictationMutex")
if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
    sys.exit(0)
with open(os.path.join(DATA, "stt.pid"), "w") as f:
    f.write(str(os.getpid()))
set_state("loading")
report.remember(LASTFILE, "")
try:  # older versions logged what you said: take that out
    old = open(LOGFILE, encoding="utf-8", errors="replace").read()
    if report.clean(old) != old:
        LOG.truncate(0)
        LOG.write(report.clean(old))
except OSError:
    pass

# ---------- Visual C++ runtime from the msvc-runtime pip package (a fresh Windows doesn't have it) ----------
_vc = os.path.join(sys.prefix, "Scripts")
if os.path.isdir(_vc):
    os.add_dll_directory(_vc)

# ---------- CUDA libraries from the pip wheels ----------
_sp = os.path.join(sys.prefix, "Lib", "site-packages", "nvidia")
for sub in ("cublas", "cudnn"):
    d = os.path.join(_sp, sub, "bin")
    if os.path.isdir(d):
        os.add_dll_directory(d)
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]

# ---------- beeps ----------
import winsound


def beep(*tones):
    if BEEPS:
        threading.Thread(target=lambda: [winsound.Beep(f, d) for f, d in tones], daemon=True).start()


# ---------- clipboard ----------
CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]


def _open_clipboard():
    for _ in range(20):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def get_clipboard():
    if not _open_clipboard():
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else None
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_clipboard(text):
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, data, size)
    kernel32.GlobalUnlock(h)
    if not _open_clipboard():
        return False
    try:
        user32.EmptyClipboard()
        return bool(user32.SetClipboardData(CF_UNICODETEXT, h))
    finally:
        user32.CloseClipboard()


# ---------- key presses (SendInput with scan codes, which games accept) ----------
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


VK_CONTROL, VK_RETURN, VK_V = 0x11, 0x0D, 0x56
VK_SHIFT, VK_MENU, VK_LWIN = 0x10, 0x12, 0x5B
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]


def _key(vk, up):
    i = INPUT(type=1)
    i.u.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), 2 if up else 0, 0, 0)
    user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))


def press(*vks):
    for vk in vks:
        _key(vk, False); time.sleep(0.02)
    for vk in reversed(vks):
        _key(vk, True); time.sleep(0.02)


def release_modifiers():
    # the hotkey may still be held with Ctrl/Alt/Shift/Win: let go so they don't mix with the paste
    for vk in (VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            _key(vk, True)


def foreground_is_wow():
    hwnd = user32.GetForegroundWindow()
    title, cls = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, 256)
    user32.GetClassNameW(hwnd, cls, 256)
    return "World of Warcraft" in title.value or cls.value.startswith("GxWindowClass")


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


def paste(text):
    old = get_clipboard()
    release_modifiers()
    wow = foreground_is_wow()
    if not wow:
        set_clipboard(text + " ")
        press(VK_CONTROL, VK_V)
    else:
        parts = split_words(text, WOW_LIMIT)
        if not WOW_SEND:
            parts = parts[:1]  # one chat box can only hold the first 255 characters
        for part in parts:
            set_clipboard(part)
            if WOW_OPEN_CHAT:
                press(VK_RETURN); time.sleep(0.12)  # open the chat box; WoW needs a frame
            press(VK_CONTROL, VK_V)
            if WOW_SEND:
                time.sleep(0.12); press(VK_RETURN); time.sleep(0.25)
    time.sleep(0.4)
    if old is not None:
        set_clipboard(old)  # give back what was on the clipboard before
    return wow


# ---------- hotkey parsing ----------
MODS = {"ctrl": 0x2, "control": 0x2, "alt": 0x1, "shift": 0x4, "win": 0x8}
NAMED = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "insert": 0x2D, "delete": 0x2E, "home": 0x24,
         "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "pause": 0x13, "scrolllock": 0x91,
         "capslock": 0x14, "numlock": 0x90, "`": 0xC0, "backquote": 0xC0}
for n in range(1, 25):
    NAMED[f"f{n}"] = 0x6F + n
for n in range(10):
    NAMED[f"num{n}"] = 0x60 + n


def parse_hotkey(s):
    mods, vk = 0, None
    for part in s.lower().replace(" ", "").split("+"):
        if part in MODS:
            mods |= MODS[part]
        elif part in NAMED:
            vk = NAMED[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        else:
            raise ValueError(f"unknown key '{part}' in hotkey '{s}'")
    if vk is None:
        raise ValueError(f"no key in hotkey '{s}'")
    return mods | 0x4000, vk  # MOD_NOREPEAT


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
    import numpy as np
    found = presets.saved()
    if not found:  # the first launch, or "Detect again" in the window
        found = presets.detect()
        log("this PC:", found["specs"], "-> picked", found["setting"])
    name, gpu, cpu_name = presets.choose(MODEL, DEVICE, found["setting"], presets.only_english(LANG, LANGS))
    # look for an NVIDIA GPU first: trying the GPU model would download all of it (1.6 GB)
    if gpu and (DEVICE == "cuda" or ctranslate2.get_cuda_device_count() > 0):
        try:
            m = whisper(name, device="cuda", compute_type=presets.COMPUTE["cuda"])
            m.transcribe(np.zeros(RATE, np.float32), beam_size=1)
            presets.card_used(found, True)
            return m, name, "GPU"
        except Exception as e:
            if DEVICE == "cuda":
                raise
            log("GPU not used:", e)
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


def main():
    import numpy as np
    import sounddevice as sd
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    # the last two are our own messages (WM_APP + n)
    WM_HOTKEY, WM_TIMER, WM_SILENCE, WM_WAKE = 0x0312, 0x0113, 0x8001, 0x8002
    mods, vk = parse_hotkey(HOTKEY)
    t = time.time()
    model, name, where = load_model()
    wake_model = model
    if WAKE and where == "CPU" and not name.startswith(("tiny", "base")):
        # a small, quick model, so listening all the time stays light
        wake_model = whisper("base", device="cpu", compute_type="int8", cpu_threads=2)
    log(f"model {name} on {where} ready in {time.time() - t:.1f}s, hotkey {HOTKEY}" + (", wake phrase on" if WAKE else ""))

    # chunks: the recording. heard: what the microphone picks up between recordings (only with a wake
    # phrase, a few seconds at most, never saved). heard_at: position of heard[0], counted in samples.
    lock, chunks, heard, heard_at = threading.Lock(), [], [], [0]
    state = {"rec": False, "stream": None, "started": 0.0, "session": 0, "strip": False, "wake": None, "alive": 0.0}
    jobs = queue.Queue()
    main_thread = kernel32.GetCurrentThreadId()
    vad = VadOptions(min_speech_duration_ms=150, min_silence_duration_ms=100, speech_pad_ms=0)

    def on_audio(indata, frames, t_, status):
        c = indata[:, 0].copy()
        with lock:
            state["alive"] = time.time()
            if state["rec"]:
                chunks.append(c)
            elif WAKE:
                heard.append(c)

    def open_stream():
        s = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=on_audio, blocksize=0)
        s.start()
        state["stream"] = s

    def close_stream():
        s, state["stream"] = state["stream"], None
        if s:
            s.stop(); s.close()

    def start(wake=None):
        """wake: None for the hotkey, or (position to record from, whether the phrase must be cut from the text)"""
        with lock:
            chunks.clear()
            if wake:
                skip = max(0, wake[0] - heard_at[0])
                chunks.append(np.concatenate(heard)[skip:] if heard else np.zeros(0, np.float32))
            heard_at[0] += sum(map(len, heard))
            heard.clear()
            state["strip"] = bool(wake and wake[1])
            state["session"] += 1
            state["rec"] = True
            state["started"] = time.time()
        try:
            if not state["stream"]:
                open_stream()
        except Exception:
            state["rec"] = False
            raise
        set_state("ready")
        beep((660, 60), (990, 60))
        log("recording" + (" (wake phrase)" if wake else ""))
        if SILENCE or wake:
            threading.Thread(target=watch_silence, args=(state["session"], SILENCE or 2.0), daemon=True).start()

    def stop():
        time.sleep(0.12)  # catch the tail of the last word
        with lock:
            state["rec"] = False
            audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        if not WAKE:
            close_stream()
        beep((990, 60), (660, 60))
        jobs.put((audio, state["strip"]))

    def watch_silence(session, silence):
        """End the recording once this many seconds have passed since the last speech. Uses the speech
        detector that comes with faster-whisper, so background noise doesn't count as talking."""
        try:
            last = None  # where the last speech ended, in samples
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
                    continue
                speech = get_speech_timestamps(np.concatenate(tail[::-1]), vad)
                if speech:
                    last = max(last or 0, total - n + speech[-1]["end"])
                quiet, limit = (total - last, silence) if last is not None else (total, max(NO_SPEECH_SEC, silence))
                if quiet >= limit * RATE:
                    user32.PostThreadMessageW(main_thread, WM_SILENCE, session, 0)
                    return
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
        begin, checked = None, False  # where the current sentence began; already found to be something else
        while True:
            time.sleep(0.2)
            try:
                if state["rec"]:
                    begin = None
                    continue
                if not state["stream"] or time.time() - state["alive"] > 3:  # no microphone, or it was unplugged
                    try:
                        close_stream()
                    except Exception:
                        state["stream"] = None
                    sd._terminate(); sd._initialize()  # look for microphones again
                    try:
                        state["alive"] = time.time() + 2
                        open_stream()
                        set_state("ready")
                    except Exception as e:
                        log("no microphone:", e); set_state("nomic"); time.sleep(5)
                    begin = None
                    continue
                with lock:
                    audio, at = (np.concatenate(heard) if heard else np.zeros(0, np.float32)), heard_at[0]
                if len(audio) < RATE * 0.5:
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
                    user32.PostThreadMessageW(main_thread, WM_WAKE, 0, 0)
                    time.sleep(0.5)
                    begin = None
            except Exception:
                log(traceback.format_exc()); begin = None; time.sleep(2)

    def worker():
        while True:
            audio, strip = jobs.get()
            try:
                if len(audio) < RATE * 0.3:
                    log("too short"); continue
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
                if any(c.isalnum() for c in text):
                    wow = paste(text)
                    if wow:
                        log("pasted into WoW chat")
            except Exception:
                log(traceback.format_exc())

    threading.Thread(target=worker, daemon=True).start()

    if not user32.RegisterHotKey(None, 1, mods, vk):
        log(f"could not register hotkey {HOTKEY}: another program uses it. Open STT Dictation in the Start menu to pick another.")
        set_state("hotkey")
        winsound.Beep(300, 400)
        return
    beep((880, 80), (880, 80))  # ready
    log("ready")
    set_state("ready")
    if WAKE:
        threading.Thread(target=listen_for_wake, daemon=True).start()

    user32.SetTimer(None, 0, 1000, None)  # wake up every second for the length limit
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        try:
            if msg.message == WM_HOTKEY:
                stop() if state["rec"] else start()
            elif msg.message == WM_WAKE and state["wake"]:
                wake, state["wake"] = state["wake"], None
                if not state["rec"]:
                    start(wake)
            elif msg.message == WM_SILENCE and state["rec"] and msg.wParam == state["session"]:
                log("silence: stopped by itself"); stop()
            elif msg.message == WM_TIMER and state["rec"] and time.time() - state["started"] > MAX_SEC:
                log("max length reached"); stop()
        except Exception:
            log(traceback.format_exc()); state["rec"] = False; set_state("nomic"); winsound.Beep(300, 300)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        set_state("error")
        raise
