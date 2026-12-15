"""Wayland (Hyprland) backends: experimental, for running on a real Omarchy session.

Capture: grim. Geometry/cursor: hyprctl. Input: ydotool (needs ydotoold and
/dev/uinput) with wtype for Unicode text. Esc x2 monitor: evdev on
/dev/input/event* (needs read access, e.g. the `input` group); without it the
monitor reports an error and --live refuses to start, as on macOS.

Not used by the agent benches (those are X11). The Lucas decides later whether
Freefall may touch his own session; until then freefall-bancada never sets
FREEFALL_LINUX_SESSION=wayland.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import time

from PIL import Image

from ..act.events import OSEvent
from ..capture.gate import downscale
from ..types import DisplayGeometry


def _hyprctl(*args: str):
    out = subprocess.run(["hyprctl", "-j", *args], capture_output=True, text=True, timeout=5, check=True).stdout
    return json.loads(out)


def list_displays() -> list[DisplayGeometry]:
    out = []
    for i, m in enumerate(_hyprctl("monitors")):
        scale = float(m.get("scale") or 1.0)
        out.append(DisplayGeometry(int(m.get("id", i)), float(m["x"]), float(m["y"]),
                                   m["width"] / scale, m["height"] / scale, scale, bool(m.get("focused"))))
    out.sort(key=lambda d: (not d.is_main, d.x, d.y))
    return out


def cursor_position() -> tuple[float, float]:
    p = _hyprctl("cursorpos")
    return float(p["x"]), float(p["y"])


class GrimBackend:
    name = "grim"

    def grab(self, display: DisplayGeometry, max_edge: int) -> Image.Image:
        geo = f"{int(display.x)},{int(display.y)} {int(display.width_pt)}x{int(display.height_pt)}"
        png = subprocess.run(["grim", "-g", geo, "-t", "ppm", "-"], capture_output=True, check=True, timeout=10).stdout
        img = Image.open(io.BytesIO(png)).convert("RGB")
        return downscale(img, max_edge)


# Canonical keys -> Linux input-event codes (KEY_*), for ydotool key.
EVDEV: dict[str, int] = {
    "escape": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "-": 12, "=": 13, "delete": 14, "tab": 15, "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21,
    "u": 22, "i": 23, "o": 24, "p": 25, "[": 26, "]": 27, "return": 28, "control": 29, "a": 30, "s": 31,
    "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38, ";": 39, "'": 40, "`": 41, "shift": 42,
    "\\": 43, "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50, ",": 51, ".": 52, "/": 53,
    "rightshift": 54, "option": 56, "space": 57, "capslock": 58, "f1": 59, "f2": 60, "f3": 61, "f4": 62,
    "f5": 63, "f6": 64, "f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
    "rightcontrol": 97, "rightoption": 100, "home": 102, "up": 103, "pageup": 104, "left": 105,
    "right": 106, "end": 107, "down": 108, "pagedown": 109, "forwarddelete": 111, "mute": 113,
    "volumedown": 114, "volumeup": 115, "cmd": 125, "rightcmd": 126, "help": 138, "+": 13,
}
BTN = {"left": 0x00, "right": 0x01, "middle": 0x02}


class YdotoolBackend:
    name = "ydotool"

    def __init__(self) -> None:
        self._run(["ydotool", "debug"], check=False)

    @staticmethod
    def _run(argv: list[str], check: bool = True) -> None:
        subprocess.run(argv, check=check, capture_output=True, timeout=30)

    def post(self, e: OSEvent) -> None:
        if e.kind == "sleep":
            time.sleep(e.ms / 1000.0)
            return
        if e.kind in {"mouse_move", "mouse_drag", "mouse_down", "mouse_up", "scroll"}:
            if e.x is not None and e.y is not None:
                self._run(["ydotool", "mousemove", "--absolute", "-x", str(int(e.x)), "-y", str(int(e.y))])
            if e.kind in {"mouse_down", "mouse_up"}:
                code = BTN[e.button] | (0x40 if e.kind == "mouse_down" else 0x80)
                self._run(["ydotool", "click", hex(code)])
            elif e.kind == "scroll":
                self._run(["ydotool", "mousemove", "--wheel", "-x", str(-e.dx), "-y", str(e.dy)])
            return
        if e.kind in {"key_down", "key_up"}:
            code = EVDEV.get(e.key or "")
            if code is None:
                raise ValueError(f"unavailable key on Wayland: {e.key!r}")
            self._run(["ydotool", "key", f"{code}:{1 if e.kind == 'key_down' else 0}"])
            return
        if e.kind == "unicode":
            self._run(["wtype", "--", e.text or ""])
            return
        raise ValueError(f"unknown event kind {e.kind}")


def run_monitor(monitor) -> None:
    """evdev listen-only monitor (never grabs). Virtual devices (ydotoold) are agent input."""
    try:
        import evdev  # type: ignore
        from evdev import ecodes
    except Exception as exc:
        monitor.error = f"Wayland input monitor needs python-evdev: {exc}"
        monitor._ready.set()
        return
    from ..act.interrupt import ESC_KEYCODE
    import select

    devs = []
    for path in evdev.list_devices():
        try:
            devs.append(evdev.InputDevice(path))
        except OSError:
            continue
    if not devs:
        monitor.error = "no readable /dev/input devices (add the user to the input group)"
        monitor._ready.set()
        return
    monitor._x11_stop = False
    monitor._ready.set()
    fds = {d.fd: d for d in devs}
    while not monitor._x11_stop:
        r, _, _ = select.select(list(fds), [], [], 0.1)
        for fd in r:
            dev = fds[fd]
            tagged = "ydotool" in (dev.name or "").lower()
            try:
                for ev in dev.read():
                    if ev.type == ecodes.EV_KEY and ev.value == 1:
                        kind = "mouse_down" if ev.code >= 0x110 else "key_down"
                        keycode = ESC_KEYCODE if ev.code == ecodes.KEY_ESC else 0x10000 + ev.code
                        monitor.handle(kind, keycode if kind == "key_down" else None, tagged)
            except OSError:
                continue
