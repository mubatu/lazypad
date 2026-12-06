"""Builds every Lazypad icon from assets/icon-source.png (square, full-bleed artwork).

Run: .venv/bin/python scripts/make_icons.py

Outputs:
  web/icons/icon-512.png, icon-192.png, apple-touch-icon.png  (full-bleed square; the phone rounds the corners)
  web/icons/favicon-32.png, favicon-64.png                    (rounded, for browser tabs)
  assets/AppIcon-1024.png                                     (macOS-style rounded icon with margins and shadow)
"""

from pathlib import Path

import AppKit
from Foundation import NSMakeRect

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "assets/icon-source.png"


def new_canvas(size: int):
    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, size, size, 8, 4, True, False, AppKit.NSDeviceRGBColorSpace, 0, 0
    )
    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    ctx.setImageInterpolation_(AppKit.NSImageInterpolationHigh)
    return rep


def draw_source(img, rect) -> None:
    img.drawInRect_fromRect_operation_fraction_(rect, AppKit.NSZeroRect, AppKit.NSCompositingOperationSourceOver, 1.0)


def phone_icon(img, size: int):
    rep = new_canvas(size)
    draw_source(img, NSMakeRect(0, 0, size, size))
    AppKit.NSGraphicsContext.restoreGraphicsState()
    return rep


def favicon(img, size: int):
    """Rounded, edge to edge, transparent corners: looks right in a browser tab."""
    rep = new_canvas(size)
    rect = NSMakeRect(0, 0, size, size)
    AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, size * 0.22, size * 0.22).addClip()
    draw_source(img, rect)
    AppKit.NSGraphicsContext.restoreGraphicsState()
    return rep


def mac_icon(img, size: int = 1024):
    rep = new_canvas(size)
    s = size / 1024.0
    # Apple's macOS icon grid: an 824px rounded body on a 1024 canvas.
    inset = 100 * s
    body = NSMakeRect(inset, inset, size - 2 * inset, size - 2 * inset)
    shape = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(body, 185 * s, 185 * s)

    AppKit.NSGraphicsContext.saveGraphicsState()
    shadow = AppKit.NSShadow.alloc().init()
    shadow.setShadowColor_(AppKit.NSColor.colorWithWhite_alpha_(0, 0.35))
    shadow.setShadowBlurRadius_(24 * s)
    shadow.setShadowOffset_((0, -10 * s))
    shadow.set()
    AppKit.NSColor.blackColor().setFill()
    shape.fill()
    AppKit.NSGraphicsContext.restoreGraphicsState()

    AppKit.NSGraphicsContext.saveGraphicsState()
    shape.addClip()
    draw_source(img, body)
    AppKit.NSGraphicsContext.restoreGraphicsState()

    AppKit.NSGraphicsContext.restoreGraphicsState()
    return rep


def save(rep, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {})
    data.writeToFile_atomically_(str(path), True)
    print("wrote", path.relative_to(ROOT))


if __name__ == "__main__":
    img = AppKit.NSImage.alloc().initWithContentsOfFile_(str(SOURCE))
    if img is None:
        raise SystemExit(f"missing {SOURCE}")
    save(phone_icon(img, 512), ROOT / "web/icons/icon-512.png")
    save(phone_icon(img, 192), ROOT / "web/icons/icon-192.png")
    save(phone_icon(img, 180), ROOT / "web/icons/apple-touch-icon.png")
    save(favicon(img, 32), ROOT / "web/icons/favicon-32.png")
    save(favicon(img, 64), ROOT / "web/icons/favicon-64.png")
    save(mac_icon(img), ROOT / "assets/AppIcon-1024.png")
