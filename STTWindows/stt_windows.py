"""STT Dictation for Windows: press a hotkey, talk, press it again, and the text is pasted
into the focused window. In World of Warcraft it opens the chat box first, pastes, and can
send the message. Runs Whisper locally (free, offline). Settings: settings.ini next to this file.
"""
import configparser, ctypes, os, queue, sys, threading, time, traceback
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "STTDictation")
os.makedirs(DATA, exist_ok=True)
LOG = open(os.path.join(DATA, "stt.log"), "a", encoding="utf-8", buffering=1)


if sys.stdout is None or sys.stderr is None:  # pythonw has no console: send library output to the log
    sys.stdout = sys.stderr = LOG


def log(*a):
    LOG.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


# ---------- settings ----------
cfg = configparser.ConfigParser()
cfg.read(os.path.join(HERE, "settings.ini"), encoding="utf-8")
get = lambda sec, key, default: cfg.get(sec, key, fallback=default).strip()
getb = lambda sec, key, default: cfg.getboolean(sec, key, fallback=default)

HOTKEY = get("general", "hotkey", "F11")
MODEL = get("general", "model", "auto")
LANG = get("general", "language", "auto")
LANGS = [l.strip() for l in get("general", "languages", "en,no").split(",") if l.strip()]
DEVICE = get("general", "device", "auto")
MAX_SEC = float(get("general", "max_seconds", "120"))
BEEPS = getb("general", "beeps", True)
WOW_OPEN_CHAT = getb("wow", "open_chat", True)
WOW_SEND = getb("wow", "send", False)
RATE = 16000

user32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)

# ---------- one copy only ----------
kernel32.CreateMutexW.restype = wintypes.HANDLE
_mutex = kernel32.CreateMutexW(None, False, "Local\\STTDictationMutex")
if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
    sys.exit(0)
with open(os.path.join(DATA, "stt.pid"), "w") as f:
    f.write(str(os.getpid()))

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
def load_model():
    import ctranslate2
    from faster_whisper import WhisperModel
    import numpy as np
    # with "auto", look for an NVIDIA GPU first: trying the GPU model would download all of it (1.6 GB)
    want_gpu = DEVICE == "cuda" or (DEVICE == "auto" and ctranslate2.get_cuda_device_count() > 0)
    if want_gpu:
        try:
            name = "large-v3-turbo" if MODEL == "auto" else MODEL
            m = WhisperModel(name, device="cuda", compute_type="float16")
            m.transcribe(np.zeros(RATE, np.float32), beam_size=1)
            return m, name, "GPU"
        except Exception as e:
            if DEVICE == "cuda":
                raise
            log("GPU not used:", e)
    name = "small" if MODEL == "auto" else MODEL
    return WhisperModel(name, device="cpu", compute_type="int8"), name, "CPU"


def main():
    import numpy as np
    import sounddevice as sd

    mods, vk = parse_hotkey(HOTKEY)
    t = time.time()
    model, name, where = load_model()
    log(f"model {name} on {where} ready in {time.time() - t:.1f}s, hotkey {HOTKEY}")

    chunks, state = [], {"stream": None, "started": 0.0}
    jobs = queue.Queue()

    def on_audio(indata, frames, t_, status):
        chunks.append(indata[:, 0].copy())

    def start():
        chunks.clear()
        s = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=on_audio, blocksize=0)
        s.start()
        state["stream"], state["started"] = s, time.time()
        beep((660, 60), (990, 60))
        log("recording")

    def stop():
        s, state["stream"] = state["stream"], None
        time.sleep(0.12)  # catch the tail of the last word
        s.stop(); s.close()
        beep((990, 60), (660, 60))
        audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        jobs.put(audio)

    def worker():
        while True:
            audio = jobs.get()
            try:
                if len(audio) < RATE * 0.3:
                    log("too short"); continue
                t0 = time.time()
                lang = None if LANG == "auto" else LANG
                if lang is None and LANGS:
                    _, _, probs = model.detect_language(audio)
                    probs = dict(probs)
                    lang = max(LANGS, key=lambda l: probs.get(l, 0.0))
                segs, info = model.transcribe(audio, beam_size=1, vad_filter=True, language=lang,
                                              condition_on_previous_text=False)
                text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.6).strip()
                log(f"{len(audio)/RATE:.1f}s audio -> {time.time()-t0:.2f}s [{info.language}] {text!r}")
                if any(c.isalnum() for c in text):
                    wow = paste(text)
                    if wow:
                        log("pasted into WoW chat")
            except Exception:
                log(traceback.format_exc())

    threading.Thread(target=worker, daemon=True).start()

    if not user32.RegisterHotKey(None, 1, mods, vk):
        log(f"could not register hotkey {HOTKEY}: another program uses it. Change it in settings.ini.")
        winsound.Beep(300, 400)
        return
    beep((880, 80), (880, 80))  # ready
    log("ready")

    WM_HOTKEY, WM_TIMER = 0x0312, 0x0113
    user32.SetTimer(None, 0, 1000, None)  # wake up every second for the length limit
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_HOTKEY:
            try:
                stop() if state["stream"] else start()
            except Exception:
                log(traceback.format_exc()); state["stream"] = None; winsound.Beep(300, 300)
        elif msg.message == WM_TIMER and state["stream"] and time.time() - state["started"] > MAX_SEC:
            log("max length reached"); stop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        raise
