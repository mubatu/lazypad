"""Draws the Lazypad icons with AppKit. Run: .venv/bin/python scripts/make_icons.py

Outputs:
  web/icons/icon-512.png, icon-192.png, apple-touch-icon.png  (full-bleed square; the phone rounds the corners)
  assets/AppIcon-1024.png                                     (rounded macOS-style icon with margins)
"""

from pathlib import Path

import AppKit
from Foundation import NSMakeRect, NSMakePoint

ROOT = Path(__file__).resolve().parent.parent

BG_TOP = (0.13, 0.13, 0.15)
BG_BOTTOM = (0.07, 0.07, 0.08)
PAD = (0.22, 0.22, 0.25)
AMBER = (0.949, 0.698, 0.298)


def color(rgb, a=1.0):
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, a)


def draw(size: int, mac: bool) -> AppKit.NSBitmapImageRep:
    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, size, size, 8, 4, True, False, AppKit.NSDeviceRGBColorSpace, 0, 0
    )
    ctx = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(ctx)
    ctx.setImageInterpolation_(AppKit.NSImageInterpolationHigh)

    s = size / 1024.0
    if mac:
        # Apple's macOS icon grid: 824px body on a 1024 canvas.
        inset = 100 * s
        body = NSMakeRect(inset, inset, size - 2 * inset, size - 2 * inset)
        shape = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(body, 185 * s, 185 * s)
        AppKit.NSGraphicsContext.saveGraphicsState()
        shadow = AppKit.NSShadow.alloc().init()
        shadow.setShadowColor_(AppKit.NSColor.colorWithWhite_alpha_(0, 0.35))
        shadow.setShadowBlurRadius_(24 * s)
        shadow.setShadowOffset_((0, -10 * s))
        shadow.set()
        color(BG_BOTTOM).setFill()
        shape.fill()
        AppKit.NSGraphicsContext.restoreGraphicsState()
        unit = body.size.width / 1024.0
        ox, oy = body.origin.x, body.origin.y
    else:
        shape = AppKit.NSBezierPath.bezierPathWithRect_(NSMakeRect(0, 0, size, size))
        unit = s
        ox = oy = 0

    gradient = AppKit.NSGradient.alloc().initWithStartingColor_endingColor_(color(BG_TOP), color(BG_BOTTOM))
    gradient.drawInBezierPath_angle_(shape, -90)

    def R(x, y, w, h):
        return NSMakeRect(ox + x * unit, oy + y * unit, w * unit, h * unit)

    # The "pad": a soft rounded rectangle outline.
    pad = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(R(212, 262, 600, 500), 96 * unit, 96 * unit)
    pad.setLineWidth_(30 * unit)
    color(PAD).setStroke()
    pad.stroke()

    # A crescent moon resting on the pad: lazy, bedtime.
    moon = AppKit.NSBezierPath.bezierPathWithOvalInRect_(R(300, 352, 300, 300))
    outside_bite = AppKit.NSBezierPath.bezierPathWithRect_(NSMakeRect(0, 0, size, size))
    outside_bite.appendBezierPath_(AppKit.NSBezierPath.bezierPathWithOvalInRect_(R(392, 420, 270, 270)))
    outside_bite.setWindingRule_(AppKit.NSWindingRuleEvenOdd)
    AppKit.NSGraphicsContext.saveGraphicsState()
    outside_bite.addClip()
    color(AMBER).setFill()
    moon.fill()
    AppKit.NSGraphicsContext.restoreGraphicsState()

    # Two small "z"s.
    def z(x, y, w, lw):
        p = AppKit.NSBezierPath.bezierPath()
        p.moveToPoint_(NSMakePoint(ox + x * unit, oy + (y + w) * unit))
        p.lineToPoint_(NSMakePoint(ox + (x + w) * unit, oy + (y + w) * unit))
        p.lineToPoint_(NSMakePoint(ox + x * unit, oy + y * unit))
        p.lineToPoint_(NSMakePoint(ox + (x + w) * unit, oy + y * unit))
        p.setLineWidth_(lw * unit)
        p.setLineCapStyle_(AppKit.NSLineCapStyleRound)
        p.setLineJoinStyle_(AppKit.NSLineJoinStyleRound)
        color(AMBER, 0.9).setStroke()
        p.stroke()

    z(630, 560, 64, 20)
    z(712, 642, 44, 16)

    AppKit.NSGraphicsContext.restoreGraphicsState()
    return rep


def save(rep, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {})
    data.writeToFile_atomically_(str(path), True)
    print("wrote", path.relative_to(ROOT))


if __name__ == "__main__":
    save(draw(512, mac=False), ROOT / "web/icons/icon-512.png")
    save(draw(192, mac=False), ROOT / "web/icons/icon-192.png")
    save(draw(180, mac=False), ROOT / "web/icons/apple-touch-icon.png")
    save(draw(1024, mac=True), ROOT / "assets/AppIcon-1024.png")
