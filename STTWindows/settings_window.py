"""The STT Dictation window: shows if it is running, and changes the hotkey, language, speech model, sounds and
World of Warcraft options. Saves to settings.ini and restarts the program (stt_windows.py)."""
import configparser, ctypes, os, re, subprocess, sys, time
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk

import presets, report

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "STTDictation")
INI = os.path.join(HERE, "settings.ini")
PIDFILE, STATEFILE, LOGFILE, LASTFILE = (os.path.join(DATA, f) for f in ("stt.pid", "stt.state", "stt.log", "stt-last.txt"))
TITLE = "STT Dictation"

kernel32, user32 = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32", use_last_error=True)
kernel32.OpenMutexW.restype = kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
user32.FindWindowW.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

# Windows virtual-key codes -> names that stt_windows.py understands
NAMES = {0x20: "space", 0x0D: "enter", 0x09: "tab", 0x2D: "insert", 0x2E: "delete", 0x24: "home",
         0x23: "end", 0x21: "pageup", 0x22: "pagedown", 0x13: "pause", 0x91: "scrolllock",
         0x14: "capslock", 0x90: "numlock", 0xC0: "`"}
NAMES.update({0x6F + n: f"F{n}" for n in range(1, 25)})
NAMES.update({0x60 + n: f"num{n}" for n in range(10)})
NAMES.update({c: chr(c).lower() for c in range(ord("A"), ord("Z") + 1)})
NAMES.update({c: chr(c) for c in range(ord("0"), ord("9") + 1)})
MODIFIER_VKS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}
TYPING_KEYS = {"space", "enter", "tab", "capslock"}  # would break normal typing on their own
VK_ESCAPE = 0x1B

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


# ---------- settings.ini (edited line by line, so the comments in it stay) ----------
def read_settings():
    cfg = configparser.ConfigParser()
    cfg.read(INI, encoding="utf-8-sig")
    return cfg


def with_setting(text, section, key, value):
    line = f"{key} = {value}".rstrip()
    m = re.search(rf"^\[{section}\][^\n]*\n?", text, re.M)
    if not m:
        return text.rstrip() + f"\r\n\r\n[{section}]\r\n{line}\r\n"
    end = re.search(r"^\[", text[m.end():], re.M)
    end = m.end() + end.start() if end else len(text)
    body, n = re.subn(rf"^{key}[ \t]*=[^\r\n]*", lambda _: line, text[m.end():end], count=1, flags=re.M)
    return text[:m.end()] + (body if n else f"{line}\r\n{body}") + text[end:]


def write_settings(values):
    try:
        text = open(INI, encoding="utf-8-sig", newline="").read()
    except FileNotFoundError:
        text = ""
    for (section, key), value in values.items():
        text = with_setting(text, section, key, value)
    with open(INI, "w", encoding="utf-8", newline="") as f:
        f.write(text)


# ---------- the program itself ----------
def is_running():
    h = kernel32.OpenMutexW(0x00100000, False, "Local\\STTDictationMutex")
    if h:
        kernel32.CloseHandle(h)
    return bool(h)


def stop_app():
    if not is_running():  # then the number in the pid file may belong to some other program by now
        return
    try:
        os.kill(int(open(PIDFILE).read().strip()), 9)  # TerminateProcess on Windows
    except (OSError, ValueError):
        pass
    for _ in range(30):
        if not is_running():
            break
        time.sleep(0.1)


def start_app():
    try:
        os.remove(STATEFILE)
    except OSError:
        pass
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    subprocess.Popen([pyw if os.path.exists(pyw) else sys.executable, os.path.join(HERE, "stt_windows.py")],
                     cwd=HERE, creationflags=0x00000008)  # DETACHED_PROCESS


def app_state():
    try:
        return open(STATEFILE, encoding="utf-8").read().strip()
    except OSError:
        return ""


def pretty(hk):
    return "+".join(p.capitalize() if len(p) > 1 else p.upper() for p in hk.split("+"))


