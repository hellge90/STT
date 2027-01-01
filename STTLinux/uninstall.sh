#!/usr/bin/env bash
# Remove the dictation service, hotkey and app entry. Keeps this folder; pass --all to also delete
# your settings, the Python environment (.venv) and the downloaded Whisper models.
set -uo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KB_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/stt-dictate/"

systemctl --user disable --now stt.service 2>/dev/null
rm -f "$HOME/.config/systemd/user/stt.service"
systemctl --user daemon-reload
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/io.github.hellge90.STTDictation.desktop"
R="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
rm -f "$R"/stt.sock "$R"/stt.state "$R"/stt-log.txt "$R"/stt-last.txt "$R"/stt-{start,stop,cancel}.wav

if command -v gsettings >/dev/null; then
  LIST="$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)"
  NEW="$(python3 -c "import ast,sys; l=[x for x in ast.literal_eval(sys.argv[1].replace('@as ','')) if x!=sys.argv[2]]; print(l)" "$LIST" "$KB_PATH")"
  gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$NEW"
  gsettings reset-recursively "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$KB_PATH"
fi

if [ "${1:-}" = "--all" ]; then
  # Hugging Face keeps the models' data in a folder shared with other programs, so let it delete only ours
  "$DIR/.venv/bin/python" - <<'EOF'
from huggingface_hub import scan_cache_dir
ours = {"Systran/faster-whisper-small", "Systran/faster-whisper-base", "Systran/faster-whisper-base.en", "mobiuslabsgmbh/faster-whisper-large-v3-turbo"}
cache = scan_cache_dir()
found = [rev.commit_hash for repo in cache.repos if repo.repo_id in ours for rev in repo.revisions]
if found:
    cache.delete_revisions(*found).execute()
EOF
  rm -rf "$DIR/.venv" "${XDG_CONFIG_HOME:-$HOME/.config}/stt-dictation"
fi
echo "Removed. (The /dev/uinput udev rule, if setup added one, is /etc/udev/rules.d/60-stt-uinput.rules.)"
