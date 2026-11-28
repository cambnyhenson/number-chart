#!/bin/bash
# Build "Number Chart.app" and "Number Chart.dmg" on a Mac.
#
#   bash macos/build_dmg.sh
#
# Needs only an internet connection: it installs uv (a Python manager) if missing, puts a private,
# relocatable copy of Python inside the app, installs everything the app needs into it (including
# ffmpeg and Deno), signs it ad-hoc, and wraps it in a DMG. Output: dist/Number Chart.dmg
# The app is built for this Mac's chip (Apple Silicon or Intel).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
OUT="$ROOT/dist"
mkdir -p "$OUT"
LOG="$OUT/build.log"
exec > >(tee "$LOG") 2>&1
step() { echo; echo "==> $*"; }

PYVER=3.12
APPNAME="Number Chart"
APP="$OUT/$APPNAME.app"
RES="$APP/Contents/Resources"

step "Checking for uv"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
uv --version

step "Getting a standalone Python $PYVER"
export UV_PYTHON_PREFERENCE=only-managed
uv python install "$PYVER"
PYBIN="$(uv python find "$PYVER")"
PYHOME="$(cd "$(dirname "$PYBIN")/.." && pwd -P)"   # -P: the real folder, not uv's shortcut to it
# A Python that something pip-installed into (e.g. an older version of this script) gets a clean reinstall.
if [ ! -f "$(ls -d "$PYHOME"/lib/python3*/ | head -1)EXTERNALLY-MANAGED" ]; then
  echo "Resetting uv's Python $PYVER to a clean copy"
  uv python install --reinstall "$PYVER"
  PYBIN="$(uv python find "$PYVER")"
  PYHOME="$(cd "$(dirname "$PYBIN")/.." && pwd -P)"
fi
echo "Python home: $PYHOME"

step "Assembling $APPNAME.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$RES/app"
ditto "$PYHOME" "$RES/python"            # real files, so the app carries its own Python
[ -L "$RES/python" ] && { echo "Python copy is a link, not files: stopping"; exit 1; }
rm -f "$RES"/python/lib/python3*/EXTERNALLY-MANAGED
PY="$RES/python/bin/python3"
"$PY" -m ensurepip --upgrade >/dev/null 2>&1 || true

cp -R "$ROOT/numberchart" "$ROOT/static" "$ROOT/app.py" "$RES/app/"
cp "$ROOT/macos/launcher.py" "$ROOT/macos/menubar.png" "$RES/app/"
cp "$ROOT/VERSION" "$RES/app/VERSION" 2>/dev/null || echo "dev" > "$RES/app/VERSION"
mkdir -p "$RES/app/macos" && cp "$ROOT/macos/SHELL_VERSION" "$RES/app/macos/SHELL_VERSION"
echo "Version: $(cat "$RES/app/VERSION")"
find "$RES/app" -name "__pycache__" -prune -exec rm -rf {} +

step "Installing libraries into the app (a few minutes the first time)"
"$PY" -m pip install --no-warn-script-location --disable-pip-version-check -q --upgrade pip
"$PY" -m pip install --no-warn-script-location --disable-pip-version-check -q -r "$ROOT/requirements.txt" rumps
step "Installing the AI models' code (PyTorch etc.; the model weights download on first launch)"
"$PY" -m pip install --no-warn-script-location --disable-pip-version-check -q -r "$ROOT/requirements-ai.txt"

step "Launcher and Info.plist"
cat > "$APP/Contents/MacOS/NumberChart" <<'SH'
#!/bin/bash
DIR="$(cd "$(dirname "$0")/.." && pwd)"
exec "$DIR/Resources/python/bin/python3" "$DIR/Resources/app/launcher.py"
SH
chmod +x "$APP/Contents/MacOS/NumberChart"

VERSION="$(git -C "$ROOT" rev-list --count HEAD 2>/dev/null || echo 1)"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>$APPNAME</string>
  <key>CFBundleDisplayName</key><string>$APPNAME</string>
  <key>CFBundleIdentifier</key><string>com.ozarkmountainai.numberchart</string>
  <key>CFBundleExecutable</key><string>NumberChart</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0.$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSLocalNetworkUsageDescription</key><string>Number Chart serves your charts to your iPad on the same Wi-Fi.</string>
</dict></plist>
PLIST

step "App icon"
ICONSET="$OUT/AppIcon.iconset"
rm -rf "$ICONSET"; mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s "$ROOT/macos/AppIcon-1024.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d "$ROOT/macos/AppIcon-1024.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$RES/AppIcon.icns"
rm -rf "$ICONSET"

step "Smoke test: the bundled Python can load everything"
"$PY" - <<'PYTEST'
import librosa, soundfile, fastapi, uvicorn, yt_dlp, rumps, segno, imageio_ffmpeg
import torch, torchaudio, beat_this.inference, demucs.api
import numberchart.pro, numberchart.learn, numberchart.vendor.btc.btc_model
print("torch", torch.__version__, "| Apple GPU (MPS):", torch.backends.mps.is_available())
from deno import find_deno_bin
import subprocess
print("librosa", librosa.__version__, "| yt-dlp", yt_dlp.version.__version__)
print("ffmpeg ->", imageio_ffmpeg.get_ffmpeg_exe())
print("deno   ->", subprocess.run([find_deno_bin(), "--version"], capture_output=True, text=True).stdout.split("\n")[0])
import sys
assert ".app/Contents/Resources/python" in sys.prefix, f"Python is outside the app: {sys.prefix}"
assert ".app/" in imageio_ffmpeg.get_ffmpeg_exe() and ".app/" in find_deno_bin(), "ffmpeg/deno outside the app"
print("everything is inside the app: OK")
PYTEST

step "Signing (ad-hoc, for this Mac)"
codesign --force --deep --sign - "$APP" 2>&1 | tail -3 || echo "(signing warnings above are usually harmless)"

step "Making the DMG"
STAGE="$OUT/dmg-stage"
rm -rf "$STAGE"; mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
rm -f "$OUT/$APPNAME.dmg"
hdiutil create -volname "$APPNAME" -srcfolder "$STAGE" -ov -format UDZO "$OUT/$APPNAME.dmg" >/dev/null
rm -rf "$STAGE"

step "Done"
du -sh "$APP" "$OUT/$APPNAME.dmg"
echo "DMG: $OUT/$APPNAME.dmg"
echo "BUILD_OK"
