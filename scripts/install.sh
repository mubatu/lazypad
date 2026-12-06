#!/bin/bash
# Sets up Lazypad: a Python environment in .venv and ~/Applications/Lazypad.app
# (open it from Spotlight). Safe to run again after pulling changes.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP="$HOME/Applications/Lazypad.app"
cd "$REPO"

# Pick a Python that has ready-made packages (newest versions sometimes don't yet).
PY=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
      PY="$(command -v "$candidate")"
      break
    fi
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3.10 or newer is needed. Install it with: brew install python@3.13" >&2
  exit 1
fi

echo "→ Python environment ($("$PY" --version))"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt

echo "→ Building $APP"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
clang -O2 -Wall -o "$APP/Contents/MacOS/Lazypad" scripts/launcher.c
printf '%s\n' "$REPO" > "$APP/Contents/Resources/repo-path"

VERSION="$(.venv/bin/python -c 'import lazypad; print(lazypad.__version__)')"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Lazypad</string>
  <key>CFBundleDisplayName</key><string>Lazypad</string>
  <key>CFBundleIdentifier</key><string>io.github.lazypad</string>
  <key>CFBundleExecutable</key><string>Lazypad</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
PLIST

ICONSET="$(mktemp -d)/AppIcon.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s assets/AppIcon-1024.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) assets/AppIcon-1024.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"
rm -rf "$(dirname "$ICONSET")"

codesign --force --sign - "$APP" >/dev/null 2>&1
touch "$APP"

echo
echo "✓ Lazypad is installed."
echo
echo "  Start it:  press ⌘Space, type Lazypad, press Return."
echo "  First time: macOS asks for Accessibility permission. Turn on Lazypad in"
echo "              System Settings → Privacy & Security → Accessibility."
echo "  Note: after running this script again, you may need to turn Lazypad off"
echo "        and on again in that list."
