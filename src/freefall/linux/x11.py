"""X11: display geometry, cursor, XTEST input and an XInput2 raw-event monitor.

Injected input goes through XTEST, so it arrives from the server's
"XTEST" slave devices. The monitor ignores those (the Linux equivalent of
OUR_TAG) and treats every other device (a real keyboard, or a person typing
through the VNC viewer of an agent bench) as the user.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time

from ..act.events import OSEvent
from ..types import DisplayGeometry

_local = threading.local()


def _display():
    from Xlib import display

    d = getattr(_local, "d", None)
    if d is None:
        d = display.Display()
        _local.d = d
    return d


def list_displays() -> list[DisplayGeometry]:
    d = _display()
    s = d.screen()
    return [DisplayGeometry(0, 0.0, 0.0, float(s.width_in_pixels), float(s.height_in_pixels), 1.0, True)]


def cursor_position() -> tuple[float, float]:
    d = _display()
    p = d.screen().root.query_pointer()
    return float(p.root_x), float(p.root_y)


# Canonical (macOS-named) keys from act/keys.py -> X keysym names.
KEYSYMS: dict[str, str] = {
    "=": "equal", "+": "plus", "-": "minus", "]": "bracketright", "[": "bracketleft", "'": "apostrophe",
    ";": "semicolon", "\\": "backslash", ",": "comma", "/": "slash", ".": "period", "`": "grave",
    "return": "Return", "tab": "Tab", "space": "space", "delete": "BackSpace", "escape": "Escape",
    "forwarddelete": "Delete", "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
    "left": "Left", "right": "Right", "up": "Up", "down": "Down", "help": "Help", "capslock": "Caps_Lock",
    "volumeup": "XF86AudioRaiseVolume", "volumedown": "XF86AudioLowerVolume", "mute": "XF86AudioMute",
    # cmd is Super on Linux; option is Alt.
    "cmd": "Super_L", "shift": "Shift_L", "option": "Alt_L", "control": "Control_L",
    "rightcmd": "Super_R", "rightshift": "Shift_R", "rightoption": "Alt_R", "rightcontrol": "Control_R",
}
for _i in range(1, 13):
    KEYSYMS[f"f{_i}"] = f"F{_i}"

BUTTONS = {"left": 1, "middle": 2, "right": 3}


def keysym_name(key: str) -> str | None:
    if key in KEYSYMS:
        return KEYSYMS[key]
    if len(key) == 1 and key.isalnum():
        return key
    return None


class XTestBackend:
    """Live input on the X display in $DISPLAY (an agent bench by default)."""

    name = "xtest"

    def __init__(self) -> None:
        from Xlib import X, XK
        from Xlib.ext import xtest

        self.X, self.XK, self.xtest = X, XK, xtest
        self.d = _display()
        if not self.d.has_extension("XTEST"):
            raise RuntimeError("the X server has no XTEST extension")
        self.down_codes: dict[str, tuple[int, bool]] = {}

    def _keycode(self, key: str) -> tuple[int, bool]:
        """(keycode, needs shift) for a canonical key name."""
        name = keysym_name(key)
        if name is None:
            raise ValueError(f"unavailable key on X11: {key!r}")
        sym = self.XK.string_to_keysym(name)
        if not sym:
            raise ValueError(f"unknown keysym {name!r}")
        pairs = list(self.d.keysym_to_keycodes(sym))
        if not pairs:
            raise ValueError(f"no key produces {name!r} on this keyboard map")
        code, index = min(pairs, key=lambda p: p[1])
        return code, index == 1

    def _move(self, x: float, y: float) -> None:
        self.xtest.fake_input(self.d, self.X.MotionNotify, x=int(round(x)), y=int(round(y)))

    def _button(self, button: int, down: bool) -> None:
        self.xtest.fake_input(self.d, self.X.ButtonPress if down else self.X.ButtonRelease, button)

    def post(self, e: OSEvent) -> None:
        X = self.X
        if e.kind == "sleep":
            time.sleep(e.ms / 1000.0)
            return
        if e.kind in {"mouse_move", "mouse_drag", "mouse_down", "mouse_up", "scroll"}:
            if e.x is not None and e.y is not None:
                self._move(e.x, e.y)
            if e.kind in {"mouse_down", "mouse_up"}:
                if e.button not in BUTTONS:
                    raise ValueError(f"unknown mouse button {e.button!r}")
                self._button(BUTTONS[e.button], e.kind == "mouse_down")
            elif e.kind == "scroll":
                # OSEvent deltas are CGEvent line units: dy < 0 = down; dx > 0 = left.
                for _ in range(abs(e.dy)):
                    b = 5 if e.dy < 0 else 4
                    self._button(b, True)
                    self._button(b, False)
                for _ in range(abs(e.dx)):
                    b = 6 if e.dx > 0 else 7
                    self._button(b, True)
                    self._button(b, False)
            self.d.sync()
            return
        if e.kind in {"key_down", "key_up"}:
            down = e.kind == "key_down"
            code, shift = self.down_codes.get(e.key) or self._keycode(e.key or "")
            shift_code = self._keycode("shift")[0] if shift else None
            if down and shift_code:
                self.xtest.fake_input(self.d, X.KeyPress, shift_code)
            self.xtest.fake_input(self.d, X.KeyPress if down else X.KeyRelease, code)
            if down and shift_code:
                self.xtest.fake_input(self.d, X.KeyRelease, shift_code)
            if down:
                self.down_codes[e.key] = (code, shift)
            else:
                self.down_codes.pop(e.key, None)
            self.d.sync()
            return
        if e.kind == "unicode":
            # xdotool types any Unicode through XTEST (remaps a spare keycode).
            subprocess.run(["xdotool", "type", "--delay", "8", "--", e.text or ""], check=True,
                           env=os.environ.copy(), timeout=30)
            return
        raise ValueError(f"unknown event kind {e.kind}")


# ------------------------------------------------------------------ monitor
def run_monitor(monitor) -> None:
    """XInput2 raw events on the root window; blocks until monitor.stop()."""
    from Xlib import X, XK, display
    from Xlib.ext import ge, xinput
    from Xlib.protocol import rq

    from ..act.interrupt import ESC_KEYCODE

    try:
        d = display.Display()
        if not d.has_extension("XInputExtension"):
            raise RuntimeError("X server has no XInput2")
        opcode = d.query_extension("XInputExtension").major_opcode
        raw = rq.Struct(
            rq.Card16("deviceid"), rq.Card32("time"), rq.Card32("detail"), rq.Card16("sourceid"),
            rq.Card16("valuators_len"), rq.Card32("flags"), rq.Pad(4),
        )
        for ev in (xinput.RawKeyPress, xinput.RawButtonPress, xinput.RawMotion):
            d.ge_add_event_data(opcode, ev, raw)
        xtest_ids = {
            dev.deviceid for dev in d.xinput_query_device(xinput.AllDevices).devices
            if "xtest" in (dev.name.decode() if isinstance(dev.name, bytes) else str(dev.name)).lower()
        }
        esc = d.keysym_to_keycode(XK.string_to_keysym("Escape"))
        d.screen().root.xinput_select_events(
            [(xinput.AllMasterDevices, xinput.RawKeyPressMask | xinput.RawButtonPressMask | xinput.RawMotionMask)]
        )
        d.flush()
    except Exception as exc:
        monitor.error = f"X11 input monitor failed: {exc}"
        monitor._ready.set()
        return
    monitor._x11 = d
    monitor._x11_stop = False
    monitor._ready.set()
    kinds = {xinput.RawKeyPress: "key_down", xinput.RawButtonPress: "mouse_down", xinput.RawMotion: "mouse_move"}
    last_move = 0.0
    while not monitor._x11_stop:
        try:
            if not d.pending_events():
                time.sleep(0.01)
                continue
            ev = d.next_event()
        except Exception:
            break
        if ev.type != ge.GenericEventCode or getattr(ev, "extension", None) != opcode:
            continue
        kind = kinds.get(ev.evtype)
        data = ev.data
        if kind is None or not hasattr(data, "sourceid"):
            continue
        tagged = data.sourceid in xtest_ids
        if kind == "mouse_move":
            now = time.monotonic()
            if now - last_move < 0.05:  # motion floods; 20 Hz is plenty to notice a hand
                continue
            last_move = now
        # Only Esc may carry ESC_KEYCODE (53 is also X's own code for 'x').
        keycode = (ESC_KEYCODE if data.detail == esc else 0x10000 + int(data.detail)) if kind == "key_down" else None
        try:
            monitor.handle(kind, keycode, tagged)
        except Exception:
            pass
    try:
        d.close()
    except Exception:
        pass


def stop_monitor(monitor) -> None:
    monitor._x11_stop = True
