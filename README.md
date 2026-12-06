# Lazypad

Control your Mac from your phone while lying in bed.

Lazypad is a small server that runs on the Mac only while you need it, plus a clean dashboard you open on your phone and add to the home screen. It works on iPhone and Android, with nothing to install on the phone. The phone and the Mac must be on the same Wi‑Fi.

## What you can do from the phone

- **Trackpad:** drag to move the cursor, tap to click, two-finger tap to right-click, two fingers to scroll, hold and then drag to select or move things
- **Volume:** slider and mute
- **Playback:** play/pause, next, previous (media keys, so they work in YouTube, Spotify, Music, VLC…)
- **Quick keys:** ← / → (hold to repeat), Space, F (fullscreen), Esc
- **Typing:** a text field that types on the Mac, with Esc, Tab, arrow keys, Delete and Return

## Install (once)

```bash
./scripts/install.sh
```

This creates a Python environment in `.venv` and the app `~/Applications/Lazypad.app`. Requires Python 3.10+ (`brew install python@3.13`) and the Xcode command line tools.

## Use

1. On the Mac: press ⌘Space, type **Lazypad**, press Return. A page opens with a QR code and your PIN.
2. The first time, macOS asks for **Accessibility** permission. Turn on Lazypad in System Settings → Privacy & Security → Accessibility. Without it the cursor and keys can't be controlled.
3. On the phone: scan the QR code with the camera. It opens the dashboard and signs in automatically.
4. Add it to the home screen (iPhone: Share → Add to Home Screen; Android: ⋮ → Add to Home screen). If the home-screen app asks for the PIN, it's on the Mac's page.

Lazypad stops when you tap the power button on the phone, press **Stop** on the Mac page, or after **2 hours without use**. Opening Lazypad again while it's running just reopens the QR page.

### Which QR code?

- **Mac name** (default): uses your Mac's local name, like `My-MacBook.local`. Keeps working when the Mac's IP changes and on other Wi‑Fi networks. Best for iPhone.
- **IP address**: for phones that can't open the `.local` name (some Android phones). Stops working if the Mac's IP changes. Rescan the QR code when that happens.

Networks that block devices from talking to each other (hotels, offices, many guest Wi‑Fi networks) won't work.

## Security

- Only devices on your local network can connect. The QR/PIN page is only reachable from the Mac itself.
- Every phone needs the 6-digit PIN, kept in `~/.lazypad/config.json`. Delete that file to get a new PIN.
- Five wrong PINs lock that device out for a minute.

## Settings

`~/.lazypad/config.json` can override:

| Key | Default | |
|---|---|---|
| `port` | `38450` | Change only if another app uses it. Home-screen icons include the port. |
| `idle_stop_minutes` | `120` | Auto-stop after this long without use. |

Cursor speed, scroll speed and scrolling direction are set on the phone (⚙︎ button).

Logs: `~/.lazypad/lazypad.log`

## Development

```bash
.venv/bin/python -m lazypad            # run from Terminal (Terminal then needs the Accessibility permission)
.venv/bin/python scripts/make_icons.py # redraw the icons
```

- `lazypad/server.py`: web server, PIN check, auto-stop
- `lazypad/control.py`: mouse, keyboard and media keys (Quartz events)
- `lazypad/volume.py`: system volume via `osascript`
- `web/`: phone dashboard (`index.html`, `app.js`, `app.css`) and the Mac QR page (`connect.html`)
- `scripts/install.sh`, `scripts/launcher.c`: builds `Lazypad.app`

Code changes take effect the next time Lazypad starts; there's no need to rerun the installer.

macOS ties the Accessibility permission to the app's exact signature. Rerunning the installer is safe: it only replaces `Lazypad.app` when the app itself changed (the launcher, the icon or the version). When that happens, the installer says so, and you need to remove Lazypad from the Accessibility list with **–** and allow it again.
