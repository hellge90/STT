#!/usr/bin/env bash
# Set up STT Dictation (local voice typing with Whisper) on Linux.
# Tested on Ubuntu + GNOME; also handles Debian, Fedora, Arch and openSUSE, Wayland or X11.
# Run from this folder as your normal user (not root):   ./setup.sh
# Options (environment variables):
#   STT_KEY="F11"        hotkey (GNOME only; GNOME syntax, e.g. "<Ctrl><Alt>space")
#   SUDO="sudo"          command used for the few steps that need root
# It is safe to run again: every step checks first and skips what is done.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KEY="${STT_KEY:-}"
SUDO="${SUDO:-sudo}"
VENV="$DIR/.venv"
UNIT="$HOME/.config/systemd/user/stt.service"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/stt-dictation/stt.env"
STATE="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/stt.state"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/applications/io.github.hellge90.STTDictation.desktop"
KB_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/stt-dictate/"
KB_SCHEMA="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$KB_PATH"

say()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!! %s\033[0m\n' "$*"; }

[ "$(id -u)" -ne 0 ] || { echo "Run as your normal user, not root."; exit 1; }

# 1. System packages ----------------------------------------------------------
say "1/6 System packages"
if   command -v apt-get >/dev/null; then PM=apt
elif command -v dnf     >/dev/null; then PM=dnf
elif command -v pacman  >/dev/null; then PM=pacman
elif command -v zypper  >/dev/null; then PM=zypper
else PM=unknown; fi
# package that provides each tool, per package manager: apt dnf pacman zypper
pkg() {
  case "$1:$PM" in
    pw-record:apt) echo pipewire-bin ;;   pw-record:dnf) echo pipewire-utils ;;
    pw-record:pacman) echo pipewire ;;    pw-record:zypper) echo pipewire-tools ;;
    wl-copy:*) echo wl-clipboard ;;
    xclip:*) echo xclip ;;
    xprop:apt) echo x11-utils ;;          xprop:pacman) echo xorg-xprop ;; xprop:*) echo xprop ;;
    gsettings:apt) echo libglib2.0-bin ;; gsettings:zypper) echo glib2-tools ;; gsettings:*) echo glib2 ;;
    window:apt) echo python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 ;;   window:dnf) echo python3-gobject gtk4 libadwaita ;;
    window:pacman) echo python-gobject gtk4 libadwaita ;;       window:zypper) echo python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 ;;
    venv:apt) echo python3-venv ;;        venv:pacman) echo python ;; venv:*) echo python3 ;;
  esac
}
need=()
command -v pw-record >/dev/null || need+=("$(pkg pw-record)")
if [ -n "${WAYLAND_DISPLAY:-}" ]; then command -v wl-copy >/dev/null || need+=("$(pkg wl-copy)")
else command -v xclip >/dev/null || need+=("$(pkg xclip)"); fi
command -v xprop >/dev/null || need+=("$(pkg xprop)")   # to see whether World of Warcraft is the window in use
if [[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* ]]; then command -v gsettings >/dev/null || need+=("$(pkg gsettings)"); fi
python3 -c "import ensurepip, venv" 2>/dev/null || need+=("$(pkg venv)")
WINDOW_CHECK='import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); from gi.repository import Adw'
# shellcheck disable=SC2207
/usr/bin/python3 -c "$WINDOW_CHECK" 2>/dev/null || need+=($(pkg window))
if [ ${#need[@]} -eq 0 ]; then
  echo "All present."
elif [ "$PM" = unknown ]; then
  echo "Please install these with your package manager, then run ./setup.sh again: ${need[*]}"; exit 1
else
  echo "Installing: ${need[*]}"
  case $PM in
    apt)    $SUDO apt-get update && $SUDO apt-get install -y "${need[@]}" ;;
    dnf)    $SUDO dnf install -y "${need[@]}" ;;
    pacman) $SUDO pacman -S --needed --noconfirm "${need[@]}" ;;
    zypper) $SUDO zypper --non-interactive install "${need[@]}" ;;
  esac
fi
if ! pw-record --help >/dev/null 2>&1 || ! command -v pw-cli >/dev/null || ! pw-cli info 0 >/dev/null 2>&1; then
  warn "PipeWire audio does not seem to be running. Most current distros use it; recording needs it."
fi

# 2. Virtual keyboard access (/dev/uinput) ------------------------------------
say "2/6 Access to /dev/uinput (used to press the paste key)"
if [ -w /dev/uinput ]; then
  echo "Already writable."
else
  echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' \
    | $SUDO tee /etc/udev/rules.d/60-stt-uinput.rules >/dev/null
  $SUDO modprobe uinput || true
  $SUDO udevadm control --reload-rules
  $SUDO udevadm trigger --name-match=uinput || true
  sleep 1
  [ -w /dev/uinput ] && echo "Done." || warn "Still not writable: log out and back in, then run ./setup.sh again."
fi

# 3. Python environment --------------------------------------------------------
say "3/6 Python environment in $VENV"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q faster-whisper numpy
GPU=0
if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then
  GPU=1
  echo "NVIDIA GPU found: $(nvidia-smi --query-gpu=name --format=csv,noheader | head -1); installing CUDA libraries"
  "$VENV/bin/pip" install -q nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
else
  echo "No NVIDIA GPU found: it will run on the processor with a smaller model (a bit slower)."
fi
SP="$("$VENV/bin/python" -c 'import site; print(site.getsitepackages()[0])')"
LDP=""
[ $GPU -eq 1 ] && LDP="$SP/nvidia/cublas/lib:$SP/nvidia/cudnn/lib"

