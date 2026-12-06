#!/bin/bash
# Sets up Lazypad: a Python environment in .venv and ~/Applications/Lazypad.app
# (open it from Spotlight). Safe to run again after pulling changes.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP="${LAZYPAD_APP:-$HOME/Applications/Lazypad.app}"
HAD_APP=""
[ -d "$APP" ] && HAD_APP=1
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

# Build the app in a staging folder first. macOS ties the Accessibility
# permission to the app's exact signature, so the installed app is only
# replaced (and re-signed) when something in it really changed. Changes to the
# Python code or the web dashboard never need this: the app runs them from here.
build_app() {
  local app="$1"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  clang -O2 -Wall -o "$app/Contents/MacOS/Lazypad" scripts/launcher.c
  printf '%s\n' "$REPO" > "$app/Contents/Resources/repo-path"

  local version
  version="$(.venv/bin/python -c 'import lazypad; print(lazypad.__version__)')"
  cat > "$app/Contents/Info.plist" <<PLIST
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
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>CFBundleVersion</key><string>$version</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
PLIST

  local iconset="$WORK/AppIcon.iconset"
  rm -rf "$iconset"
  mkdir -p "$iconset"
  for s in 16 32 128 256 512; do
    sips -z $s $s assets/AppIcon-1024.png --out "$iconset/icon_${s}x${s}.png" >/dev/null
    sips -z $((s * 2)) $((s * 2)) assets/AppIcon-1024.png --out "$iconset/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$iconset" -o "$app/Contents/Resources/AppIcon.icns"
}

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
STAGE="$WORK/Lazypad.app"
build_app "$STAGE"
codesign --force --sign - "$STAGE" >/dev/null 2>&1  # ad-hoc signing is deterministic

if [ -d "$APP" ] && diff -rq "$STAGE" "$APP" >/dev/null 2>&1; then
  echo "→ $APP is already up to date (Accessibility permission kept)"
  REBUILT=0
else
  echo "→ Installing $APP"
  rm -rf "$APP"
  mkdir -p "$(dirname "$APP")"
  ditto "$STAGE" "$APP"
  touch "$APP"
  REBUILT=1
fi

echo
echo "✓ Lazypad is installed."
echo
echo "  Start it:  press ⌘Space, type Lazypad, press Return."
echo "  First time: macOS asks for Accessibility permission. Turn on Lazypad in"
echo "              System Settings → Privacy & Security → Accessibility."
if [ "$REBUILT" = 1 ] && [ -n "${HAD_APP:-}" ]; then
  echo
  echo "  ⚠ The app itself changed, so macOS sees it as a new app. In that"
  echo "    Accessibility list, remove Lazypad with –, then open Lazypad again and allow it."
fi
