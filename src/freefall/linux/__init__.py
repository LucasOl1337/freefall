"""Linux layer (branch linux-omarchy): screen, input, kill switch and app
launching for X11 (agent benches, Xvnc) and, experimentally, Wayland/Hyprland.

The brain (planner, decider, safety gate, tasks) is untouched; this package
only fills the OS seams that macOS covers with Quartz/ScreenCaptureKit/AX and
Windows with Win32.

Session kind: FREEFALL_LINUX_SESSION=x11|wayland overrides; otherwise an X
DISPLAY without WAYLAND_DISPLAY is x11, WAYLAND_DISPLAY is wayland.
"""
from __future__ import annotations

import os
import sys

IS_LINUX = sys.platform.startswith("linux")


def session_kind() -> str:
    forced = os.environ.get("FREEFALL_LINUX_SESSION", "").strip().lower()
    if forced in {"x11", "wayland"}:
        return forced
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "none"


def child_env() -> dict[str, str]:
    """Environment for programs Freefall starts on the same display.

    On X11 drop the Wayland hints that a Hyprland login leaks into an Xvnc
    bench, so Chromium/Electron open on the X display Freefall sees."""
    env = dict(os.environ)
    if session_kind() == "x11":
        for k in ("WAYLAND_DISPLAY", "OZONE_PLATFORM", "ELECTRON_OZONE_PLATFORM_HINT", "MOZ_ENABLE_WAYLAND",
                  "QT_QPA_PLATFORM", "SDL_VIDEODRIVER", "GDK_BACKEND"):
            env.pop(k, None)
        env["XDG_SESSION_TYPE"] = "x11"
    return env
