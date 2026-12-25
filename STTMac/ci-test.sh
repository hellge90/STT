#!/bin/bash
# Tests the built app on a throwaway Mac at GitHub. Don't run this on your own Mac: it changes privacy settings.
[ "$GITHUB_ACTIONS" = true ] || { echo "Only for GitHub's test machines."; exit 1; }
set -uo pipefail
OUT="$PWD/out"; mkdir -p "$OUT"; FAILED=0
ID=io.github.hellge90.STTDictation
APP="$HOME/Applications/STT Dictation.app"
LOG="$HOME/Library/Logs/STT Dictation/stt.log"
INI="$HOME/Library/Application Support/STT Dictation/settings.ini"
shot() { screencapture -x "$OUT/$1.png" || true; }
result() { if [ "$2" = 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; FAILED=1; fi | tee -a "$OUT/results.txt"; [ "$2" = 0 ] || FAILED=1; }
wait_log() { for _ in $(seq "$2"); do tail -n +"${MARK:-1}" "$LOG" 2>/dev/null | grep -q "$1" && return 0; sleep 1; done; return 1; }
mark() { MARK=$(( $(wc -l < "$LOG") + 1 )); }
hotkey() { osascript -e 'tell application "System Events" to key code 2 using {control down, option down}'; }

echo "== virtual microphone"
brew install --quiet blackhole-2ch switchaudio-osx >/dev/null 2>&1
sudo killall coreaudiod; sleep 3
SwitchAudioSource -a
SwitchAudioSource -t output -s "BlackHole 2ch"; SwitchAudioSource -t input -s "BlackHole 2ch"
speak() { say -v Samantha -o /tmp/s.aiff "$1" && afplay /tmp/s.aiff; }

echo "== install and allow microphone and typing"
mkdir -p "$HOME/Applications"; ditto -x -k "$1" "$HOME/Applications"
allow() { sudo sqlite3 "$1" "INSERT OR REPLACE INTO access (service,client,client_type,auth_value,auth_reason,auth_version,indirect_object_identifier,flags) VALUES('$2','$ID',0,2,3,1,'UNUSED',0);"; }
allow "/Library/Application Support/com.apple.TCC/TCC.db" kTCCServiceAccessibility
allow "$HOME/Library/Application Support/com.apple.TCC/TCC.db" kTCCServiceMicrophone
sudo killall tccd; sleep 1

echo "== first start"
open "$APP"; sleep 8; shot 1-first-start
wait_log "ready in" 400; result "starts and downloads the model" $?
sleep 2; shot 2-ready
[ "$(grep -c starting "$LOG")" = 1 ]; result "only one copy runs" $?
[ -f "$HOME/Library/LaunchAgents/$ID.plist" ]; result "start at login is set" $?

echo "== hotkey, silence timer, paste"
: > /tmp/note.txt; open -a TextEdit /tmp/note.txt; sleep 4
mark; hotkey; sleep 1; speak "Hello everyone, this is a test of the dictation program."
wait_log "pasted into" 40; result "hotkey, stops by itself, pastes" $?
sleep 1; shot 3-dictated
osascript -e 'tell application "System Events" to keystroke "s" using command down'; sleep 1
echo "TextEdit got: $(cat /tmp/note.txt)"; grep -qi "test of the dictation program" /tmp/note.txt; result "the right text is in TextEdit" $?

echo "== hands-free"
osascript -e 'tell application id "'$ID'" to quit' 2>/dev/null; pkill -f "STT Dictation.app"; sleep 2
sed -i '' 's/^enabled = no/enabled = yes/' "$INI"
mark; open -g "$APP" --args --background; wait_log "listening for" 200; result "starts in the background with the wake phrase" $?
open -a TextEdit /tmp/note.txt; sleep 6
mark; speak "Hey guys, are you coming to the raid tonight?"; sleep 7
! tail -n +"$MARK" "$LOG" | grep -q recording; result "other talk is ignored" $?
mark; speak "Hey dude, come to the dungeon entrance and bring some potions."
wait_log "pasted into" 40; result "phrase and message in one go" $?
mark; speak "Hey dude"; sleep 1.5; speak "The quick brown fox jumps over the lazy dog."
wait_log "pasted into" 40; result "phrase, pause, then the message" $?
sleep 1; shot 4-hands-free
osascript -e 'tell application "System Events" to keystroke "s" using command down'; sleep 1; cat /tmp/note.txt; echo
grep -qi 'bring some potions' /tmp/note.txt && grep -qi 'lazy dog' /tmp/note.txt; result "both hands-free texts are in TextEdit" $?
! grep -qi 'hey dude' /tmp/note.txt; result "the phrase itself is not typed" $?
open "$APP"; sleep 3; shot 5-window-again
osascript -e 'tell application "System Events" to tell process "STT Dictation" to get name of every UI element of window 1' 2>&1 | head -c 600; echo
W=$(osascript -e 'tell application "System Events" to tell process "STT Dictation" to get position of window 1' | tr -d ' '); echo "window at $W"
click() { osascript -e "tell application \"System Events\" to click at {$((${W%,*}+$1)), $((${W#*,}+$2))}" >/dev/null 2>&1 || true; }
brew install --quiet cliclick >/dev/null 2>&1; click() { cliclick "c:$((${W%,*}+$1)),$((${W#*,}+$2))"; }
click 575 167; sleep 1; shot 6-press-a-key
osascript -e 'tell application "System Events" to key code 40 using {control down, option down}'; sleep 1; shot 7-hotkey-changed
grep '^hotkey' "$INI"; grep -q '^hotkey = ctrl+alt+k' "$INI"; result "hotkey changed in the window" $?
click 575 167; sleep 1; cliclick kd:ctrl,alt w:100 kp:f6 w:100 ku:ctrl,alt; sleep 1
grep '^hotkey' "$INI"; grep -q '^hotkey = ctrl+alt+f6' "$INI"; result "hotkey changed again, with a function key" $?
click 575 251; sleep 1; shot 8-languages
cliclick "c:$((${W%,*}+269)),$((${W#*,}+503))"; sleep 1
echo "== uninstall"
cp "$LOG" "$INI" "$OUT/"
click 71 569; sleep 2; shot 9-uninstall-question
osascript -e 'tell application "System Events" to key code 36'; sleep 8; shot 10-uninstalled
! ls -d "$APP" "$HOME/Library/LaunchAgents/$ID.plist" "$HOME/Library/Logs/STT Dictation" "$HOME/Library/Application Support/STT Dictation" 2>/dev/null; result "uninstall removes the app, settings, log and login item" $?
du -sh ~/.cache/huggingface; [ "$(du -sm ~/.cache/huggingface | cut -f1)" -lt 5 ]; result "uninstall removes the speech models" $?
! pgrep -f "STT Dictation.app"; result "nothing keeps running" $?
ps aux | grep "[S]TT Dictation.app" | tee "$OUT/ps.txt" | head -3
echo "== log"; cat "$OUT/stt.log"; echo "== results"; cat "$OUT/results.txt"
exit $FAILED
