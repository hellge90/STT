"""Change STT Dictation's hotkey: press the key (or combination) you want, click Save.
Saves it to settings.ini and restarts STT Dictation."""
import os, re, subprocess, sys, time
import tkinter as tk

HERE = os.path.dirname(os.path.abspath(__file__))
INI = os.path.join(HERE, "settings.ini")
PIDFILE = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "STTDictation", "stt.pid")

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


def current_hotkey():
    try:
        m = re.search(r"^\s*hotkey\s*=\s*(.+?)\s*$", open(INI, encoding="utf-8").read(), re.M)
        return m.group(1) if m else "F11"
    except OSError:
        return "F11"


def save_hotkey(hk):
    text = open(INI, encoding="utf-8", newline="").read()
    if re.search(r"^\s*hotkey\s*=", text, re.M):
        text = re.sub(r"^(\s*hotkey\s*=)[^\r\n]*", lambda m: f"{m.group(1)} {hk}", text, count=1, flags=re.M)
    else:
        text = text.replace("[general]", f"[general]\nhotkey = {hk}", 1)
    with open(INI, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def stop_app():
    try:
        pid = int(open(PIDFILE).read().strip())
        os.kill(pid, 9)  # TerminateProcess on Windows
        time.sleep(0.5)
    except (OSError, ValueError):
        pass


def start_app():
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    subprocess.Popen([pyw if os.path.exists(pyw) else sys.executable, os.path.join(HERE, "stt_windows.py")],
                     cwd=HERE, creationflags=0x00000008)  # DETACHED_PROCESS


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    stop_app()  # otherwise the current hotkey is grabbed by the app and never reaches this window

    root = tk.Tk()
    root.title("STT Dictation - Change hotkey")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    old = current_hotkey()
    chosen = {"hk": None}

    tk.Label(root, text="Press the key or key combination you want to use.",
             font=("Segoe UI", 11)).pack(padx=24, pady=(20, 4))
    tk.Label(root, text=f"Current hotkey: {old}", font=("Segoe UI", 9), fg="#555").pack()
    shown = tk.Label(root, text="...", font=("Segoe UI", 22, "bold"), width=16)
    shown.pack(pady=14)
    hint = tk.Label(root, text="Examples: F9, Ctrl+Alt+Space, Num0", font=("Segoe UI", 9), fg="#555")
    hint.pack()
    buttons = tk.Frame(root)
    buttons.pack(pady=18)

    def on_key(e):
        vk = e.keycode
        if vk in MODIFIER_VKS:
            return "break"
        name = NAMES.get(vk)
        if not name:
            hint.config(text="That key can't be used. Try another one.", fg="#b00")
            return "break"
        mods = []
        if e.state & 0x0004: mods.append("ctrl")
        if e.state & 0x20000: mods.append("alt")
        if e.state & 0x0001: mods.append("shift")
        if not mods and (len(name) == 1 or name in TYPING_KEYS):
            hint.config(text=f"'{name}' alone would stop you typing it. Add Ctrl or Alt.", fg="#b00")
            save_btn.config(state="disabled")
            return "break"
        hk = "+".join(mods + [name])
        chosen["hk"] = hk
        shown.config(text=hk.replace("ctrl", "Ctrl").replace("alt", "Alt").replace("shift", "Shift"))
        hint.config(text="Click Save to use this key.", fg="#060")
        save_btn.config(state="normal")
        return "break"

    def save():
        save_hotkey(chosen["hk"])
        root.destroy()

    def close():
        root.destroy()

    save_btn = tk.Button(buttons, text="Save", width=10, state="disabled", command=save)
    save_btn.pack(side="left", padx=6)
    tk.Button(buttons, text="Cancel", width=10, command=close).pack(side="left", padx=6)
    # on the window, not bind_all: Tk's own Alt, F10 and Tab bindings would win there and swallow those keys
    root.bind("<KeyPress>", on_key)
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(100, root.focus_force)
    root.mainloop()
    start_app()  # back on, with the new key (or the old one after Cancel)


if __name__ == "__main__":
    main()
