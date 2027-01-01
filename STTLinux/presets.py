"""Picks a speech model that suits this PC. Reads the specs (memory, processor, graphics card) and chooses one
of three ready-made settings; it never runs a speed test. The same file is in STTLinux/ and STTWindows/: change both.
"""
import ctypes, json, os, subprocess

# ---------- the settings and when they are picked: edit here ----------
# device: where it runs when the device setting is "auto". On a PC without a usable NVIDIA card that is always "cpu".
# english: used instead of model when English is the only language ticked; it is the same size and better at English.
PRESETS = {
    "light": {"label": "Light", "model": "base", "english": "base.en", "device": "cpu"},
    "balanced": {"label": "Balanced", "model": "small", "device": "cuda"},
    "high": {"label": "High accuracy", "model": "large-v3-turbo", "device": "cuda"},
}
COMPUTE = {"cuda": "float16", "cpu": "int8"}
MIN_RAM_GB = 7        # less gives light. 7, because a PC with 8 GB reports a bit less than 8
BALANCED_VRAM_GB = 3  # less graphics memory than this gives light
HIGH_VRAM_GB = 6      # from here high accuracy: it needs about 2 GB, and a game needs the rest

if os.name == "nt":
    _folder = os.path.join(os.environ.get("LOCALAPPDATA", os.path.dirname(os.path.abspath(__file__))), "STTDictation")
else:
    _folder = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "stt-dictation")
# What was picked is kept here, apart from your own settings, so picking can never overwrite those
SAVED = os.path.join(_folder, "detected.json")


# ---------- reading the specs (None = could not be read) ----------
class _MemoryStatus(ctypes.Structure):  # MEMORYSTATUSEX
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32), ("total", ctypes.c_uint64),
                ("others", ctypes.c_uint64 * 6)]


def ram_gb():
    try:
        if os.name == "nt":
            m = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return None
            total = m.total
        else:
            total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        return round(total / 1024 ** 3, 1) if total > 0 else None
    except Exception:
        return None


def nvidia_card():
    """(name, graphics memory in GB) of the NVIDIA card with the most memory."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # no NVIDIA driver, or it doesn't answer
        return None, None
    cards = []
    for line in out.stdout.splitlines() if out.returncode == 0 else []:
        name, _, mib = line.rpartition(",")
        try:
            cards.append((round(float(mib) / 1024, 1), name.strip()))
        except ValueError:  # e.g. [N/A]
            pass
    return max(cards)[::-1] if cards else (None, None)


def has_cuda():
    """Whether the speech engine can use the card."""
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def read_specs():
    gpu, vram = nvidia_card()
    return {"ram_gb": ram_gb(), "cores": os.cpu_count(), "gpu": gpu, "vram_gb": vram, "cuda": has_cuda()}


# ---------- picking ----------
def pick(specs):
    ram, vram = specs.get("ram_gb"), specs.get("vram_gb")
    if None in (ram, vram, specs.get("cores")) or not specs.get("cuda") or ram < MIN_RAM_GB or vram < BALANCED_VRAM_GB:
        return "light"
    return "high" if vram >= HIGH_VRAM_GB else "balanced"


def saved():
    """What was picked before: {"setting": ..., "specs": {...}}, or None."""
    try:
        with open(SAVED, encoding="utf-8") as f:
            found = json.load(f)
        return found if found["setting"] in PRESETS and isinstance(found["specs"], dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(found):
    try:
        os.makedirs(os.path.dirname(SAVED), exist_ok=True)
        with open(SAVED + ".new", "w", encoding="utf-8") as f:
            json.dump(found, f, indent=2)
        os.replace(SAVED + ".new", SAVED)
    except OSError:  # then it is picked again next time
        pass


def detect():
    """Read the specs, pick a setting and save it."""
    specs = read_specs()
    found = {"setting": pick(specs), "specs": specs}
    save(found)
    return found


def card_used(found, used):
    """Remember whether the graphics card really worked, so the window shows what is running. It is tried again every start."""
    if found.get("card_failed", False) == used:
        found["card_failed"] = not used
        save(found)


def forget():
    """Pick again the next time dictation starts."""
    try:
        os.remove(SAVED)
    except OSError:
        pass


def only_english(lang, langs):
    return lang == "en" or (lang == "auto" and langs == ["en"])


def choose(model, device, picked, english=False):
    """What to load: (model, whether to try the graphics card, model for the processor if that is not used).
    model and device are the user's settings: "auto", one of PRESETS or the name of a Whisper model.
    english: whether English is the only language ticked."""
    name = lambda p: p.get("english", p["model"]) if english else p["model"]
    if model in ("", "auto"):
        p = PRESETS["light" if device == "cpu" else picked]
        fallback = name(PRESETS["light"])
    else:
        p = PRESETS.get(model, {"model": model, "device": "cuda"})
        fallback = name(p)
    gpu = device == "cuda" or (device != "cpu" and p["device"] == "cuda")
    return name(p), gpu, fallback if gpu else name(p)


def model_to_download(model, device, lang="auto", langs=""):
    """For the installers: look at the PC (again) and say which Whisper model it will use."""
    langs = [l.strip() for l in langs.split(",") if l.strip()]
    return choose(model, device, detect()["setting"], only_english(lang, langs))[0]


def describe(found, device="auto"):
    """What was picked and why, for the STT Dictation window."""
    if not found:
        return "Not checked yet"
    s, size = found["specs"], lambda gb: f"{gb:.0f} GB" if gb else "unknown"
    if device == "cpu":
        name, card = "light", "set to use only the processor"
    elif found.get("card_failed") and s.get("gpu"):
        name, card = "light", f"{s['gpu']} could not be used, see the log"
    else:
        name = found["setting"]
        card = f"{s.get('gpu')} with {size(s.get('vram_gb'))}" if s.get("gpu") and s.get("cuda") else "no usable NVIDIA card"
    return f"{PRESETS[name]['label']} ({card}, {size(s.get('ram_gb'))} memory, {s.get('cores') or 'unknown'} processor threads)"
