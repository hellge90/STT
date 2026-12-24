#!/usr/bin/env python3
"""Push-to-dictate daemon: keeps Whisper loaded on the GPU, records on toggle,
transcribes locally and pastes the text into the focused window.

Control it through the Unix socket with `stt-toggle` (toggle | start | stop | cancel).
Settings (environment variables, see stt.env):
  STT_MODEL     Whisper model           (default large-v3-turbo)
  STT_LANG      language code or "auto" (default auto)
  STT_LANGS     with auto: only pick among these (default en,no)
  STT_PASTE     shift-insert | ctrl-v | ctrl-shift-v | none   (default shift-insert)
  STT_DEVICE    auto | cuda | cpu       (default auto: GPU if it works, else CPU)
  STT_MAX_SEC   auto-stop after this many seconds (default 120)
"""
import ctypes, fcntl, os, shutil, socket, struct, subprocess, threading, time, wave
import numpy as np

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
SOCK = os.path.join(RUNTIME, "stt.sock")
MODEL = os.environ.get("STT_MODEL", "large-v3-turbo")
LANG = os.environ.get("STT_LANG", "auto")
LANGS = [l.strip() for l in os.environ.get("STT_LANGS", "en,no").split(",") if l.strip()]
PASTE = os.environ.get("STT_PASTE", "shift-insert")
DEVICE = os.environ.get("STT_DEVICE", "auto")
MAX_SEC = float(os.environ.get("STT_MAX_SEC", "120"))
RATE = 16000


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------- virtual keyboard (raw /dev/uinput, no root needed with the logind ACL) ----------
EV_SYN, EV_KEY = 0, 1
KEYS = {"shift": 42, "ctrl": 29, "insert": 110, "v": 47}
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


# ---------- recorder ----------
class Recorder:
    def __init__(self):
        self.proc, self.buf, self.reader, self.started = None, bytearray(), None, 0.0

    @property
    def active(self):
        return self.proc is not None

    def start(self):
        self.buf = bytearray()
        self.proc = subprocess.Popen(["pw-record", "--rate", str(RATE), "--channels", "1",
                                      "--format", "f32", "--latency", "20ms", "--raw", "-"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.started = time.time()
        self.reader = threading.Thread(target=self._read, daemon=True); self.reader.start()

    def _read(self):
        p = self.proc
        while True:
            chunk = p.stdout.read1(8192) if p else b""
            if not chunk:
                break
            self.buf += chunk

    def stop(self):
        p, self.proc = self.proc, None
        if not p:
            return np.zeros(0, np.float32)
        time.sleep(0.12)  # catch the tail of the last word
        p.terminate(); p.wait(); self.reader.join(1)
        n = len(self.buf) // 4 * 4
        return np.frombuffer(bytes(self.buf[:n]), dtype=np.float32).copy()


# ---------- main ----------
def main():
    from faster_whisper import WhisperModel
    t = time.time()
    try:
        if DEVICE == "cpu":
            raise RuntimeError("cpu requested")
        model = WhisperModel(MODEL, device="cuda", compute_type="float16")
        model.transcribe(np.zeros(RATE, np.float32), beam_size=1)  # warm up CUDA kernels
    except Exception as e:
        if DEVICE == "cuda":
            raise
        log(f"GPU not used ({e}); running on CPU")
        model = WhisperModel(MODEL, device="cpu", compute_type="int8")
    log(f"model {MODEL} ready in {time.time() - t:.1f}s")
    kb = VirtualKeyboard() if PASTE in COMBOS else None
    rec, lock = Recorder(), threading.Lock()

    def finish(cancel=False):
        audio = rec.stop()
        if cancel:
            beep("cancel"); log("cancelled"); return
        beep("stop")
        if len(audio) < RATE * 0.3:
            log("too short"); return
        t0 = time.time()
        lang = None if LANG == "auto" else LANG
        if lang is None and LANGS:
            _, _, probs = model.detect_language(audio)
            probs = dict(probs)
            lang = max(LANGS, key=lambda l: probs.get(l, 0.0))
        segs, info = model.transcribe(audio, beam_size=1, vad_filter=True, language=lang,
                                      condition_on_previous_text=False)
        segs = [s for s in segs if s.no_speech_prob < 0.6]
        text = " ".join(s.text.strip() for s in segs).strip()
        log(f"{len(audio)/RATE:.1f}s audio -> {time.time()-t0:.2f}s [{info.language}] {text!r}")
        if not any(c.isalnum() for c in text):
            return  # silence/noise hallucinations like "!!!!" or "..."
        copy_text(text + " ")
        if kb:
            time.sleep(0.05)
            kb.combo(COMBOS[PASTE])

    def watchdog():
        while True:
            time.sleep(1)
            with lock:
                if rec.active and time.time() - rec.started > MAX_SEC:
                    log("max length reached"); finish()

    threading.Thread(target=watchdog, daemon=True).start()

    if os.path.exists(SOCK):
        os.unlink(SOCK)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    srv.bind(SOCK); os.chmod(SOCK, 0o600)
    log("listening on", SOCK)
    while True:
        cmd = srv.recv(64).decode().strip()
        with lock:
            if cmd == "toggle":
                cmd = "stop" if rec.active else "start"
            if cmd == "start" and not rec.active:
                rec.start(); beep("start"); log("recording")
            elif cmd == "stop" and rec.active:
                finish()
            elif cmd == "cancel" and rec.active:
                finish(cancel=True)


if __name__ == "__main__":
    main()
