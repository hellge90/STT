#!/usr/bin/python3
"""The STT Dictation window for Linux: shows if it is running, and changes the hotkey, languages, silence
timer, wake phrase and sounds. Saves to ~/.config/stt-dictation/stt.env and restarts the service."""
import os, re, subprocess, sys, time
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk
import presets, report

HERE = os.path.dirname(os.path.abspath(__file__))
APP_ID = "io.github.hellge90.STTDictation"
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
STATEFILE = os.path.join(RUNTIME, "stt.state")
LASTFILE = os.path.join(RUNTIME, "stt-last.txt")
CONFIG = os.path.join(GLib.get_user_config_dir(), "stt-dictation", "stt.env")
KEYS_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KEYS_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/stt-dictate/"
GNOME = "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "") and \
    Gio.SettingsSchemaSource.get_default().lookup(KEYS_SCHEMA, True) is not None

WOW_KEYS = ["none", "enter", "space"]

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


# ---------- settings file (edited line by line, so the comments in it stay) ----------
def read_settings():
    values = {}
    for path in (os.path.join(HERE, "stt.env"), CONFIG):
        try:
            for line in open(path, encoding="utf-8"):
                m = re.match(r"\s*(STT_\w+)=(.*)", line)
                if m:
                    values[m[1]] = m[2].strip().strip("\"'")
        except OSError:
            pass
    return values


def write_settings(values):
    path = CONFIG if os.path.exists(CONFIG) else os.path.join(HERE, "stt.env")
    text = open(path, encoding="utf-8").read()
    for key, value in values.items():
        line = f"{key}={value}"
        text, n = re.subn(rf"^{key}=.*$", lambda _: line, text, count=1, flags=re.M)
        if not n:
            text = text.rstrip("\n") + f"\n{line}\n"
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(CONFIG + ".new", CONFIG)


# ---------- the background service and its shortcut ----------
def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args, "stt.service"], capture_output=True, text=True).stdout.strip()


def read_log(*args):
    return subprocess.run(["journalctl", "--user", "-u", "stt.service", "--no-pager", *args], capture_output=True,
                          text=True, errors="replace").stdout


def app_state():
    try:
        return open(STATEFILE).read().strip()
    except OSError:
        return ""


def shortcut():
    return Gio.Settings.new_with_path(KEYS_SCHEMA + ".custom-keybinding", KEYS_PATH)


def used_by(accel):
    """Name of another GNOME shortcut that uses this key, if any."""
    want = Gtk.accelerator_parse(accel)[-2:]
    same = lambda a: bool(a) and Gtk.accelerator_parse(a)[-2:] == want
    source = Gio.SettingsSchemaSource.get_default()
    for schema in ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings",
                   "org.gnome.mutter.wayland.keybindings", KEYS_SCHEMA):
        found = source.lookup(schema, True)
        if not found:
            continue
        settings = Gio.Settings.new(schema)
        for key in found.list_keys():
            value = settings.get_value(key)
            if key != "custom-keybindings" and value.get_type_string() == "as" and any(map(same, value.unpack())):
                return found.get_key(key).get_summary() or key
    for path in Gio.Settings.new(KEYS_SCHEMA).get_strv("custom-keybindings"):
        if path != KEYS_PATH:
            s = Gio.Settings.new_with_path(KEYS_SCHEMA + ".custom-keybinding", path)
            if same(s.get_string("binding")):
                return s.get_string("name") or "another shortcut"
    return None


