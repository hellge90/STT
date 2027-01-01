"""Puts together a problem report that is safe to share. The log never holds what you dictated; only the last
sentence is kept, apart from the log, and it goes in the report only if you tick the box for it.
The same file is in STTLinux/ and STTWindows/: change both."""
import os, platform, re
import presets

VERSION = "1.3"
ISSUES = "https://github.com/hellge90/STT/issues/new?title=Problem+report&body=" \
         "Click+here%2C+press+Ctrl%2BV+to+paste+the+report%2C+and+then+Submit."
LOG_LINES = 80


def clean(text):
    """Take out what is private: sentences logged by older versions, the wake phrase and the user name in folders."""
    text = re.sub(r"(audio -> [\d.]+s \[\w+\]) ['\"].*", r"\1 (text removed)", text)
    text = re.sub(r"(wake phrase) ['\"].*", r"\1 on", text)
    return re.sub(r"(?i)([a-z]:[\\/]+users[\\/]+|/home/)[^\\/\r\n'\"]+", r"\1...", text)


def heard(seconds, took, language, text):
    """The log line for one dictation: how long it took and how many words, but not which."""
    return f"{seconds:.1f}s audio -> {took:.2f}s [{language}] {len(text.split())} words"


def system():
    if platform.system() == "Linux":
        try:
            name = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
        except OSError:
            name = "Linux"
        return f"{name}, {os.environ.get('XDG_CURRENT_DESKTOP', '?')}, {os.environ.get('XDG_SESSION_TYPE', '?')}"
    return platform.platform()


def build(log, settings, device="auto", problem="", last=None):
    """settings: {name: value} to show. last: the last dictated sentence, only when the user chose to include it."""
    lines = clean(log).strip().splitlines()[-LOG_LINES:]
    parts = [f"**What happened:** {problem.strip() or '(not filled in)'}"]
    if last is not None:
        parts.append(f"**The last thing it typed:** {last.strip() or '(nothing yet)'}")
    parts.append("\n".join([f"- STT Dictation {VERSION} on {system()}",
                            f"- Picked for this PC: {presets.describe(presets.saved(), device)}",
                            "- " + ", ".join(f"{k}: {v or '-'}" for k, v in settings.items())]))
    parts.append("```\n" + ("\n".join(lines).replace("```", "'''") or "(the log is empty)") + "\n```")
    return "\n\n".join(parts) + "\n"


# ---------- the last sentence, kept apart from the log ----------
def remember(path, text):
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        pass


def last_sentence(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError):
        return ""
