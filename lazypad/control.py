"""Turns commands from the phone into real mouse, keyboard and media-key events.

Everything here goes through Quartz event posting, which macOS only allows once
the app has Accessibility permission. Without it, events are dropped silently.
"""

import time

import AppKit
import Quartz

# macOS virtual key codes (US layout positions; layout-independent for these).
KEYCODES = {
    "space": 49,
    "return": 36,
    "tab": 48,
    "escape": 53,
    "delete": 51,
    "left": 123,
    "right": 124,
    "down": 125,
    "up": 126,
    "f": 3,
    "k": 40,
    "m": 46,
}

# NX_KEYTYPE_* values from IOKit/hidsystem/ev_keymap.h
MEDIA_KEYS = {
    "play": 16,
    "next": 17,
    "prev": 18,
}

DOUBLE_CLICK_SECONDS = 0.4
DOUBLE_CLICK_DISTANCE = 6.0


def has_permission() -> bool:
    return bool(Quartz.CGPreflightPostEventAccess())


def request_permission() -> bool:
    """Shows the macOS permission prompt (once) if access is missing."""
    return bool(Quartz.CGRequestPostEventAccess())


def _post(event) -> None:
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def _cursor() -> tuple[float, float]:
    loc = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return loc.x, loc.y


def _display_rects():
    err, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
    if err or not count:
        return []
    return [Quartz.CGDisplayBounds(d) for d in ids[:count]]


def _inside(rect, x, y) -> bool:
    return (
        rect.origin.x <= x < rect.origin.x + rect.size.width
        and rect.origin.y <= y < rect.origin.y + rect.size.height
    )


def _clamp_to_screens(old_x, old_y, x, y):
    rects = _display_rects()
    if not rects or any(_inside(r, x, y) for r in rects):
        return x, y
    # Moved off every screen: keep it on the screen it was on.
    home = next((r for r in rects if _inside(r, old_x, old_y)), rects[0])
    x = min(max(x, home.origin.x), home.origin.x + home.size.width - 1)
    y = min(max(y, home.origin.y), home.origin.y + home.size.height - 1)
    return x, y


class Controller:
    def __init__(self) -> None:
        self.left_down = False
        self._last_click_time = 0.0
        self._last_click_pos = (0.0, 0.0)
        self._click_count = 0

    # ---- mouse -------------------------------------------------------------

    def move(self, dx: float, dy: float) -> None:
        old_x, old_y = _cursor()
        x, y = _clamp_to_screens(old_x, old_y, old_x + dx, old_y + dy)
        kind = Quartz.kCGEventLeftMouseDragged if self.left_down else Quartz.kCGEventMouseMoved
        button = Quartz.kCGMouseButtonLeft
        ev = Quartz.CGEventCreateMouseEvent(None, kind, (x, y), button)
        Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventDeltaX, int(round(x - old_x)))
        Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventDeltaY, int(round(y - old_y)))
        _post(ev)

    def _next_click_state(self, pos) -> int:
        now = time.monotonic()
        lx, ly = self._last_click_pos
        close = abs(pos[0] - lx) <= DOUBLE_CLICK_DISTANCE and abs(pos[1] - ly) <= DOUBLE_CLICK_DISTANCE
        if now - self._last_click_time <= DOUBLE_CLICK_SECONDS and close:
            self._click_count = min(self._click_count + 1, 3)
        else:
            self._click_count = 1
        self._last_click_time = now
        self._last_click_pos = pos
        return self._click_count

    def _button(self, button: str, down: bool, click_state: int = 1) -> None:
        pos = _cursor()
        if button == "right":
            kind = Quartz.kCGEventRightMouseDown if down else Quartz.kCGEventRightMouseUp
            cg_button = Quartz.kCGMouseButtonRight
        else:
            kind = Quartz.kCGEventLeftMouseDown if down else Quartz.kCGEventLeftMouseUp
            cg_button = Quartz.kCGMouseButtonLeft
        ev = Quartz.CGEventCreateMouseEvent(None, kind, pos, cg_button)
        Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, click_state)
        _post(ev)

    def click(self, button: str = "left") -> None:
        if self.left_down:
            self.mouse_up()
        state = self._next_click_state(_cursor()) if button == "left" else 1
        self._button(button, True, state)
        self._button(button, False, state)

    def mouse_down(self) -> None:
        if not self.left_down:
            self.left_down = True
            self._button("left", True, self._next_click_state(_cursor()))

    def mouse_up(self) -> None:
        if self.left_down:
            self.left_down = False
            self._button("left", False, self._click_count or 1)

    def scroll(self, dx: float, dy: float) -> None:
        ev = Quartz.CGEventCreateScrollWheelEvent(
            None, Quartz.kCGScrollEventUnitPixel, 2, int(round(dy)), int(round(dx))
        )
        _post(ev)

    # ---- keyboard ----------------------------------------------------------

    def key(self, name: str, modifiers: tuple[str, ...] = ()) -> None:
        code = KEYCODES.get(name)
        if code is None:
            return
        flags = 0
        for m in modifiers:
            flags |= {
                "cmd": Quartz.kCGEventFlagMaskCommand,
                "shift": Quartz.kCGEventFlagMaskShift,
                "alt": Quartz.kCGEventFlagMaskAlternate,
                "ctrl": Quartz.kCGEventFlagMaskControl,
            }.get(m, 0)
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(None, code, down)
            if flags:
                Quartz.CGEventSetFlags(ev, flags)
            _post(ev)

    def type_text(self, text: str) -> None:
        for ch in text:
            if ch == "\n":
                self.key("return")
                continue
            for down in (True, False):
                ev = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
                Quartz.CGEventKeyboardSetUnicodeString(ev, len(ch.encode("utf-16-le")) // 2, ch)
                _post(ev)

    # ---- media keys --------------------------------------------------------

    def media(self, name: str) -> None:
        key = MEDIA_KEYS.get(name)
        if key is None:
            return
        for down in (True, False):
            flags = 0xA00 if down else 0xB00
            ev = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                AppKit.NSEventTypeSystemDefined,
                (0, 0),
                flags,
                0,
                0,
                None,
                8,
                (key << 16) | ((0xA if down else 0xB) << 8),
                -1,
            )
            _post(ev.CGEvent())

    def release_all(self) -> None:
        self.mouse_up()
