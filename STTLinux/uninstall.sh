#!/usr/bin/env bash
# Remove the dictation service and hotkey. Keeps this folder; pass --all to also delete
# the Python environment (.venv) and the downloaded Whisper models.
set -uo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KB_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/stt-dictate/"

systemctl --user disable --now stt.service 2>/dev/null
rm -f "$HOME/.config/systemd/user/stt.service"
systemctl --user daemon-reload

if command -v gsettings >/dev/null; then
  LIST="$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)"
  NEW="$(python3 -c "import ast,sys; l=[x for x in ast.literal_eval(sys.argv[1].replace('@as ','')) if x!=sys.argv[2]]; print(l)" "$LIST" "$KB_PATH")"
  gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$NEW"
  gsettings reset-recursively "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$KB_PATH"
fi

if [ "${1:-}" = "--all" ]; then
  rm -rf "$DIR/.venv" "$HOME"/.cache/huggingface/hub/models--Systran--faster-whisper-* \
         "$HOME"/.cache/huggingface/hub/models--mobiuslabsgmbh--faster-whisper-*
fi
echo "Removed. (The /dev/uinput udev rule, if setup added one, is /etc/udev/rules.d/60-stt-uinput.rules.)"