# 4. Whisper model ---------------------------------------------------------------
mkdir -p "$(dirname "$CONFIG")"
[ -f "$CONFIG" ] || cp "$DIR/stt.env" "$CONFIG"   # your settings; kept when you run this again
MODEL="$(grep -E '^STT_MODEL=' "$CONFIG" | cut -d= -f2 || true)"
DEVICE="$(grep -E '^STT_DEVICE=' "$CONFIG" | cut -d= -f2 || true)"
LANG_SET="$(grep -E '^STT_LANG=' "$CONFIG" | cut -d= -f2 || true)"
LANGS_SET="$(grep -E '^STT_LANGS=' "$CONFIG" | cut -d= -f2 || true)"
# presets.py looks at the PC's specs, unless you picked a model yourself
MODEL="$("$VENV/bin/python" -c 'import sys; sys.path.insert(0, sys.argv[1]); import presets; print(presets.model_to_download(*sys.argv[2:]))' \
  "$DIR" "${MODEL:-auto}" "${DEVICE:-auto}" "${LANG_SET:-auto}" "$LANGS_SET")"
say "4/6 Downloading Whisper model '$MODEL' (once; 1.6 GB for large-v3-turbo, 490 MB for small, 150 MB for base)"
"$VENV/bin/python" -c "from faster_whisper.utils import download_model; print(download_model('$MODEL'))" 2>&1 \
  | grep -v 'HF_TOKEN' || true

# 5. User service ------------------------------------------------------------------
say "5/6 Background service (starts with your login) and the STT Dictation window"
chmod +x "$DIR/stt_daemon.py" "$DIR/stt-toggle" "$DIR/settings_window.py" "$DIR/uninstall.sh"
mkdir -p "$(dirname "$UNIT")"
cat > "$UNIT" <<EOF
[Unit]
Description=STT Dictation (local voice typing)
After=graphical-session.target pipewire.service
PartOf=graphical-session.target

[Service]
WorkingDirectory=$DIR
EnvironmentFile=$CONFIG
Environment=LD_LIBRARY_PATH=$LDP
ExecStart=$VENV/bin/python -u $DIR/stt_daemon.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=graphical-session.target
EOF
systemctl --user daemon-reload
systemctl --user enable stt.service >/dev/null 2>&1
rm -f "$STATE"
systemctl --user restart stt.service
mkdir -p "$(dirname "$APP")"
cat > "$APP" <<EOF
[Desktop Entry]
Type=Application
Name=STT Dictation
Comment=Talk instead of typing: status, hotkey, languages and hands-free
Exec=/usr/bin/python3 "$DIR/settings_window.py"
Icon=$DIR/stt.png
Terminal=false
Categories=Utility;Accessibility;
Keywords=stt;voice;speech;typing;microphone;hotkey;whisper;
EOF

# 6. Hotkey ---------------------------------------------------------------------
say "6/6 Hotkey"
HOTKEY_DONE=0
if [[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* ]] && command -v gsettings >/dev/null; then
  LIST="$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)"
  if [[ "$LIST" != *"$KB_PATH"* ]]; then
    if [[ "$LIST" == "@as []" || "$LIST" == "[]" ]]; then NEW="['$KB_PATH']"
    else NEW="${LIST%]}, '$KB_PATH']"; fi
    gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$NEW"
  fi
  OLD="$(gsettings get "$KB_SCHEMA" binding | tr -d "'")"
  KEY="${KEY:-${OLD:-F11}}"   # keep the key you picked earlier
  gsettings set "$KB_SCHEMA" name 'STT Dictation'
  gsettings set "$KB_SCHEMA" command "$DIR/stt-toggle"
  gsettings set "$KB_SCHEMA" binding "$KEY"
  HOTKEY_DONE=1
  echo "GNOME shortcut set: $KEY"
else
  warn "Your desktop (${XDG_CURRENT_DESKTOP:-unknown}) is not GNOME, so add the shortcut yourself (one minute):"
  echo "   Open your desktop's keyboard shortcut settings, add a custom shortcut, and set"
  echo "     Command:  $DIR/stt-toggle"
  echo "     Key:      F11 (or any key you like)"
  echo "   KDE Plasma: System Settings > Keyboard > Shortcuts > Add New > Command or Script"
  echo "   Xfce:       Settings > Keyboard > Application Shortcuts > Add"
  echo "   Cinnamon:   Settings > Keyboard > Shortcuts > Custom Shortcuts"
fi

# Check -------------------------------------------------------------------------------
say "Checking the service"
for _ in $(seq 1 90); do
  case "$(cat "$STATE" 2>/dev/null)" in ready|nomic|error) break ;; esac
  sleep 1
done
journalctl --user -u stt.service -n 4 --no-pager -o cat
if systemctl --user is-active --quiet stt.service; then
  if [ $HOTKEY_DONE -eq 1 ]; then
    printf '\n\033[1;32mReady. Press %s and talk. It stops when you go quiet.\033[0m\n' "$KEY"
  else
    printf '\n\033[1;32mReady once the shortcut above is added. Test it now with: %s/stt-toggle\033[0m\n' "$DIR"
  fi
  echo "To change the hotkey, languages, silence timer or wake phrase: open STT Dictation from your apps."
  setsid /usr/bin/python3 "$DIR/settings_window.py" >/dev/null 2>&1 &
else
  warn "Service is not running. See: journalctl --user -u stt.service -e"; exit 1
fi