def pretty(accel):
    ok = Gtk.accelerator_parse(accel)
    return Gtk.accelerator_get_label(ok[-2], ok[-1]) or accel or "None"


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="STT Dictation", default_width=540, default_height=645)
        self.capturing, self.loading, self.started, self.state = False, True, 0.0, None
        cfg = self.cfg = read_settings()
        get = lambda k, d: cfg.get(k, d)
        yes = lambda k, d: get(k, d).lower() in ("yes", "true", "on", "1")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bar = Adw.HeaderBar()
        self.save_btn = Gtk.Button(label="Save", sensitive=False)
        self.save_btn.add_css_class("suggested-action")
        self.save_btn.connect("clicked", self.on_save)
        bar.pack_start(self.save_btn)
        box.append(bar)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=12, margin_bottom=20,
                       margin_start=20, margin_end=20)
        # scrolls when the screen is too small for all of it
        box.append(Gtk.ScrolledWindow(child=page, propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      vexpand=True))
        self.set_content(box)

        # status
        top = Gtk.Box(spacing=12)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.add_css_class("title-3")
        # always two lines high, so the window doesn't jump when the text changes
        self.help = Gtk.Label(xalign=0, yalign=0, wrap=True, lines=2, height_request=40, max_width_chars=50)
        self.help.add_css_class("dim-label")
        texts.append(self.status); texts.append(self.help)
        self.toggle = Gtk.Button(valign=Gtk.Align.CENTER, width_request=80)
        self.toggle.connect("clicked", self.on_toggle)
        top.append(texts); top.append(self.toggle)
        page.append(top)

        # hotkey
        group = Adw.PreferencesGroup()
        page.append(group)
        self.key_row = Adw.ActionRow(title="Hotkey")
        group.add(self.key_row)
        if GNOME:
            self.accel = shortcut().get_string("binding") or get("STT_KEY", "F11")
            self.key = Gtk.Label(label=pretty(self.accel))
            self.key.add_css_class("heading")
            self.key_row.add_suffix(self.key)
            self.change = Gtk.Button(label="Change…", valign=Gtk.Align.CENTER)
            self.change.connect("clicked", self.on_change)
            self.key_row.add_suffix(self.change)
        else:
            self.accel = ""
            self.key_row.set_subtitle("Set it in your desktop's keyboard settings, with this command:\n"
                                      + GLib.markup_escape_text(os.path.join(HERE, "stt-toggle")))

        # dictation
        group = Adw.PreferencesGroup(title="Dictation")
        page.append(group)
        lang, langs = get("STT_LANG", "auto") or "auto", get("STT_LANGS", "en,no").replace(" ", "")
        # the ticked languages; none = any language
        self.langs = [c for c in (langs.split(",") if lang == "auto" else [lang]) if c in LANGUAGES]
        self.lang_row = Adw.ActionRow(title="Languages")
        choose = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)
        choose.connect("clicked", self.on_languages)
        self.lang_row.add_suffix(choose)
        group.add(self.lang_row)
        self.show_languages()

        try:
            silence = max(0.0, float(get("STT_SILENCE", "2").replace(",", ".")))
        except ValueError:
            silence = 2.0
        row = Adw.ActionRow(title="Stop by itself when I go quiet", subtitle="Seconds of silence")
        self.silence = Gtk.SpinButton.new_with_range(0.5, 30, 0.5)
        self.silence.set_valign(Gtk.Align.CENTER)
        self.silence.set_value(silence or 2)
        self.silence.connect("value-changed", self.changed)
        row.add_suffix(self.silence)
        self.auto_stop = self.switch(row, silence > 0)
        group.add(row)

        row = Adw.ActionRow(title="Beep when it starts and stops listening")
        self.beeps = self.switch(row, yes("STT_BEEPS", "yes"))
        group.add(row)

        group = Adw.PreferencesGroup(title="Speech model")
        page.append(group)
        self.model = get("STT_MODEL", "auto") or "auto"
        self.models = {"auto": "Automatic", **{k: p["label"] for k, p in presets.PRESETS.items()}}
        self.models.setdefault(self.model, self.model)  # a Whisper model you named in stt.env yourself
        self.model_row = Adw.ComboRow(title="Setting", model=Gtk.StringList.new(list(self.models.values())))
        self.model_row.set_selected(list(self.models).index(self.model))
        self.model_row.connect("notify::selected", self.changed)
        group.add(self.model_row)
        self.picked = Adw.ActionRow(title="Picked for this PC")
        again = Gtk.Button(label="Detect again", valign=Gtk.Align.CENTER)
        again.connect("clicked", self.on_detect)
        self.picked.add_suffix(again)
        group.add(self.picked)

        group = Adw.PreferencesGroup(title="Hands-free")
        page.append(group)
        row = Adw.ActionRow(title="Also start when I say",
                            subtitle="The microphone then listens all the time. Nothing is saved or leaves this PC.")
        self.phrase = Gtk.Entry(text=get("STT_WAKE_PHRASE", "Hey dude") or "Hey dude", valign=Gtk.Align.CENTER,
                                width_chars=12, max_width_chars=12)
        self.phrase.connect("changed", self.changed)
        row.add_suffix(self.phrase)
        self.wake = self.switch(row, yes("STT_WAKE", "no"))
        group.add(row)

        group = Adw.PreferencesGroup(title="World of Warcraft")
        page.append(group)
        self.wow = Adw.ComboRow(title="Open the chat box for me", subtitle="Presses your chat key before the text is pasted",
                                model=Gtk.StringList.new(["Off", "With Enter", "With Space"]))
        key = get("STT_WOW_KEY", "none").lower()
        self.wow.set_selected(WOW_KEYS.index(key) if key in WOW_KEYS else 0)
        self.wow.connect("notify::selected", self.changed)
        group.add(self.wow)

        bottom = Gtk.Box(spacing=8)
        for text, action in (("Open log", self.on_log), ("Report a problem…", self.on_report), ("Uninstall…", self.on_uninstall)):
            b = Gtk.Button(label=text)
            b.connect("clicked", action)
            bottom.append(b)
        self.hint = Gtk.Label(xalign=1, hexpand=True, wrap=True, max_width_chars=22, justify=Gtk.Justification.RIGHT,
                              height_request=40)
        bottom.append(self.hint)
        page.append(bottom)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.connect("close-request", self.on_close)
        self.loading = False
        if systemctl("is-active") != "active":
            self.start()
        self.refresh()
        GLib.timeout_add(700, self.refresh)

    def switch(self, row, on):
        s = Gtk.Switch(active=on, valign=Gtk.Align.CENTER)
        s.connect("notify::active", self.changed)
        row.add_suffix(s)
        row.set_activatable_widget(s)
        return s

    # ----- status -----
    def start(self):
        self.started = time.time()
        try:
            os.remove(STATEFILE)
        except OSError:
            pass
        systemctl("reset-failed")
        systemctl("restart")

    def refresh(self):
        active, state = systemctl("is-active"), app_state()
        running = active in ("active", "activating", "reloading")
        key = pretty(self.accel) if GNOME else "your shortcut"
        cfg = self.cfg
        if self.capturing:
            text, css, tip = "Press the key you want", "warning", \
                "For example F9 or Ctrl+Alt+Space. If something else reacts to it, that key is taken: try another one."
        elif state == "error" and (active == "failed" or active == "activating"):
            text, css, tip = "It stopped because of an error", "error", "Click Open log to see what happened."
        elif active == "failed":
            text, css, tip = "It stopped because of an error", "error", "Click Open log to see what happened."
        elif not running and time.time() - self.started > 3:
            text, css, tip = "Stopped", "dim-label", "Click Start to use it again."
        elif state == "ready":
            wake = cfg.get("STT_WAKE", "no") == "yes"
            text = f"Ready: press {key} or say “{cfg.get('STT_WAKE_PHRASE', 'Hey dude')}”" if wake else f"Ready: press {key} and talk"
            s = cfg.get("STT_SILENCE", "2")
            tip = f"Press {key} again when you are done." if s in ("0", "0.0") else \
                f"It stops after {s} seconds of silence, or when you press {key} again."
            css, tip = "success", tip + " You can close this window."
        elif state == "nomic":
            text, css, tip = "No sound from the microphone", "error", "Check the microphone in Settings > Sound > Input, then try again."
        else:
            text, css, tip = "Starting…", "warning", "Loading the speech model. The first time, this can take a few minutes."
        if (text, tip) != self.state:
            self.state = (text, tip)
            self.status.set_text(text); self.help.set_text(tip)
            for c in ("error", "success", "warning", "dim-label"):
                self.status.remove_css_class(c)
            self.status.add_css_class(css)
        self.running = text not in ("Stopped", "It stopped because of an error")
        self.toggle.set_label("Stop" if self.running else "Start")
        self.picked.set_subtitle(GLib.markup_escape_text(presets.describe(presets.saved(), cfg.get("STT_DEVICE", "auto"))))
        return True

    def on_toggle(self, _):
        if self.running:
            self.started = 0.0
            systemctl("stop")
        else:
            self.start()
        self.refresh()

    # ----- hotkey -----
    def on_change(self, _):
        if self.capturing:
            return self.end_capture()
        self.capturing = True
        # otherwise GNOME takes the current hotkey and it never reaches this window
        shortcut().set_string("binding", ""); Gio.Settings.sync()
        self.key.set_text("Press a key…")
        self.change.set_label("Cancel")
        self.set_focus(None)
        self.say("Esc to cancel")
        self.refresh()

    def end_capture(self):
        self.capturing = False
        shortcut().set_string("binding", self.accel); Gio.Settings.sync()
        self.key.set_text(pretty(self.accel))
        self.change.set_label("Change…")
        self.refresh()

    def on_key(self, _, keyval, code, mods):
        if not self.capturing:
            return False
        if Gdk.keyval_name(keyval) in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Meta_L", "Meta_R",
                                       "Super_L", "Super_R", "ISO_Level3_Shift", "Caps_Lock", "Num_Lock"):
            return True
        mods &= Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK
        if keyval == Gdk.KEY_Escape and not mods:
            self.end_capture()
            self.say("")
            return True
        if mods & Gdk.ModifierType.SHIFT_MASK:  # the key without Shift, e.g. 1 rather than !
            ok, plain, *_ = self.get_display().translate_key(code, 0, 0)
            keyval = plain if ok else keyval
        keyval = Gdk.keyval_to_lower(keyval)
        name = Gdk.keyval_name(keyval)
        typing = Gdk.keyval_to_unicode(keyval) or name in ("Return", "Tab", "BackSpace", "Delete", "Left", "Right", "Up", "Down")
        if typing and not mods & ~Gdk.ModifierType.SHIFT_MASK:
            self.say("That key alone would stop you typing it. Add Ctrl or Alt.", bad=True)
            return True
        accel = Gtk.accelerator_name(keyval, mods)
        taken = used_by(accel)
        if taken:
            self.say(f"{pretty(accel)} is already used for: {taken}. Try another one.", bad=True)
            return True
        self.accel = accel
        self.end_capture()
        self.say("Hotkey changed.")
        return True

    def say(self, text, bad=False):
        self.hint.set_text(text)
        (self.hint.add_css_class if bad else self.hint.remove_css_class)("error")

    # ----- speech model -----
    def on_detect(self, _):
        systemctl("stop")
        presets.forget()  # the service looks at the PC again when it starts
        self.start()
        self.refresh()

    # ----- languages -----
    def show_languages(self):
        names = [LANGUAGES[c] for c in self.langs]
        self.lang_row.set_subtitle("Any (detected automatically)" if not names else " + ".join(names) if len(names) < 4
                                   else f"{names[0]}, {names[1]} + {len(names) - 2} more")

    def on_languages(self, _):
        win = Adw.Window(transient_for=self, modal=True, title="Languages", default_width=380, default_height=560)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bar = Adw.HeaderBar(show_end_title_buttons=False)
        cancel, ok = Gtk.Button(label="Cancel"), Gtk.Button(label="OK")
        ok.add_css_class("suggested-action")
        bar.pack_start(cancel); bar.pack_end(ok)
        box.append(bar)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=12,
                        margin_start=12, margin_end=12)
        box.append(inner)
        text = Gtk.Label(label="Tick the languages you speak. With more than one ticked, it detects which one you are "
                         "using each time. Few ticks work best: short sentences are easily mistaken for another language.",
                         wrap=True, xalign=0)
        inner.append(text)
        any_box = Gtk.CheckButton(label="Detect any language automatically", active=not self.langs)
        inner.append(any_box)
        search = Gtk.SearchEntry(placeholder_text="Search")
        inner.append(search)
        lst = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        lst.add_css_class("boxed-list")
        checks = {}
        for c in self.langs + [c for c in LANGUAGES if c not in self.langs]:  # yours first
            row = Adw.ActionRow(title=LANGUAGES[c])
            checks[c] = Gtk.CheckButton(active=c in self.langs, valign=Gtk.Align.CENTER)
            row.add_prefix(checks[c])
            row.set_activatable_widget(checks[c])
            checks[c].connect("toggled", lambda b: any_box.set_active(not any(x.get_active() for x in checks.values())))
            lst.append(row)
        any_box.connect("toggled", lambda b: b.get_active() and [x.set_active(False) for x in checks.values()])
        lst.set_filter_func(lambda row: search.get_text().lower() in row.get_title().lower())
        search.connect("search-changed", lambda _: lst.invalidate_filter())
        inner.append(Gtk.ScrolledWindow(child=lst, vexpand=True))

        def done(_):
            self.langs = [c for c in LANGUAGES if checks[c].get_active()]
            self.show_languages()
            self.changed()
            win.close()

        cancel.connect("clicked", lambda _: win.close())
        ok.connect("clicked", done)
        win.set_content(box)
        win.present()

    # ----- saving and closing -----
    def changed(self, *_):
        if not self.loading:
            self.save_btn.set_sensitive(True)
            self.say("Click Save to use your changes.")

    def on_save(self, _):
        # only letters, digits, spaces and ' - are kept, so nothing in it can break the settings file
        phrase = " ".join(re.sub(r"[^\w\s'-]", " ", self.phrase.get_text()).split()).lstrip("'- ")
        if self.wake.get_active() and len(re.sub(r"[\W_]", "", phrase)) < 5:
            return self.say("Pick a longer phrase, two words or more, so it doesn't start by accident.", bad=True)
        self.silence.update()
        model = list(self.models)[self.model_row.get_selected()]
        try:
            write_settings({**({"STT_MODEL": model} if model != self.model else {}),
                            "STT_LANG": self.langs[0] if len(self.langs) == 1 else "auto",
                            "STT_LANGS": ",".join(self.langs),
                            "STT_SILENCE": f"{self.silence.get_value():g}" if self.auto_stop.get_active() else "0",
                            "STT_WAKE": "yes" if self.wake.get_active() else "no",
                            "STT_WAKE_PHRASE": phrase or "Hey dude",
                            "STT_WOW_KEY": WOW_KEYS[self.wow.get_selected()],
                            "STT_BEEPS": "yes" if self.beeps.get_active() else "no"})
        except OSError as e:
            return self.say(f"Could not save: {e}", bad=True)
        self.cfg, self.model = read_settings(), model
        self.save_btn.set_sensitive(False)
        self.say("Saved.")
        self.start()
        self.refresh()

    def on_close(self, _):
        if self.capturing:
            self.end_capture()
        return False

    def on_log(self, _):
        path = os.path.join(RUNTIME, "stt-log.txt")  # only you can read this folder, and it is emptied when you log out
        with open(path, "w") as f:
            f.write(report.clean(read_log("-n", "500", "-o", "short-iso")))
        Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(path), self.get_display().get_app_launch_context())

    def on_report(self, _):
        win = Adw.Window(transient_for=self, modal=True, title="Report a problem", default_width=520, default_height=600)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bar = Adw.HeaderBar(show_end_title_buttons=False)
        close, copy, send = Gtk.Button(label="Close"), Gtk.Button(label="Copy"), Gtk.Button(label="Send…")
        send.add_css_class("suggested-action")
        bar.pack_start(close); bar.pack_end(send); bar.pack_end(copy)
        box.append(bar)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                        margin_start=12, margin_end=12)
        box.append(inner)

        def label(text, *css):
            l = Gtk.Label(label=text, wrap=True, xalign=0)
            for c in css:
                l.add_css_class(c)
            inner.append(l)

        label("What went wrong? If it heard you wrong, write what you said.")
        problem = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=6, left_margin=6)
        inner.append(Gtk.Frame(child=Gtk.ScrolledWindow(child=problem, height_request=70)))
        include = Gtk.CheckButton(label="Include the last sentence it typed")
        inner.append(include)
        label("This is the whole report. Nothing you dictated is in it unless you tick the box:", "dim-label")
        preview = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=6, left_margin=6)
        inner.append(Gtk.Frame(child=Gtk.ScrolledWindow(child=preview, vexpand=True)))
        label("Send opens GitHub in your browser with the report copied: press Ctrl+V there, then Submit. You need a free "
              "GitHub account, and everyone can read what is posted there. Without an account, click Copy and send it to "
              "whoever gave you the program.", "dim-label", "caption")
        names = ("MODEL", "DEVICE", "LANG", "LANGS", "SILENCE", "WAKE", "WOW_KEY", "PASTE")
        settings = {n.lower(): self.cfg.get("STT_" + n, "") for n in names}
        log = read_log("-n", "200", "-o", "cat")

        def show(*_):
            b = problem.get_buffer()
            preview.get_buffer().set_text(report.build(
                log, settings, self.cfg.get("STT_DEVICE", "auto"), b.get_text(b.get_start_iter(), b.get_end_iter(), False),
                report.last_sentence(LASTFILE) if include.get_active() else None))

        def on_copy(_):
            b = preview.get_buffer()
            self.get_clipboard().set(b.get_text(b.get_start_iter(), b.get_end_iter(), False))
            self.say("Report copied. Press Ctrl+V to paste it.")

        def on_send(_):
            on_copy(_)
            Gio.AppInfo.launch_default_for_uri(report.ISSUES, self.get_display().get_app_launch_context())

        problem.get_buffer().connect("changed", show)
        include.connect("toggled", show)
        close.connect("clicked", lambda _: win.close())
        copy.connect("clicked", on_copy)
        send.connect("clicked", on_send)
        show()
        win.set_content(box)
        win.present()

    def on_uninstall(self, _):
        win = Adw.Window(transient_for=self, modal=True, title="Uninstall", default_width=400, resizable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_top=24, margin_bottom=24,
                      margin_start=24, margin_end=24)
        title = Gtk.Label(label="Uninstall STT Dictation?")
        title.add_css_class("title-3")
        box.append(title)
        box.append(Gtk.Label(label="This removes the background program, the hotkey, your settings and the speech "
                             f"models. The folder {HERE} stays; delete it yourself afterwards.", wrap=True, xalign=0))
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel, go = Gtk.Button(label="Cancel"), Gtk.Button(label="Uninstall")
        go.add_css_class("destructive-action")
        cancel.connect("clicked", lambda _: win.close())

        def uninstall(_):
            subprocess.run([os.path.join(HERE, "uninstall.sh"), "--all"])
            self.get_application().quit()

        go.connect("clicked", uninstall)
        buttons.append(cancel); buttons.append(go)
        box.append(buttons)
        win.set_content(box)
        win.present()


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):  # opening it again shows the window that is already open
        (self.get_active_window() or Window(self)).present()


if __name__ == "__main__":
    GLib.set_prgname(APP_ID)
    sys.exit(App().run())
