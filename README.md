<p align="center">
  <img src="assets/AppIcon-1024.png" width="128" alt="Lazypad icon">
</p>

<h1 align="center">Lazypad</h1>

<p align="center">Control your Mac from your phone while lying in bed.</p>

A small server on the Mac, which runs only when you start it, and a web dashboard on your phone. Works on iPhone and Android, with nothing to install on the phone. Both devices need to be on the same Wi‑Fi.

**From the phone:** trackpad (tap, right-click, scroll, drag), volume and mute, play/pause, next and previous, arrow keys, Space, fullscreen, Esc, and typing.

## Install

```bash
./scripts/install.sh
```

Needs Python 3.10+ and the Xcode command line tools. Creates `~/Applications/Lazypad.app`.

## Use

1. Open **Lazypad** from Spotlight or the Dock. A page with a QR code and a PIN opens.
2. The first time, allow Lazypad in **System Settings → Privacy & Security → Accessibility**.
3. Scan the QR code with your phone, then add the page to your home screen.

Lazypad stops from the phone, from the Mac page, or after 2 hours without use.

If the phone can't open the **Mac name** QR code, as happens on some Android phones, use the **IP address** one.

## Good to know

- Only devices on your local network can connect, and each one needs the PIN. The PIN is kept in `~/.lazypad/config.json`; delete that file to get a new one.
- If the installer says the app changed, remove Lazypad from the Accessibility list with **–** and allow it again.
- Logs: `~/.lazypad/lazypad.log`
