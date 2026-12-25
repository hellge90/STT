#!/bin/bash
# Builds "STT Dictation.app" on an Apple Silicon Mac: ./build.sh  (needs Python 3.12 with Tk, from python.org or Homebrew)
# GitHub runs this for the published download; see .github/workflows/mac.yml
set -euo pipefail
cd "$(dirname "$0")"
VERSION="${VERSION:-1.2}"
PY="${PYTHON:-python3.12}"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q faster-whisper sounddevice numpy pyinstaller

# the icon, from the same picture as on the other systems
rm -rf build dist stt.iconset; mkdir stt.iconset
for s in 16 32 128 256; do
  sips -z $s $s ../docs/icon.png --out stt.iconset/icon_${s}x$s.png >/dev/null
  sips -z $((s*2)) $((s*2)) ../docs/icon.png --out stt.iconset/icon_${s}x$s@2x.png >/dev/null
done
iconutil -c icns stt.iconset -o stt.icns; rm -r stt.iconset

.venv/bin/pyinstaller --noconfirm --clean --log-level WARN --windowed --name "STT Dictation" --icon stt.icns \
  --osx-bundle-identifier io.github.hellge90.STTDictation \
  --collect-all faster_whisper --collect-all ctranslate2 --collect-all onnxruntime --collect-all sounddevice \
  --collect-submodules huggingface_hub --collect-all hf_xet stt_mac.py

APP="dist/STT Dictation.app"
P="$APP/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string "$VERSION" "$P"
plutil -replace NSMicrophoneUsageDescription -string "STT Dictation turns what you say into text. The sound never leaves this Mac." "$P"
plutil -replace LSMinimumSystemVersion -string "14.0" "$P"
# signed without an Apple developer account ("ad hoc"): the app runs, but macOS asks the first time
codesign --force --deep --sign - "$APP"
codesign --verify --deep "$APP"
ditto -c -k --keepParent "$APP" "dist/STT-Dictation-Mac.zip"
du -sh "$APP" dist/STT-Dictation-Mac.zip