class Window:
    def __init__(self, root):
        self.root, self.capturing, self.was_running, self.started = root, False, False, 0.0
        root.title(TITLE)
        root.resizable(False, False)
        try:
            root.iconbitmap(default=os.path.join(HERE, "stt.ico"))
        except tk.TclError:
            pass
        cfg = read_settings()
        get = lambda s, k, d: cfg.get(s, k, fallback=d).strip()
        yes = lambda s, k, d: cfg.getboolean(s, k, fallback=d)
        self.hotkey = get("general", "hotkey", "F11")
        lang, langs = get("general", "language", "auto"), get("general", "languages", "en,no").replace(" ", "")
        # the ticked languages; none = any language
        self.langs = [c for c in (langs.split(",") if lang == "auto" else [lang]) if c in LANGUAGES]
        try:
            silence = max(0.0, float(get("general", "stop_after_silence", "2").replace(",", ".")))
        except ValueError:
            silence = 2.0
        self.auto_stop = tk.BooleanVar(value=silence > 0)
        self.silence = tk.StringVar(value=f"{silence or 2:g}")
        self.wake = tk.BooleanVar(value=yes("wake", "enabled", False))
        self.phrase = tk.StringVar(value=get("wake", "phrase", "Hey dude") or "Hey dude")
        self.beeps = tk.BooleanVar(value=yes("general", "beeps", True))
        self.open_chat = tk.BooleanVar(value=yes("wow", "open_chat", True))
        self.send = tk.BooleanVar(value=yes("wow", "send", False))
        self.model, self.device = get("general", "model", "auto") or "auto", get("general", "device", "auto")
        self.models = {"auto": "Automatic", **{k: p["label"] for k, p in presets.PRESETS.items()}}
        self.models.setdefault(self.model, self.model)  # a Whisper model you named in settings.ini yourself

        style = ttk.Style()
        style.configure(".", font=("Segoe UI", 10))
        style.configure("Status.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Key.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Hint.TLabel", font=("Segoe UI", 9), foreground="#555")
        main = ttk.Frame(root, padding=20)
        main.pack()

        top = ttk.Frame(main)
        top.pack(fill="x")
        self.status = ttk.Label(top, style="Status.TLabel", width=38)
        self.status.pack(side="left")
        self.toggle = ttk.Button(top, width=9, command=self.on_toggle)
        self.toggle.pack(side="right")
        # always two lines high, so the buttons don't move when the text changes
        self.help = tk.Label(main, font=("Segoe UI", 9), fg="#555", wraplength=460, height=2, justify="left", anchor="nw")
        self.help.pack(fill="x", pady=(2, 14))

        box = ttk.LabelFrame(main, text="Hotkey", padding=12)
        box.pack(fill="x")
        self.key = ttk.Label(box, text=pretty(self.hotkey), style="Key.TLabel")
        self.key.pack(side="left")
        self.change = ttk.Button(box, text="Change...", command=self.on_change)
        self.change.pack(side="right")
        self.hint = ttk.Label(main, style="Hint.TLabel")
        self.hint.pack(fill="x", pady=(2, 8))

        box = ttk.LabelFrame(main, text="Dictation", padding=12)
        box.pack(fill="x")
        box.columnconfigure(1, weight=1)
        row = ttk.Frame(box)
        row.grid(row=0, column=0, columnspan=2, sticky="we")
        ttk.Label(row, text="Languages:").pack(side="left")
        self.lang_text = ttk.Label(row, width=36)
        self.lang_text.pack(side="left", padx=6)
        ttk.Button(row, text="Choose...", command=self.on_languages).pack(side="right")
        self.show_languages()
        row = ttk.Frame(box)
        row.grid(row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Checkbutton(row, text="Stop by itself when I have been quiet for", variable=self.auto_stop,
                        command=self.changed).pack(side="left")
        self.spin = ttk.Spinbox(row, textvariable=self.silence, from_=0.5, to=30, increment=0.5, width=5,
                                format="%.1f")
        self.spin.pack(side="left", padx=6)
        ttk.Label(row, text="seconds").pack(side="left")
        self.silence.trace_add("write", lambda *a: self.changed())
        row = ttk.Frame(box)
        row.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Checkbutton(row, text="Also start when I say", variable=self.wake, command=self.changed).pack(side="left")
        ttk.Entry(row, textvariable=self.phrase, width=20).pack(side="left", padx=6)
        self.phrase.trace_add("write", lambda *a: self.changed())
        ttk.Label(box, text="The microphone then listens all the time. Nothing is saved or leaves this PC.",
                  style="Hint.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", padx=(22, 0))
        ttk.Checkbutton(box, text="Beep when it starts and stops listening", variable=self.beeps,
                        command=self.changed).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        box = ttk.LabelFrame(main, text="Speech model", padding=12)
        box.pack(fill="x", pady=(10, 0))
        row = ttk.Frame(box)
        row.pack(fill="x")
        self.model_box = ttk.Combobox(row, values=list(self.models.values()), state="readonly", width=24)
        self.model_box.current(list(self.models).index(self.model))
        self.model_box.bind("<<ComboboxSelected>>", lambda e: self.changed())
        self.model_box.pack(side="left")
        ttk.Button(row, text="Detect again", command=self.on_detect).pack(side="right")
        # always two lines high, like the help text at the top
        self.picked = tk.Label(box, font=("Segoe UI", 9), fg="#555", wraplength=430, height=2, justify="left", anchor="nw")
        self.picked.pack(fill="x", pady=(6, 0))

        box = ttk.LabelFrame(main, text="World of Warcraft", padding=12)
        box.pack(fill="x", pady=(10, 0))
        ttk.Checkbutton(box, text="Open the chat box for me", variable=self.open_chat,
                        command=self.changed).pack(anchor="w")
        ttk.Checkbutton(box, text="Send the message right away", variable=self.send,
                        command=self.changed).pack(anchor="w", pady=(4, 0))

        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=(18, 0))
        ttk.Button(bottom, text="Uninstall...", command=self.on_uninstall).pack(side="left")
        ttk.Button(bottom, text="Open log", command=self.on_log).pack(side="left", padx=6)
        ttk.Button(bottom, text="Report a problem...", command=self.on_report).pack(side="left")
        ttk.Button(bottom, text="Close", command=self.close).pack(side="right")
        self.save_btn = ttk.Button(bottom, text="Save", state="disabled", command=self.on_save)
        self.save_btn.pack(side="right", padx=6)

        # on the window, not bind_all: Tk's own Alt, F10 and Tab bindings would win there and swallow those keys
        root.bind("<KeyPress>", self.on_key)
        root.protocol("WM_DELETE_WINDOW", self.close)
        if not is_running():
            self.start()
        self.refresh()
        root.update_idletasks()  # centre it, so it also fits on a small screen
        x, y = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2, (root.winfo_screenheight() - root.winfo_reqheight()) // 2 - 40
        root.geometry(f"+{max(0, x)}+{max(0, y)}")
        root.after(100, root.focus_force)

    # ----- status -----
    def start(self):
        self.started = time.time()
        start_app()

    def refresh(self):
        self.show_status()
        self.root.after(500, self.refresh)

    def show_status(self):
        running, state, hk = is_running(), app_state(), pretty(self.saved_hotkey())
        if self.capturing or (self.was_running and not running):
            text, color, tip = "Paused", "#555", "It starts again when you save or close this window."
        elif running and state == "ready":
            text, color, tip = self.how_to_start(hk), "#07750b", self.how_to_stop(hk) + " The text appears where your cursor is. You can close this window."
        elif running and state == "nomic":
            text, color, tip = "No microphone", "#b00000", "Check the microphone in Windows Settings > System > Sound > Input, and that apps may use it, then try again."
        elif running or (not state and time.time() - self.started < 15):
            text, color, tip = "Starting...", "#8a5a00", "Loading the speech model. This can take up to a minute, or longer if it has to be downloaded first."
        elif state == "hotkey":
            text, color, tip = f"{hk} is used by another program", "#b00000", "Pick another hotkey below."
        elif state == "error":
            text, color, tip = "It stopped because of an error", "#b00000", "Click Open log to see what happened."
        else:
            text, color, tip = "Stopped", "#555", "Click Start to use it again."
        self.status.config(text=text, foreground=color)
        self.help.config(text=tip)
        self.toggle.config(text="Stop" if text != "Paused" and (running or text == "Starting...") else "Start",
                           state="disabled" if text == "Paused" else "normal")
        self.picked.config(text="Picked for this PC: " + presets.describe(presets.saved(), self.device))

    def how_to_start(self, hk):
        cfg = read_settings()
        if cfg.getboolean("wake", "enabled", fallback=False):
            return f"Ready: press {hk} or say \"{cfg.get('wake', 'phrase', fallback='Hey dude')}\""
        return f"Ready: press {hk} and talk"

    def how_to_stop(self, hk):
        cfg = read_settings()
        s = cfg.get("general", "stop_after_silence", fallback="2").strip()
        if s in ("0", "0.0"):
            return f"Press {hk} again when you are done."
        return f"It stops after {s} seconds of silence, or when you press {hk} again."

    def saved_hotkey(self):
        return read_settings().get("general", "hotkey", fallback="F11").strip()

    def on_toggle(self):
        if is_running():
            stop_app()
            self.started = 0.0
            try:
                os.remove(STATEFILE)
            except OSError:
                pass
        else:
            self.start()
        self.show_status()

    # ----- hotkey -----
    def on_change(self):
        if self.capturing:
            return self.end_capture()
        self.was_running = self.was_running or is_running()
        stop_app()  # otherwise the current hotkey is grabbed by the app and never reaches this window
        self.capturing = True
        self.key.config(text="Press a key...")
        self.change.config(text="Cancel")
        self.say("Examples: F9, Ctrl+Alt+Space, Num0")
        self.root.focus_force()
        self.show_status()

    def end_capture(self):
        self.capturing = False
        self.key.config(text=pretty(self.hotkey))
        self.change.config(text="Change...")
        if self.save_btn.instate(["disabled"]):  # nothing to save: carry on as before
            self.resume()
            self.say("")

    def resume(self):
        if self.was_running and not is_running():
            self.start()
        self.was_running = False
        self.show_status()

    def on_key(self, e):
        if not self.capturing or e.widget.winfo_toplevel() != self.root:
            return None
        vk = e.keycode
        if vk in MODIFIER_VKS:
            return "break"
        if vk == VK_ESCAPE:
            self.end_capture()
            return "break"
        name = NAMES.get(vk)
        if not name:
            self.say("That key can't be used. Try another one.", bad=True)
            return "break"
        mods = []
        if e.state & 0x0004: mods.append("ctrl")
        if e.state & 0x20000: mods.append("alt")
        if e.state & 0x0001: mods.append("shift")
        if not mods and (len(name) == 1 or name in TYPING_KEYS):
            self.say(f"'{name}' alone would stop you typing it. Add Ctrl or Alt.", bad=True)
            return "break"
        self.hotkey = "+".join(mods + [name])
        self.changed()
        self.end_capture()
        return "break"

    def say(self, text, bad=False):
        self.hint.config(text=text, foreground="#b00000" if bad else "#555")

    # ----- speech model -----
    def on_detect(self):
        if self.capturing:
            return self.say("Pick a hotkey first, or click Cancel.", bad=True)
        stop_app()
        presets.forget()  # the program looks at the PC again when it starts
        self.was_running = False
        self.start()
        self.show_status()

    # ----- languages -----
    def show_languages(self):
        names = [LANGUAGES[c] for c in self.langs]
        text = "any (detected automatically)" if not names else names[0] if len(names) == 1 else \
            " + ".join(names) if len(names) == 2 else f"{names[0]} + {len(names) - 1} more"
        self.lang_text.config(text=text)

    def on_languages(self):
        win = tk.Toplevel(self.root)
        win.title("Languages")
        win.resizable(False, False)
        win.transient(self.root)
        win.geometry(f"+{self.root.winfo_rootx() + 60}+{self.root.winfo_rooty() + 40}")
        box = ttk.Frame(win, padding=16)
        box.pack()
        ttk.Label(box, text="Tick the languages you speak. With more than one ticked, it detects which one "
                  "you are using each time.", wraplength=300).pack(anchor="w")
        ticked, detect_any = list(self.langs), tk.BooleanVar(value=not self.langs)
        order = ticked + [c for c in LANGUAGES if c not in ticked]  # yours first
        frame = ttk.Frame(box)
        frame.pack(fill="both", pady=10)
        lst = tk.Listbox(frame, height=14, width=36, activestyle="none", font=("Segoe UI", 10), exportselection=False)
        bar = ttk.Scrollbar(frame, command=lst.yview)
        lst.config(yscrollcommand=bar.set)
        lst.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")

        def draw():
            top = lst.yview()[0]
            lst.delete(0, "end")
            for c in order:
                lst.insert("end", f"  {chr(0x2611) if c in ticked else chr(0x2610)}  {LANGUAGES[c]}")
            lst.config(fg="#999" if detect_any.get() else "#000")
            lst.yview_moveto(top)

        def click(e):
            i = lst.nearest(e.y)
            if i >= 0:
                (ticked.remove if order[i] in ticked else ticked.append)(order[i])
                detect_any.set(not ticked)
                draw()
            return "break"

        def ok():
            self.langs = [] if detect_any.get() else [c for c in LANGUAGES if c in ticked]
            self.show_languages()
            self.changed()
            win.destroy()

        lst.bind("<Button-1>", click)
        ttk.Checkbutton(box, text="Detect any language automatically", variable=detect_any,
                        command=draw).pack(anchor="w")
        ttk.Label(box, text="Few ticks work best: short sentences are easily mistaken for another language.",
                  style="Hint.TLabel", wraplength=300).pack(anchor="w", pady=(2, 12))
        ttk.Button(box, text="OK", command=ok).pack(side="right")
        ttk.Button(box, text="Cancel", command=win.destroy).pack(side="right", padx=6)
        draw()
        win.grab_set()
        win.focus_force()

    # ----- saving and closing -----
    def changed(self):
        self.save_btn.config(state="normal")
        self.say("Click Save to use your changes.")

    def on_save(self):
        if self.capturing:
            self.capturing = False
            self.key.config(text=pretty(self.hotkey))
            self.change.config(text="Change...")
        try:
            silence = float(self.silence.get().replace(",", "."))
            if not 0.5 <= silence <= 30:
                raise ValueError
        except ValueError:
            return self.say("Seconds of silence must be a number from 0.5 to 30.", bad=True)
        phrase = " ".join(self.phrase.get().split())
        if self.wake.get() and len(re.sub(r"[\W_]", "", phrase)) < 5:
            return self.say("Pick a longer phrase, two words or more, so it doesn't start by accident.", bad=True)
        values = {("general", "hotkey"): self.hotkey,
                  ("wake", "enabled"): "yes" if self.wake.get() else "no",
                  ("wake", "phrase"): phrase or "Hey dude",
                  ("general", "stop_after_silence"): f"{silence:g}" if self.auto_stop.get() else "0",
                  ("general", "beeps"): "yes" if self.beeps.get() else "no",
                  ("wow", "open_chat"): "yes" if self.open_chat.get() else "no",
                  ("wow", "send"): "yes" if self.send.get() else "no"}
        values["general", "language"] = self.langs[0] if len(self.langs) == 1 else "auto"
        values["general", "languages"] = ",".join(self.langs)
        model = list(self.models)[self.model_box.current()]
        if model != self.model:
            values["general", "model"] = model
        try:
            write_settings(values)
        except OSError as e:
            return self.say(f"Could not save: {e}", bad=True)
        self.model = model
        self.save_btn.config(state="disabled")
        self.say("Saved.")
        self.was_running = False
        stop_app()
        self.start()
        self.show_status()

    def close(self):
        self.resume()
        self.root.destroy()

    def on_log(self):
        if os.path.exists(LOGFILE):
            subprocess.Popen(["notepad.exe", LOGFILE])
        else:
            self.say("There is no log yet.")

    def on_report(self):
        win = tk.Toplevel(self.root)
        win.title("Report a problem")
        win.resizable(False, False)
        win.transient(self.root)
        win.geometry(f"+{self.root.winfo_rootx() - 20}+{max(0, self.root.winfo_rooty() - 10)}")
        box = ttk.Frame(win, padding=16)
        box.pack()
        ttk.Label(box, text="What went wrong? If it heard you wrong, write what you said.").pack(anchor="w")
        problem = tk.Text(box, height=3, width=66, font=("Segoe UI", 10), wrap="word")
        problem.pack(pady=(4, 8))
        include = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text="Include the last sentence it typed", variable=include,
                        command=lambda: show()).pack(anchor="w")
        ttk.Label(box, text="This is the whole report. Nothing you dictated is in it unless you tick the box:",
                  style="Hint.TLabel").pack(anchor="w", pady=(10, 2))
        preview = tk.Text(box, height=14, width=78, font=("Consolas", 8), wrap="word", state="disabled", bg="#f4f4f4")
        preview.pack()
        ttk.Label(box, text="Send opens GitHub in your browser with the report copied: press Ctrl+V there, then Submit. "
                  "You need a free GitHub account, and everyone can read what is posted there. Without an account, "
                  "click Copy and send it to whoever gave you the program.", style="Hint.TLabel",
                  wraplength=460).pack(anchor="w", pady=(8, 10))
        cfg = read_settings()
        get = lambda s, k: cfg.get(s, k, fallback="").strip()
        settings = {k: get("general", k) for k in ("model", "device", "language", "languages", "stop_after_silence", "hotkey")}
        settings.update({"hands-free": get("wake", "enabled"), "wow open_chat": get("wow", "open_chat"), "wow send": get("wow", "send")})
        try:
            with open(LOGFILE, encoding="utf-8", errors="replace") as f:
                log = f.read()
        except OSError:
            log = ""

        def text():
            return report.build(log, settings, get("general", "device") or "auto", problem.get("1.0", "end"),
                                report.last_sentence(LASTFILE) if include.get() else None)

        def show():
            preview.config(state="normal")
            preview.delete("1.0", "end")
            preview.insert("1.0", text())
            preview.config(state="disabled")

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(text())
            self.root.update()
            self.say("Report copied. Press Ctrl+V to paste it.")

        def send():
            copy()
            os.startfile(report.ISSUES)

        problem.bind("<KeyRelease>", lambda e: show())
        ttk.Button(box, text="Send...", command=send).pack(side="right")
        ttk.Button(box, text="Copy", command=copy).pack(side="right", padx=6)
        ttk.Button(box, text="Close", command=win.destroy).pack(side="right")
        show()
        win.grab_set()
        problem.focus_force()

    def on_uninstall(self):
        os.startfile(os.path.join(HERE, "Uninstall.bat"), cwd=os.environ.get("TEMP", HERE))
        self.root.destroy()  # it asks before it removes anything


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("STTDictation.Settings")
    except Exception:
        pass
    global _mutex
    _mutex = kernel32.CreateMutexW(None, False, "Local\\STTDictationWindowMutex")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS: show the window that is already open
        hwnd = user32.FindWindowW(None, TITLE)
        if hwnd:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
        return
    root = tk.Tk()
    Window(root)
    root.mainloop()


if __name__ == "__main__":
    main()
